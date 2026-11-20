import json
import shutil
import threading
import time

import pygame

import desktop
from audio import AudioManager
from assets import (LOOK, PORTRAITS, SOURCE_NAMES, VOICE, Checker, character_look,
                    character_portraits, character_voice, find, list_looks, list_voices,
                    look_asset, voice_asset)
from characters import (MAX_BIO, MAX_CHARACTERS, MAX_NAME, OWN, CharacterImportError,
                        check_name, clean_text, export_character, prepare_character_import,
                        delete_character, list_characters, mark_played, new_character,
                        save_character)
from battle import SPELLS, BattleError, Fight, Member
from coop import Coop, CoopBattleScreen, joiner_stats
from duel import Duel, DuelScreen, side_from
from patterns import PatternBook
from ownattacks import OWN as OWN_ATTACK, Limits, pack as pack_own, unpack as unpack_own
from patternlib import USER_PATTERNS_DIR, list_patterns, yours
from patterneditor import PatternEditor
from patternmenu import PatternScreen
from charmenu import CharacterMenu
from chatui import Chat
from emotemenu import EmoteMenu, pose_names
from events import ScriptReader
from gamestate import GameState
from overworld import Overworld
from gallery import FacePreview, LookGrid, PortraitStrip
from identity import load_identity
from netclient import LanFinder, NetClient
from netproto import GAME_VERSION, PROTOCOL, lan_address, normalize_code, parse_address
from online import OnlineSession
from rendezvous import InternetDialer, MasterQuery, master_address
from rulesmenu import RulesScreen
from paths import ASSETS_DIR, FONTS_DIR, USER_DIR, USER_SPRITES_DIR, USER_VOICES_DIR, WORLDS_DIR
from playersmenu import PlayersScreen
from portraits import load_portraits
from sharing import ContentStore, Exchange, pack
from saves import (Progress, SaveError, load_progress, play_time_text, progress_from_dict, time_ago,
                   write_progress)
from server import Server
from serverrules import load_rules, parse_rules, save_rules
from settings import load_settings, save_settings, set_setting
from sprites import SpritePreview, load_look, load_look_file
import upnp
from textbox import TextBox
from ui import (GREY, WHITE, YELLOW, Button, Column, Cycle, Label, ListBox, Menu, Panel, Row, Slider, TextBlock,
                TextField, Toast, Toggle, play_sound, set_sound_player)
from world_library import (WorldImportError, cleanup_leftovers, content_hash, delete_world,
                           list_worlds, prepare_import)
from wordfilter import WordFilter
from worlds import World, WorldError, open_world

WINDOW_SIZE = (1280, 720)
ERROR_COLOR = (255, 110, 110)
OK_COLOR = (130, 230, 130)
NOTE_COLOR = (255, 200, 90)   # allowed, with a change (a stand-in look)

# Secret dev button: click the heart in the title 5 times, each within 2 seconds of the
# last, to load the dev world. settings.json "dev_world" picks it ("" = DEFAULT_DEV_WORLD).
DEV_TRIGGER = pygame.Rect(322, 38, 36, 36)  # around the heart in Main_Menu.png
DEV_CLICKS = 5
DEV_CLICK_GAP = 2.0
DEFAULT_DEV_WORLD = "sandbox"

# Menu panel art: Assets/Menus/Default Menu.png, cut as a 9-slice. PANEL_SLICE is how
# thick its border is in pixels (edge to where the plain fill starts; that image's
# border is 16-19 px). Set PANEL_SCALE to 2 or 3 for small art, or PANEL_SLICE to
# None for a plain white-on-black border drawn in code.
PANEL_SLICE = 20
PANEL_SCALE = 1

# --- Setup ---
settings = load_settings()  # creates UserData/ and settings.json on first launch

pygame.init()
# SCALED keeps the logical size at 1280x720 and makes fullscreen toggling reliable
window_flags = pygame.SCALED | (pygame.FULLSCREEN if settings["fullscreen"] else 0)
screen = pygame.display.set_mode(WINDOW_SIZE, window_flags)
clock = pygame.time.Clock()
screen_center = screen.get_rect().center

# Sound files live in Assets/Audio/Music and Assets/Audio/SFX. Missing ones are skipped.
audio = AudioManager(settings)
set_sound_player(audio.play_sfx)  # buttons and sliders play "hover" and "click"
audio.preload("hover", "click")
audio.play_music("menu")

main_menu_surface = pygame.image.load(str(ASSETS_DIR / "Menus" / "Main_Menu.png"))
# Load Undertale Font from Fonts folder
font = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), size=32)
small_font = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), size=24)
cleanup_leftovers()  # finish tidying any import that was interrupted last time

if PANEL_SLICE:
    panel = Panel.from_image(
        pygame.image.load(str(ASSETS_DIR / "Menus" / "Default Menu.png")),
        PANEL_SLICE, PANEL_SCALE)
else:
    panel = Panel.procedural()

toast = Toast(font)
textbox = TextBox(font, panel, WINDOW_SIZE)  # dialogue; uses the same border as the menus
words = WordFilter()   # Settings > Chat > Word filter (wordfilter.py)
chat = Chat(font, small_font, panel, audio, settings, report=toast.show, textbox=textbox,
            words=words, on_pose=lambda name: play_pose(name))  # chatui.py
battle_screen = CoopBattleScreen(font, small_font, panel, audio, WINDOW_SIZE)   # battlescreen.py, coop.py
duel_screen = DuelScreen(font, small_font, panel, audio, WINDOW_SIZE)   # battles between players: duel.py
dim = pygame.Surface(WINDOW_SIZE)  # darkens the world behind the pause menu
dim.set_alpha(140)


class Game:
    """What the game is doing right now. Callbacks change it without needing `global`."""
    state = "menu"      # "menu" (title screen) or "overworld"; later "lobby", "battle"...
    overworld = None    # the Overworld while in a world
    time = 0.0          # seconds since launch
    dev_clicks = 0
    last_dev_click = -99.0
    world_entries = []  # what the Worlds menu lists, in order
    problem_cache = {}  # (folder, content hash) -> World.check() result
    confirm_yes = None  # what the confirm dialog's Yes / No buttons do
    confirm_no = None
    confirm_back = None  # the menu the question returns to
    menu_from_pause = False     # the character menu was opened from the pause menu
    settings_from_menu = False  # Settings was opened from the character menu's CONFIG
    pending_world = None        # the world waiting for a character to be picked
    picker_from_worlds = False  # the picker was opened from the Worlds menu (Back returns)
    characters = []             # what the character picker lists, in order
    editing = None              # the character being edited (None = making a new one)
    character = None            # who's playing right now
    play_time = 0.0             # seconds this character has spent in this world
    look_problems = set()       # look and voice problems already printed to the console
    pick_checker = None         # the rules of the world the picker is for (assets.Checker)
    pending_world_name = ""
    edit_look = "player"        # the look and voice chosen in the editor
    edit_voice = "default"
    voices = []                 # what the voice list shows, in order
    sample = None               # a voice sample playing: [path, blips left, seconds to next]
    identity = None             # who you are online (identity.py), loaded when first needed
    server = None               # the server.Server you're hosting, if any
    online = None               # the picker is for a server: {host, port, info, hosting}
    asking = None               # a NetClient asking a server about itself (Join screen)
    asking_address = None
    joining = None              # a NetClient joining a server (from the picker)
    joining_character = None
    session = None              # online.OnlineSession while in a world on a server
    finder = None               # netclient.LanFinder while the Join screen is open
    lan_servers = []            # what the Join screen lists
    lan_shown = None
    lan_polled = 0.0
    master_list = None          # a MasterQuery for the public list (Join screen)
    online_games = []           # what it last returned
    master_problem = None
    listed_at = -100.0
    finding = None              # a MasterQuery looking up a join code
    finding_code = None
    joining_stage = None
    pick_rules = None           # the picked server's rules (serverrules.ServerRules), once known
    rules_query = None          # a NetClient asking a server for its rules (Join by address)
    pending_join = None         # joined, waiting for "I agree"
    pick_note = None
    edit_portrait = ""          # the usual expression, while editing
    exchange = None             # sharing.Exchange for the server being joined
    importing = None            # a characters.PendingCharacter waiting for Replace / Keep both
    store = None                # what other players shared with us (sharing.ContentStore)
    look_cache = {}             # other players' looks, by fingerprint
    battle_done = None          # a battle's script waits for this: done(outcome)
    last_saved = None           # the last save (saves.Progress), for Respawn after a Game Over
    edit_spells = []            # the spells chosen in the editor
    invite = None               # co-op: {"battle", "from"} someone near asked you to join
    challenge = None            # 14c: {"id", "from", "name", "at"} someone challenged you
    challenge_shown = False
    duel_with = None            # the player whose challenge you're in (their id)
    view = battle_screen        # the battle on screen: battle_screen, or duel_screen
    edit_attacks = []           # the attacks chosen in the editor (battles between players)
    duel_me = None              # 15b: your character as last sent for a battle between players
    duel_blocked = []           # ...your own attacks that couldn't go (greyed out in FIGHT)
    duel_you = None             # ...yours as the server passed it on (fitted to its limits)
    duel_own = {}               # ...both players' own attacks once it starts: {pid: {"@id": Pattern}}
    attack_flow = False         # the pattern editor was opened by the character editor's New attack
    invite_shown = False        # ...and the question is on screen


game = Game()
running = True
dt = 0

# Main-screen button positions (adjust to match your Main_Menu.png artwork)
join_menu_pos = (220, 300)
host_menu_pos = (220, 365)
worlds_menu_pos = (220, 430)
patterns_menu_pos = (220, 495)
settings_menu_pos = (220, 560)
quit_menu_pos = (220, 625)


# --- Quit ---
def quit_game():
    # Posting QUIT lets the main loop shut down the normal way (no global needed)
    pygame.event.post(pygame.event.Event(pygame.QUIT))


# --- Main-screen buttons ---
join_main_button = Button("* Join", font, center=join_menu_pos,
                          callback=lambda: open_join_menu())
host_main_button = Button("* Host", font, center=host_menu_pos,
                          callback=lambda: open_host_menu())
worlds_main_button = Button("* Worlds", font, center=worlds_menu_pos,
                            callback=lambda: open_worlds_menu())
patterns_main_button = Button("* Patterns", font, center=patterns_menu_pos,
                              callback=lambda: open_patterns())
settings_main_button = Button("* Settings", font, center=settings_menu_pos,
                              callback=lambda: open_menu(settings_menu))
quit_main_button = Button("* Quit", font, center=quit_menu_pos,
                          callback=quit_game)
main_buttons = [join_main_button, host_main_button, worlds_main_button, patterns_main_button,
                settings_main_button, quit_main_button]

# --- Submenus (each one sizes itself to fit what's in it) ---
join_menu = Menu(panel, screen_center, size=(880, None), spacing=8)
host_menu = Menu(panel, screen_center, size=(880, None), spacing=10)
settings_menu = Menu(panel, screen_center, min_size=(480, 0), padding=(40, 20), spacing=8)
pause_menu = Menu(panel, screen_center, min_size=(420, 0))
worlds_menu = Menu(panel, screen_center, size=(900, None), spacing=10)
confirm_menu = Menu(panel, screen_center, min_size=(640, 0))
pick_menu = Menu(panel, screen_center, size=(900, None), spacing=10)  # who plays
edit_menu = Menu(panel, screen_center, size=(760, None), spacing=8)  # new / edit character
gallery_menu = Menu(panel, screen_center, size=(1060, None), spacing=10)  # pick a look
voice_menu = Menu(panel, screen_center, size=(900, None), spacing=10)  # pick a voice
portrait_menu = Menu(panel, screen_center, size=(1000, None), spacing=10)  # a character's faces
clash_menu = Menu(panel, screen_center, size=(860, None), spacing=12)  # importing one you have
char_menu = CharacterMenu(font, small_font, panel)  # C in a world; see charmenu.py
rules_screen = RulesScreen(panel, screen_center, font, small_font)   # a server's rules; rulesmenu.py
players_screen = PlayersScreen(panel, screen_center, font, small_font)   # Pause > Players; playersmenu.py
emote_menu = EmoteMenu(panel, screen_center, font, small_font, on_pick=lambda name: play_pose(name))  # E
chat_settings_menu = Menu(panel, screen_center, min_size=(560, 0))   # Settings > Chat
spell_menu = Menu(panel, screen_center, size=(900, None), spacing=10)   # the editor's Spells
attack_menu = Menu(panel, screen_center, size=(900, None), spacing=10)  # the editor's Attacks
pattern_screen = PatternScreen(panel, screen_center, font, small_font,   # * Patterns; patternmenu.py
                               on_edit=lambda *args: open_pattern_editor(*args), on_close=lambda: close_menu())
pattern_editor = PatternEditor(font, small_font)   # the pattern editor; patterneditor.py
submenus = [join_menu, host_menu, settings_menu, pause_menu, worlds_menu, confirm_menu,
            pick_menu, edit_menu, gallery_menu, voice_menu, char_menu, rules_screen.menu,
            portrait_menu, clash_menu, players_screen.menu, emote_menu.menu, chat_settings_menu,
            spell_menu, attack_menu] + pattern_screen.menus


def any_submenu_open():
    return any(m.visible for m in submenus)


def open_menu(menu_to_open):
    close_menu()
    menu_to_open.open()


def close_menu():
    for m in submenus:
        m.close()


def volume_slider(label, key, release_sound=None):
    # Dragging changes the volume live; settings.json is written once, on release
    return Slider(label, font, settings[key],
                  on_change=lambda value: set_setting(settings, key, value, save=False),
                  on_release=lambda _value: save_settings(settings),
                  release_sound=release_sound)


def go_back():
    """Back buttons and Escape: return to whatever menu this one was opened from."""
    if pattern_screen.visible:
        pattern_screen.back()
        return
    if rules_screen.visible:
        rules_screen.back()   # (agreeing can't be skipped this way)
        return
    if settings_menu.visible:
        keep_master_setting()
    if confirm_menu.visible:
        answer(False)
    elif players_screen.visible:
        players_screen.back()
    elif chat_settings_menu.visible:
        open_menu(settings_menu)
    elif settings_menu.visible and game.state in ("overworld", "battle"):
        if game.settings_from_menu:
            open_character_menu(game.menu_from_pause, tab="config")
        else:
            open_menu(pause_menu)
    elif char_menu.visible:
        char_menu.back()  # one step back inside it, or out of it
    elif (gallery_menu.visible or voice_menu.visible or portrait_menu.visible or spell_menu.visible
          or attack_menu.visible):
        return_to_editor()
    elif clash_menu.visible:
        cancel_character_import()
    elif edit_menu.visible:
        open_menu(pick_menu)
    elif pick_menu.visible and game.online is not None:
        leave_online_picker()
    elif pick_menu.visible and game.picker_from_worlds:
        open_worlds_menu()
    elif host_menu.visible or join_menu.visible:
        close_menu()
    else:
        close_menu()


def ask(question, on_yes, on_no=None, back_to=None):
    """Show a Yes / No question. Either answer goes back to `back_to` (the Worlds menu
    unless told otherwise)."""
    confirm_text.set_text(question)
    game.confirm_yes, game.confirm_no = on_yes, on_no
    game.confirm_back = worlds_menu if back_to is None else back_to   # (False: no menu after)
    open_menu(confirm_menu)


def answer(yes):
    action = game.confirm_yes if yes else game.confirm_no
    game.confirm_yes = game.confirm_no = None
    if game.confirm_back is False:
        close_menu()
    else:
        open_menu(game.confirm_back or worlds_menu)
    if action:
        action()


def start_world(world_id, character=None, from_worlds=False):
    """Walk into a world: as `character`, or after picking one in the character picker."""
    if character is None:
        open_picker(world_id, from_worlds)
    else:
        begin_world(world_id, character)


def begin_world(world_id, character, online=None):
    """Load a world and walk in as `character`, carrying on from their save if they
    have one. `online`: a joined NetClient (the server keeps the progress then).
    Problems show on screen instead of crashing."""
    note = None
    try:
        world = open_world(world_id)
        problems = world.check()
        if online is None:
            verdict = world.checker().check(character)   # the world's rules for looks and voices
            if verdict.status == "blocked":
                toast.show(f"{character.name} can't play in {world.info.name}. {verdict.message}",
                           ERROR_COLOR)
                return
            # their look (or a stand-in, just for this world); "" if it's missing: a box
            look = verdict.look.path if verdict.look is not None else ""
            stand_in_note = verdict.message if verdict.status == "stand_in" else None
        else:   # on a server, its rules decide (it says what to wear)
            wear = online.welcome.get("wear") if isinstance(online.welcome.get("wear"), dict) else {}
            stand_in_note = " ".join(str(r) for r in (wear.get("reasons") or [])[:4])[:300] or None
            if isinstance(wear.get("look"), dict):
                asset = find_look(wear["look"], world)
            else:
                asset = character_look(character)
            look = asset.path if asset is not None else ""
        if online is not None:
            progress = None
            if online.welcome.get("progress"):
                try:
                    progress = progress_from_dict(dict(online.welcome["progress"], format=1))
                except ValueError as err:
                    note = f"Your progress on this server couldn't be read ({err}); starting fresh."
        else:
            try:
                progress = load_progress(character.id, world_id)
            except SaveError as err:
                progress, note = None, f"{world.info.name}: {err}"
                print(f"[saves] {character.name}: {note}")
        if progress is not None:
            state = GameState.from_dict(progress.state, world.stat_rules())
        else:
            state = world.new_state()
        overworld = Overworld(world, audio, report=lambda msg: toast.show(msg, ERROR_COLOR),
                              screen_size=WINDOW_SIZE, textbox=textbox, state=state,
                              start=progress, sprite=look, name_font=small_font)
        overworld.on_battle = start_battle
        overworld.on_join = lambda other: ask_to_join(other.id, None)   # Z on someone "(in battle)"
        overworld.on_player = lambda other: offer_to_challenge(other.id, other.name)   # Z on someone else
    except WorldError as err:
        print(f"[world] {err}")
        toast.show(str(err), ERROR_COLOR)
        if online is not None:
            online.close()
        return
    for problem in problems:
        print(f"[world] {problem}")
    if problems:
        toast.show(f"{world.info.name} loaded with {len(problems)} problem(s); "
                   "details are in the console", ERROR_COLOR)
    elif note:
        toast.show(note, ERROR_COLOR)
    elif stand_in_note:
        toast.show(stand_in_note, NOTE_COLOR)
    elif game.server is not None and online is not None:
        if game.server.link is not None:
            toast.show(f"Hosting {game.server.name}. Join code {game.server.link.code}"
                       + (" (listed publicly)" if game.server.listed else ""))
        else:
            toast.show(f"Hosting {game.server.name}. Friends join at {lan_address()}:{game.server.port}")
    elif online is not None:
        server_name = online.welcome.get("server", {}).get("name", "the server")
        via = " (through the relay)" if online.route == "relay" else ""
        toast.show(f"Welcome back to {server_name}, {character.name}.{via}" if progress is not None
                   else f"Joined {server_name}.{via}")
    elif progress is not None:
        toast.show(f"Welcome back, {character.name}.")
    close_menu()
    if online is not None:
        game.session = OnlineSession(online, overworld, resolve_look,
                                     report=lambda msg: toast.show(msg, ERROR_COLOR),
                                     server=game.server, exchange=game.exchange,
                                     on_content=lambda _kind, fp: game.look_cache.pop(fp, None))
        char_menu.session = game.session
        chat.start(game.session, character, world, shared_store())
    game.overworld = overworld
    game.character = character
    game.last_saved = progress
    game.play_time = progress.play_time if progress is not None else 0.0
    game.state = "overworld"
    char_menu.name = character.name
    mark_played(character)
    set_setting(settings, "last_character", character.id)


def leave_online(reason="The host left the game."):
    """Hang up on the server, and stop it if you were hosting."""
    if game.session is not None:
        game.session.leave()
        game.session = None
    char_menu.session = None
    chat.stop()
    for client in (game.joining, game.asking, game.pending_join, game.rules_query):
        if client is not None:
            client.close()
    game.joining = game.asking = game.finding = game.pending_join = game.rules_query = None
    game.online = None
    if game.server is not None:
        game.server.stop(reason)
        game.server = None


def leave_world_from_pause():
    """Pause > Title Screen. When hosting with people on, ask first."""
    others = game.session.others_online if game.session is not None else []
    if game.server is not None and others:
        ask(f"Stop hosting? {len(others)} other player{'s' if len(others) != 1 else ''} "
            "will be disconnected.", on_yes=return_to_title, back_to=pause_menu)
    else:
        return_to_title()


# --- Battles (battle.py, battlescreen.py) ---

def start_battle(args, done):
    """A script's {"do": "battle"}. The server's rules come first, then the world's."""
    overworld = game.overworld
    world, state = overworld.world, overworld.state
    rules = game.session.rules if game.session is not None else None
    if rules is not None and rules.battles == "off":
        toast.show("Battles are turned off on this server.")
        done(None)
        return
    book = world.battles()
    try:
        fight_def = book.battle_for(args)
        enemies = [book.enemy(enemy) for enemy in fight_def.enemies]
    except BattleError as err:
        print(f"[battle] {err}")
        toast.show(str(err), ERROR_COLOR)
        done(None)
        return
    you = Member(game.character.name, state.stats["hp"], state.stats["max_hp"], state.stat("at"),
                 state.stat("df"), spells=game.character.spells, sheet=overworld.player.sprite,
                 player=True, lv=state.stat("lv"))
    party = [you]
    for ally in fight_def.party:
        sheet = world.sheet(ally.sprite)[0] if ally.sprite else None
        party.append(Member(ally.name, ally.hp, ally.hp, ally.at, ally.df, ally.spells, sheet, rogue=ally.rogue,
                            sprite=ally.sprite))
    fight = Fight(fight_def, enemies, party, flee=fight_def.flee, items=world.items(), state=state)
    if rules is not None and rules.game_over is not None:
        game_over = rules.game_over
    elif fight_def.game_over is not None:
        game_over = fight_def.game_over
    else:
        game_over = book.settings.game_over
    background = battle_scene(world, fight_def)
    close_menu()
    game.battle_done = done
    game.state = "battle"
    game.invite, game.invite_shown = None, False
    game.view = battle_screen
    battle_screen.start(fight, world, on_end=finish_battle, game_over=game_over,
                        rewards=rules is None or rules.rewards,
                        spells=None if rules is None else rules.spells,
                        alert=chat.alert, lock=chat.lock, background=background,
                        coop=coop_setup() if game.session is not None else None)
    chat.enter_battle(battle_screen)   # chat shows in the battle's own way
    if game.session is not None:
        game.session.send_status(True)
        game.session.send_coop("open")   # players near you are asked to join (if the server allows)


def battle_scene(world, fight_def):
    """A battle's background (a Surface, or None for the grid), and its music started."""
    background = None
    if fight_def is not None and fight_def.background:
        try:
            image = pygame.image.load(str(world.root / "backgrounds" / f"{fight_def.background}.png"))
            background = pygame.transform.scale(image, (WINDOW_SIZE[0], 380))
        except (pygame.error, OSError) as err:
            print(f"[battle] background {fight_def.background}: {err}")
    if fight_def is not None and fight_def.music:
        audio.play_music(world.music(fight_def.music))
    return background


# --- Co-op battles (coop.py; the server's side is battlerelay.py) ---

def coop_setup():
    """What a co-op battle needs from the game (the rules as they are when it starts)."""
    session, overworld = game.session, game.overworld
    world = overworld.world

    def sheet_for(pid, sprite):
        if sprite:
            return world.sheet(sprite)[0]
        if pid == session.you:
            return overworld.player.sprite
        other = overworld.others.get(pid)
        return other.sheet if other is not None else None

    return Coop(session.send_coop, session.you, session.rules.choose_time, sheet_for, world.battles().patterns)


def handle_coop(message):
    """A co-op message from the server (battlerelay.py)."""
    action = message.get("do")
    if action == "invite":
        sender = message.get("from") if isinstance(message.get("from"), dict) else {}
        if game.state == "overworld" and game.invite is None:
            game.invite = {"battle": message.get("battle"), "id": sender.get("id"),
                           "name": clean_text(str(sender.get("name") or "Someone"), 20)}
            game.invite_shown = False
    elif action == "closed":
        if game.invite is not None and game.invite["battle"] == message.get("battle"):
            if game.invite_shown and confirm_menu.visible:
                close_menu()
            game.invite, game.invite_shown = None, False
    elif action == "answer":
        sender = message.get("from") if isinstance(message.get("from"), dict) else {}
        if message.get("ok") is True:
            toast.show(f"Joining {clean_text(str(sender.get('name') or 'their'), 20)}'s battle...")
        else:
            toast.show(str(message.get("reason") or "You couldn't join that battle.")[:200], ERROR_COLOR)
    elif action == "data" and isinstance(message.get("data"), dict) and message["data"].get("k") == "joining" \
            and game.state == "overworld":
        join_battle(message["data"])
    elif action in ("challenged", "challenge_sent", "declined", "refused", "duel") or (
            action == "data" and isinstance(message.get("data"), dict) and message["data"].get("k") == "start"
            and game.state == "overworld"):
        handle_challenge(message)
    elif game.state == "battle":
        game.view.receive(message)


def offer_invite():
    """Ask about a co-op invite once you're free to answer."""
    overworld = game.overworld
    if (game.invite is None or game.invite_shown or game.state != "overworld" or any_submenu_open()
            or overworld.busy or chat.typing or rules_screen.visible):
        return
    invite = game.invite
    game.invite_shown = True

    def yes():
        game.invite = None
        ask_to_join(invite["id"], invite["battle"])

    def no():
        game.invite, game.invite_shown = None, False

    ask(f"{invite['name']} is in a battle! Join?", on_yes=yes, on_no=no, back_to=False)


def ask_to_join(player_id, battle_id):
    """Ask to join the battle someone is in (the invite, or Z on them)."""
    overworld, session = game.overworld, game.session
    if session is None or overworld is None or game.state != "overworld":
        return False
    if overworld.busy:
        toast.show("Finish what you're doing first.")
        return True
    state = overworld.state
    session.send_coop("join", **{"with": player_id, "battle": battle_id,
                                 "me": joiner_stats(state, game.character.name, game.character.spells)})
    return True


def join_battle(data):
    """In: start your copy of someone's battle (data: their "joining", with the battle as it is)."""
    overworld, session = game.overworld, game.session
    world = overworld.world
    rules = session.rules
    book = world.battles()
    state = data.get("state") if isinstance(data.get("state"), dict) else {}
    fight_def = book.battles.get(state.get("battle"))
    if rules.game_over is not None:
        game_over = rules.game_over
    elif fight_def is not None and fight_def.game_over is not None:
        game_over = fight_def.game_over
    else:
        game_over = book.settings.game_over
    try:
        battle_screen.start_follower(state, world, book, overworld.state, on_end=finish_battle, game_over=game_over,
                                     rewards=rules.rewards, spells=rules.spells, alert=chat.alert, lock=chat.lock,
                                     background=None, coop=coop_setup())
    except BattleError as err:
        print(f"[coop] {err}")
        toast.show(f"Couldn't join: {err}", ERROR_COLOR)
        session.send_coop("leave")
        return
    battle_screen.background = battle_scene(world, fight_def)
    close_menu()
    overworld.player.walking = False
    game.battle_done = None   # (the battle's script is the leader's)
    game.view = battle_screen
    game.state = "battle"
    game.invite, game.invite_shown = None, False
    chat.enter_battle(battle_screen)
    session.send_status(True)


# --- Battles between players (duel.py; the server's side is battlerelay.py) ---

CHALLENGE_TIME = 60.0   # seconds a challenge waits for your answer


def my_fighter():
    """Your character as it is now, for a battle between players. Your own attacks go with
    it (their patterns), except those over the server's limits (greyed out in FIGHT)."""
    me = joiner_stats(game.overworld.state, game.character.name, game.character.spells)
    rules = game.session.rules
    me["attacks"], me["own"], game.duel_blocked = pack_own(game.character.attacks, Limits.of(rules),
                                                       rules.own_attacks, USER_PATTERNS_DIR)
    game.duel_me = me
    return me


def duel_own(you_me, opponent):
    """Both players' own attacks for the battle, as the server passed them on (fitted to its
    limits), checked again here with the same code."""
    rules = game.session.rules
    limits, allowed = Limits.of(rules), rules.own_attacks
    them = opponent.get("me") if isinstance(opponent.get("me"), dict) else {}
    return {game.session.you: unpack_own(you_me, limits, allowed),
            opponent.get("id"): unpack_own(them, limits, allowed)}


def offer_to_challenge(player_id, name):
    """Z on another player, or Challenge on the Players screen: ask first."""
    session = game.session
    if session is None or game.state != "overworld" or game.overworld.busy:
        return False
    if not session.rules.pvp or session.rules.battles == "off":
        toast.show("Battles between players are off on this server.")
        return True
    ask(f"Challenge {name} to a friendly battle?",
        on_yes=lambda: session.send_coop("challenge", to=player_id, me=my_fighter()), back_to=False)
    return True


def offer_challenge():
    """Ask about a challenge once you're free to answer (it's gone after CHALLENGE_TIME)."""
    challenge = game.challenge
    if challenge is None:
        return
    if game.time - challenge["at"] > CHALLENGE_TIME or game.state != "overworld":
        if game.challenge_shown and confirm_menu.visible and game.state == "overworld":
            close_menu()
        game.challenge, game.challenge_shown = None, False
        return
    overworld = game.overworld
    if game.challenge_shown or any_submenu_open() or overworld.busy or chat.typing or rules_screen.visible:
        return
    game.challenge_shown = True
    session = game.session

    def yes():
        game.challenge = None
        session.send_coop("accept", challenge=challenge["id"], me=my_fighter())

    def no():
        game.challenge, game.challenge_shown = None, False
        session.send_coop("decline", challenge=challenge["id"])

    ask(f"{challenge['name']} challenges you to a friendly battle! Accept?", on_yes=yes, on_no=no, back_to=False)


def handle_challenge(message):
    action, session = message.get("do"), game.session
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    if action == "challenged":
        if game.state == "overworld" and game.challenge is None:
            game.challenge = {"id": message.get("challenge"), "name": clean_text(str(sender.get("name") or "Someone"), 20),
                              "at": game.time}
            game.challenge_shown = False
        else:
            session.send_coop("decline", challenge=message.get("challenge"))
    elif action == "challenge_sent":
        to = message.get("to") if isinstance(message.get("to"), dict) else {}
        toast.show(f"Challenge sent to {clean_text(str(to.get('name') or 'them'), 20)}.")
    elif action == "declined":
        toast.show(f"{clean_text(str(message.get('by') or 'They'), 20)} turned down your challenge.")
    elif action == "refused":
        toast.show(str(message.get("reason") or "That can't happen right now.")[:200], ERROR_COLOR)
    elif action == "duel":
        opponent = message.get("opponent") if isinstance(message.get("opponent"), dict) else {}
        if game.state != "overworld":
            session.send_coop("leave")
            return
        game.duel_with = opponent.get("id")
        # (an older server doesn't send "you": then what this game sent is used)
        game.duel_you = message.get("you") if isinstance(message.get("you"), dict) else (game.duel_me or my_fighter())
        game.duel_own = duel_own(game.duel_you, opponent)
        if message.get("lead") is True:
            start_duel(opponent)
        else:
            toast.show(f"{clean_text(str(opponent.get('name') or 'They'), 20)} accepted. Get ready!")
    elif action == "data":   # (the challenger's game says it's on)
        state = message["data"].get("state")
        if isinstance(state, dict) and message.get("from") == game.duel_with:
            show_duel(message["from"], state, lead=False)


def start_duel(opponent):
    """Your challenge was accepted: the battle runs in your game."""
    session, world = game.session, game.overworld.world
    rules = session.rules
    patterns = world.battles().patterns
    own = game.duel_own
    mine = side_from(session.you, game.duel_you, patterns, None if rules.attacks is None else set(rules.attacks),
                     own.get(session.you))
    theirs = side_from(opponent.get("id"), opponent.get("me"), patterns,
                       None if rules.attacks is None else set(rules.attacks), own.get(opponent.get("id")))
    if mine is None or theirs is None:
        toast.show("The battle couldn't start.", ERROR_COLOR)
        session.send_coop("leave")
        return
    duel = Duel(mine, theirs, allowed_spells=rules.spells)
    state = duel.snapshot()
    show_duel(opponent.get("id"), state, lead=True, duel=duel)
    session.send_coop("send", data={"k": "start", "state": state})


def show_duel(opponent_id, state, lead, duel=None):
    session, overworld = game.session, game.overworld
    world = overworld.world

    def sheet_for(pid):
        if pid == session.you:
            return overworld.player.sprite
        other = overworld.others.get(pid)
        return other.sheet if other is not None else None

    close_menu()
    overworld.player.walking = False
    game.battle_done = None
    game.view = duel_screen
    game.state = "battle"
    game.invite, game.invite_shown = None, False
    duel_screen.start_duel(session.you, opponent_id, state, world, on_end=finish_battle, net=session.send_coop,
                           lead=lead, duel=duel, choose_time=session.rules.choose_time,
                           patterns=world.battles().patterns, sheet_for=sheet_for, alert=chat.alert,
                           lock=chat.lock, spells=session.rules.spells, own=game.duel_own,
                           blocked=game.duel_blocked)
    chat.enter_battle(duel_screen)
    session.send_status(True)


def finish_battle(outcome, choice):
    """The battle is over (its effects on your stats are made already)."""
    overworld = game.overworld
    game.state = "overworld"
    chat.leave_battle()
    if game.session is not None:
        game.session.send_status(False)
    music = overworld.world.music_for(overworld.room)
    if music == "":
        audio.stop_music()
    elif music is not None:
        audio.play_music(music)
    done, game.battle_done = game.battle_done, None
    if outcome == "cancelled":
        toast.show("The battle was cancelled.")
        return
    if outcome == "lost" and choice == "title":
        return_to_title(save=False)   # (your last save is where you'll be next time)
        return
    if outcome == "lost" and choice == "respawn":
        respawn()
        return
    overworld.save_wanted = True      # rewards, or what losing cost
    if done is not None:
        done(outcome)


def respawn():
    """Game Over > Respawn: back to the last save, or (a world with "respawn": "revive")
    up again where you were, with the world's words for it."""
    overworld = game.overworld
    world = overworld.world
    overworld.stop_scripts()
    settings = world.battles().settings
    if settings.respawn == "revive":
        overworld.state.heal()
        steps = ScriptReader([]).steps([settings.revive_text], "revive")[0]
        overworld.run(steps)
        return
    progress = game.last_saved
    state = (GameState.from_dict(progress.state, world.stat_rules()) if progress is not None
             else world.new_state())
    if game.session is not None:
        state.limit(game.session.rules.limits(world, lambda msg: toast.show(msg, ERROR_COLOR)))
    overworld.state = state
    if progress is None or not overworld._resume(progress):
        overworld.enter(world.info.start_room, world.info.start_spawn)
    toast.show("Back to your last save.")


def handle_battle_event(evt):
    if chat.handle_event(evt, can_open=TextField.focused is None and not rules_screen.visible):
        return
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        else:
            open_menu(pause_menu)
        play_sound("click")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        game.view.handle_event(evt)


def find_look(look, world=None):
    """The look (assets.Asset) with this {"name", "fp"}'s fingerprint, among yours, the
    built-in ones, the world's and those other players shared; None if you don't have it."""
    fingerprint = look.get("fp") if isinstance(look, dict) else None
    candidates = list_looks()
    world = world or (game.overworld.world if game.overworld is not None else None)
    if world is not None:
        candidates += world.checker().world_looks
    found = next((a for a in candidates if a.fingerprint == fingerprint and a.usable), None)
    if found is None and fingerprint:
        path = shared_store().find(LOOK, fingerprint)
        if path is not None:
            found = look_asset(path, "shared")
    return found


def shared_store():
    if game.store is None:
        game.store = ContentStore(USER_DIR / "cache")
    return game.store


def resolve_look(look):
    """Another player's look (sprites.Sheet), found by its fingerprint among the looks
    you have. Looks you don't have show as the default until content sharing (step 17)."""
    fingerprint = look.get("fp") if isinstance(look, dict) else None
    if fingerprint not in game.look_cache:
        match = find_look(look)
        game.look_cache[fingerprint] = (load_look_file(match.path)[0] if match is not None
                                        else load_look("player")[0])
    return game.look_cache[fingerprint]


def save_progress():
    """Save where the current character is and what they've done. True if it worked."""
    overworld, character = game.overworld, game.character
    if overworld is None or character is None:
        return True
    room, x, y, facing = overworld.snapshot()
    progress = Progress(room, x, y, facing, overworld.state.to_dict(), game.play_time)
    if game.session is not None:   # on a server, the server keeps it
        game.session.save(progress)
        overworld.save_wanted = False
        game.last_saved = progress
        return True
    try:
        write_progress(character.id, overworld.world.info.id, progress,
                       overworld.world.info.version)
    except SaveError as err:
        print(f"[saves] {err}")
        toast.show(f"{err}. Your progress isn't saved!", ERROR_COLOR)
        return False
    overworld.save_wanted = False
    game.last_saved = progress
    return True


def return_to_title(save=True):
    if save:
        save_progress()
    if game.state == "battle":
        game.view.leave()   # (co-op: the others carry on, or it's cancelled for them; a duel: they win)
    battle_screen.active = duel_screen.active = False
    game.invite, game.invite_shown = None, False
    game.challenge, game.challenge_shown = None, False
    game.battle_done = None
    leave_online()
    close_menu()
    textbox.close()
    game.state = "menu"
    game.overworld = None
    game.character = None
    audio.play_music("menu")


def count_dev_click():
    if game.time - game.last_dev_click > DEV_CLICK_GAP:
        game.dev_clicks = 0
    game.dev_clicks += 1
    game.last_dev_click = game.time
    if game.dev_clicks >= DEV_CLICKS:
        game.dev_clicks = 0
        play_sound("click")
        # A dev shortcut: straight in as the last character played, if there is one
        last = next((c for c in list_characters()[0] if c.id == settings["last_character"]), None)
        start_world(settings["dev_world"] or DEFAULT_DEV_WORLD, last)


def on_mute_toggled(muted):
    set_setting(settings, "muted", muted)


def on_chat_logs_toggled(on):
    set_setting(settings, "chat_logs", on)
    chat.set_saving(on)
    if on:
        toast.show("Chat will be saved in UserData/chatlogs while you play online.")


def on_word_filter_toggled(on):
    set_setting(settings, "word_filter", on)
    if on:
        words.ensure_file()
        toast.show("Words on your list now show as ****. Edit list opens it.")


def edit_word_list():
    path = words.ensure_file()
    if not desktop.open_file(path):
        toast.show(f"Your word list is {path}")


def copy_player_id():
    """Settings > Copy my player ID: what a server's owner needs to make you staff."""
    if game.identity is None:
        game.identity = load_identity()
    player_id = game.identity.player_id
    if desktop.copy_text(player_id):
        toast.show(f"Your player ID {player_id} is copied. Server owners use it to make you staff.")
    else:
        toast.show(f"Your player ID is {player_id}", NOTE_COLOR)


def on_fullscreen_toggled(_wanted):
    pygame.display.toggle_fullscreen()
    # Save what the window actually is now, so the file can't drift from reality
    actual = pygame.display.is_fullscreen()
    set_setting(settings, "fullscreen", actual)
    fullscreen_toggle.set_value(actual)


# --- Worlds menu: list, play, import, delete ---

def open_worlds_menu():
    refresh_worlds()
    open_menu(worlds_menu)


def refresh_worlds(select_root=None, note=None):
    """Re-read the world folders and fill the list. note = (text, colour) shown first."""
    entries = list_worlds()
    game.world_entries = entries
    items = [(e.name, world_subtitle(e), WHITE if e.info else ERROR_COLOR) for e in entries]
    index = 0 if entries else None
    if select_root is not None:
        index = next((i for i, e in enumerate(entries) if e.root == select_root), index)
    world_list.set_items(items, index)
    show_world(index, note)


def world_subtitle(entry):
    if entry.info is None:
        return "Can't be used - select it to see why"
    info = entry.info
    parts = [f"by {info.author}" if info.author else "", f"v{info.version}" if info.version else "",
             "Built-in" if entry.builtin else "Imported"]
    return "  -  ".join(p for p in parts if p)


def selected_world():
    index = world_list.selected
    return game.world_entries[index] if index is not None else None


def show_world(_index=None, note=None):
    """Fill the details box and enable the buttons for the selected world."""
    entry = selected_world()
    play_button.enabled = entry is not None and entry.info is not None
    delete_button.enabled = entry is not None and not entry.builtin
    lines = [note] if note else []
    if entry is None:
        lines.append(("No worlds yet. Import one, or drag a world folder or .zip "
                      "onto this window.", GREY))
    elif entry.info is None:
        lines.append((entry.error, ERROR_COLOR))
    else:
        if entry.info.description:
            lines.append((entry.info.description, WHITE))
        try:
            fingerprint = content_hash(entry.root)
        except OSError as err:
            lines.append((f"Couldn't read the world's files ({err}).", ERROR_COLOR))
        else:
            lines.append((f"Content hash: {fingerprint[:16]}", GREY))
            if entry.replaces_builtin:
                lines.append(("Replaces the built-in world with the same id.", GREY))
            problems = world_problems(entry, fingerprint)
            if problems:
                lines.append((f"{len(problems)} problem(s): {problems[0]}", ERROR_COLOR))
            else:
                lines.append(("No problems found.", OK_COLOR))
    world_details.set_lines(lines)


def world_problems(entry, fingerprint):
    key = (entry.root, fingerprint)
    if key not in game.problem_cache:
        game.problem_cache[key] = World(entry.info).check()
    return game.problem_cache[key]


def play_selected_world():
    entry = selected_world()
    if entry and entry.info:
        start_world(entry.info.id, from_worlds=True)


def import_with_dialog(kind):
    if not desktop.dialogs_available():
        show_world(note=("File dialogs aren't available on this computer. Drag a world folder "
                         "or .zip onto this window instead.", ERROR_COLOR))
        return
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:  # the dialog can open behind a fullscreen game
        pygame.display.toggle_fullscreen()
    try:
        if kind == "folder":
            path = desktop.pick_folder("Choose a world folder (the one with manifest.json)")
        else:
            path = desktop.pick_zip("Choose a world .zip")
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if path is not None:
        import_world_from(path)


def import_world_from(path):
    """Check a world folder or .zip, ask before replacing anything, then install it."""
    try:
        pending = prepare_import(path)
    except WorldImportError as err:
        print(f"[worlds] Import of {path} refused: {err}")
        show_world(note=(f"Import failed: {err}", ERROR_COLOR))
        return
    if not pending.conflict:
        finish_import(pending)
        return
    new = pending.info
    if pending.existing is not None:
        old = pending.existing.info
        question = (f"You already have '{old.name}' (v{old.version or '?'}). "
                    f"Replace it with this copy (v{new.version or '?'})?")
    else:
        question = (f"'{new.name}' has the same id as a built-in world and will be played "
                    "instead of it. Import it anyway?")
    ask(question, on_yes=lambda: finish_import(pending), on_no=pending.cancel)


def finish_import(pending):
    try:
        info = pending.commit()
    except WorldImportError as err:
        pending.cancel()
        show_world(note=(f"Import failed: {err}", ERROR_COLOR))
        return
    message = f"Imported '{info.name}'."
    if pending.problems:
        message += f" It has {len(pending.problems)} problem(s); see below."
        for problem in pending.problems:
            print(f"[worlds] {info.name}: {problem}")
    refresh_worlds(select_root=info.root, note=(message, OK_COLOR))


def delete_selected_world():
    entry = selected_world()
    if entry is None or entry.builtin:
        return

    def really_delete():
        try:
            delete_world(entry)
        except (WorldImportError, OSError) as err:
            show_world(note=(f"Couldn't delete it: {err}", ERROR_COLOR))
            return
        refresh_worlds(note=(f"Deleted '{entry.name}'.", OK_COLOR))

    ask(f"Delete '{entry.name}'? This can't be undone.", on_yes=really_delete)


def open_worlds_folder():
    if not desktop.open_folder(WORLDS_DIR):
        show_world(note=(f"Couldn't open the folder. It's at {WORLDS_DIR}", ERROR_COLOR))


world_list = ListBox(font, small_font, 820, rows=3, on_select=show_world,
                     empty_text="No worlds found")
world_details = TextBlock(small_font, 820, lines=5)
play_button = Button("Play", font, (0, 0), play_selected_world)
delete_button = Button("Delete", font, (0, 0), delete_selected_world)
worlds_menu.add(Label("Worlds", font))
worlds_menu.add(world_list)
worlds_menu.add(world_details)
worlds_menu.add(Row([play_button, delete_button,
                     Button("Open Folder", font, (0, 0), open_worlds_folder)]), space_before=4)
worlds_menu.add(Row([Button("Import Folder", font, (0, 0), lambda: import_with_dialog("folder")),
                     Button("Import .zip", font, (0, 0), lambda: import_with_dialog("zip")),
                     Button("Back", font, (0, 0), go_back)]))

# Yes / No question (over the Worlds menu)
confirm_text = TextBlock(font, 560, lines=4, align="center")
confirm_menu.add(confirm_text)
confirm_menu.add(Row([Button("Yes", font, (0, 0), lambda: answer(True)),
                      Button("No", font, (0, 0), lambda: answer(False))], spacing=60),
                 space_before=10)

# --- Character picker and editor (who you play as; see characters.py) ---

def open_picker(world_id, from_worlds=False, online=None):
    """online: {host, port, info, hosting} to play on a server instead of here."""
    try:
        world = open_world(world_id)
    except WorldError as err:
        print(f"[world] {err}")
        toast.show(str(err), ERROR_COLOR)
        return
    game.pending_world = world_id
    game.pending_world_name = world.info.name
    game.pick_checker = world.checker()
    game.picker_from_worlds = from_worlds
    game.online = online
    game.pick_rules = None
    if game.rules_query is not None:
        game.rules_query.close()
        game.rules_query = None
    if online is not None:
        pick_for.set_text(f"on {online['info'].get('name', 'a server')} ({world.info.name})")
        if online.get("hosting"):
            game.pick_rules = game.server.rules
        elif isinstance(online.get("rules"), dict):   # the master passed them on
            game.pick_rules = parse_rules(online["rules"], world)[0]
        elif online.get("host"):
            game.rules_query = NetClient(online["host"], online["port"], "rules")
        if game.pick_rules is not None:
            game.pick_checker = Checker(game.pick_rules.character_rule(world), world.root)
        pick_bottom.widgets = [pick_import, pick_export, pick_rules_button, pick_back]
    else:
        pick_for.set_text(f"for {world.info.name}")
        pick_bottom.widgets = [pick_import, pick_export, pick_back]
    pick_rules_button.enabled = game.pick_rules is not None
    refresh_characters(select_id=settings["last_character"])
    open_menu(pick_menu)


def use_pick_rules(rules):
    """The picked server's rules arrived: the badges and Play follow them now."""
    world = open_world(game.pending_world)
    game.pick_rules = rules
    game.pick_checker = Checker(rules.character_rule(world), world.root)
    pick_rules_button.enabled = True
    character = selected_character()
    refresh_characters(select_id=character.id if character else settings["last_character"],
                       note=game.pick_note)


def update_rules_query():
    """Called every frame while a server is asked for its rules."""
    query = game.rules_query
    query.poll()
    if query.status == "done":
        game.rules_query = None
        if pick_menu.visible and game.online is not None:
            use_pick_rules(parse_rules(query.info.get("rules"), open_world(game.pending_world))[0])
    elif not query.active:
        game.rules_query = None


def open_rules(mode, rules, world, title, back_to=None, **options):
    """Show the Rules screen (rulesmenu.py); Back returns to the menu `back_to`."""
    close_menu()
    rules_screen.open(rules, world, mode, title,
                      on_back=(lambda: open_menu(back_to)) if back_to is not None else None, **options)


def show_pick_rules():
    """The picker's Rules button: the server's rules (the host can change them)."""
    world = open_world(game.pending_world)
    name = game.online["info"].get("name", "the server")
    if game.online.get("hosting"):
        def save(rules):
            game.server.update_rules(rules)
            game.pick_rules = rules
        def back():   # the badges follow the rules just saved
            use_pick_rules(game.pick_rules)
            open_menu(pick_menu)
        open_rules("edit", game.server.rules, world, f"Rules of {name}", editable=game.server.rules.editing,
                   on_save=save)
        rules_screen.callbacks["on_back"] = back
    else:
        open_rules("view", game.pick_rules, world, f"Rules of {name}", back_to=pick_menu)


def edit_host_rules():
    """The Host screen's Rules button: the rules of the picked world's server, in its file."""
    world_id = host_world.value
    try:
        world = open_world(world_id)
    except WorldError as err:
        host_error.set_lines([(str(err), ERROR_COLOR)])
        return
    path = USER_DIR / "servers" / world_id / "rules.json"
    rules, problems = load_rules(path, world)
    for problem in problems:
        print(f"[rules] {problem}")
    note = (f"rules.json has {len(problems)} problem(s), left out (details in the console)."
            if problems else f"The rules for hosting {world.info.name}.")

    def save(new_rules):
        try:
            save_rules(path, new_rules)
        except OSError as err:
            return f"Couldn't save the rules: {err}"
        return None
    open_rules("edit", rules, world, "Rules", back_to=host_menu, note=note,
               editable=rules.editing, on_save=save)


def show_session_rules():
    """Pause > Rules: the rules of the server you're on (the host can change them)."""
    session, world = game.session, game.overworld.world
    name = session.server_info.get("name", "this server")
    if game.server is not None:
        open_rules("edit", game.server.rules, world, f"Rules of {name}", back_to=pause_menu,
                   editable=game.server.rules.editing, on_save=game.server.update_rules,
                   live="Saved. Everyone online gets the new rules now.")
    elif session.can("rules"):   # an admin (moderation.py)
        open_rules("edit", session.rules, world, f"Rules of {name}", back_to=pause_menu,
                   editable=session.rules.editing, on_save=session.send_rules,
                   live="Sent. Everyone online gets the new rules once the server has them.")
    else:
        open_rules("view", session.rules, world, f"Rules of {name}", back_to=pause_menu)


def show_changed_rules():
    """The rules changed while you played: they show (when you're free) until you agree."""
    session = game.session
    name = session.server_info.get("name", "the server")

    def leave():
        return_to_title()
        toast.show(f"You left {name}: playing there means agreeing to its rules.")
    open_rules("agree", session.rules, game.overworld.world, f"Rules of {name}",
               note=session.rules_note, on_agree=session.agree, on_leave=leave)


def refresh_characters(select_id=None, note=None):
    characters, problems = list_characters()
    for problem in problems:
        print(f"[characters] {problem}")
    game.characters = characters
    rows = []
    for character in characters:
        status = verdict_for(character).status
        color = {"stand_in": NOTE_COLOR, "blocked": ERROR_COLOR}.get(status, WHITE)
        rows.append((character.name, character_subtitle(character), color))
    index = next((i for i, c in enumerate(characters) if c.id == select_id), 0 if characters else None)
    character_list.set_items(rows, index)
    if problems and note is None:
        note = (f"{len(problems)} character file(s) couldn't be read; see the console.", ERROR_COLOR)
    show_character(note=note)


def character_subtitle(character):
    if game.online is not None:
        return "The server keeps their progress there"
    try:
        progress = load_progress(character.id, game.pending_world, repair=False)
    except SaveError:
        return "Their save here can't be read"
    if progress is None:
        return "Hasn't been here yet"
    room = progress.room.replace("_", " ").title()
    return f"LV {progress.lv}  -  {room}  -  saved {time_ago(progress.saved_at)}"


def verdict_for(character):
    """What the picked world's rules say about this character's look and voice."""
    return game.pick_checker.check(character)


def selected_character():
    index = character_list.selected
    return game.characters[index] if index is not None else None


def show_character(_index=None, note=None):
    game.pick_note = note   # kept if the picker refreshes by itself (the server's rules arriving)
    character = selected_character()
    for button in (pick_play, pick_edit, pick_delete, pick_export):
        button.enabled = character is not None
    pick_new.enabled = len(game.characters) < MAX_CHARACTERS
    lines = [note] if note else []
    if character is None:
        lines.append(("Make a character to play as. Each one keeps their own progress in "
                      "every world.", GREY))
    else:
        lines.append((character.bio, WHITE) if character.bio else ("(No bio.)", GREY))
        try:
            progress = (None if game.online is not None
                        else load_progress(character.id, game.pending_world, repair=False))
        except SaveError:
            progress = None
        if progress is not None:
            lines.append((f"Played here: {play_time_text(progress.play_time)}", GREY))
        verdict = verdict_for(character)
        if verdict.status == "blocked":
            lines.append((verdict.message + " Edit them to choose one that is.", ERROR_COLOR))
            pick_play.enabled = False
        elif verdict.status == "stand_in":
            lines.append((verdict.message, NOTE_COLOR))
        if game.online is not None and game.pick_rules is None and game.rules_query is not None:
            lines.append(("Getting this server's rules...", GREY))
        rule = game.pick_checker.rule
        if rule.looks == "approved" and not any(a.fingerprint in rule.approved_looks for a in list_looks()):
            lines.append(("You have none of the looks allowed here yet (content sharing will bring "
                          "them later).", GREY))
    character_details.set_lines(lines)


def play_selected_character():
    character = selected_character()
    if character is None or not game.pending_world or game.joining is not None:
        return
    if game.online is None:
        begin_world(game.pending_world, character)
    else:
        start_joining(character)


def start_joining(character):
    """Connect to the picked server as `character` (the picker shows how it goes)."""
    online = game.online
    verdict = verdict_for(character)
    if verdict.status == "blocked":
        return
    own_look = character_look(character)
    own_voice = character_voice(character)
    faces = character_portraits(character)
    if faces is not None and not faces.shareable:
        faces = None   # too big to send: others see them without portraits
    if game.identity is None:
        game.identity = load_identity()
    world = open_world(game.pending_world)
    hello = {"game": GAME_VERSION, "player": game.identity.public_hex,
             "world": {"id": world.info.id, "hash": content_hash(world.root)},
             "character": {"id": character.id, "name": character.name, "bio": character.bio,
                           "portraits": {"fp": faces.fingerprint, "faces": faces.names} if faces else None,
                           "look": {"name": character.sprite,
                                    "fp": own_look.fingerprint if own_look and own_look.usable else None},
                           "voice": character.voice,
                           "voice_fp": own_voice.fingerprint if own_voice and own_voice.usable else None}}
    if online.get("code"):   # across the internet, through the master server
        master = master_address(settings["master_server"])
        game.joining = NetClient(master[0], master[1], "join", hello, game.identity,
                                 dialer=InternetDialer(master, online["code"]))
    else:
        game.joining = NetClient(online["host"], online["port"], "join", hello, game.identity)
    own = {}
    for kind, asset in ((LOOK, own_look), (VOICE, own_voice)):
        if asset is not None and asset.usable and asset.source != "builtin":
            own[(kind, asset.fingerprint)] = asset.path
    if faces is not None:
        own[(PORTRAITS, faces.fingerprint)] = faces.folder
    game.exchange = Exchange(shared_store(), world.root, own)
    game.joining_character = character
    game.joining_stage = None
    pick_play.enabled = False
    character_details.set_lines([(f"Joining {online['info'].get('name', 'the server')}...", GREY)])


def update_joining():
    """Called every frame while joining: walk in once the server says welcome."""
    client = game.joining
    client.poll()
    if client.stage and client.stage != game.joining_stage:   # through the internet: say how
        game.joining_stage = client.stage
        character_details.set_lines([(client.stage, GREY)])
    if client.status == "joined":
        game.joining = None
        welcome = client.welcome
        world = open_world(game.pending_world)
        rules = parse_rules(welcome.get("rules"), world)[0]
        if game.online.get("hosting") or welcome.get("agreed") or rules.empty:
            if not welcome.get("agreed"):   # your own rules, as the host
                client.send({"t": "agree", "version": welcome.get("version")})
            begin_world(game.pending_world, game.joining_character, online=client)
        else:
            agree_before_joining(client, rules, world)
    elif not client.active:
        game.joining = None
        show_character(note=(client.error or "Couldn't join.", ERROR_COLOR))


def agree_before_joining(client, rules, world):
    """Joined, but the rules come first: "I agree" walks in, Leave goes back."""
    game.pending_join = client
    welcome = client.welcome
    name = str(welcome.get("server", {}).get("name", "the server"))[:40]
    wear = welcome.get("wear") if isinstance(welcome.get("wear"), dict) else {}
    reasons = " ".join(str(r) for r in (wear.get("reasons") or [])[:4])[:300]

    def agreed():
        game.pending_join = None
        client.send({"t": "agree", "version": welcome.get("version")})
        begin_world(game.pending_world, game.joining_character, online=client)

    def leave():
        game.pending_join = None
        client.close()
        open_menu(pick_menu)
        show_character(note=("To play there, you need to agree to its rules.", ERROR_COLOR))
    open_rules("agree", rules, world, f"Rules of {name}",
               note=f"Read the rules of {name}, then agree to play there.",
               character_note=reasons or None, on_agree=agreed, on_leave=leave)


def update_pending_join():
    """While the rules wait for "I agree": keep the connection going, notice if it ends."""
    client = game.pending_join
    client.backlog.extend(client.poll())   # kept for the session once they agree
    if not client.active:
        game.pending_join = None
        rules_screen.close()
        open_menu(pick_menu)
        show_character(note=(client.error or "Lost the connection to the server.", ERROR_COLOR))


def leave_online_picker():
    """Back out of a server's picker: to the Join screen, or (hosting) stop the server."""
    hosting = game.online is not None and game.online.get("hosting")
    if game.joining is not None:
        game.joining.close()
        game.joining = None
    game.online = None
    if hosting:
        leave_online("The host stopped hosting.")
        open_host_menu(note=("Stopped hosting.", GREY))
    else:
        open_join_menu()


def open_editor(character=None):
    """Make a new character (None) or change one."""
    game.editing = character
    edit_title.set_text("Edit character" if character else "New character")
    name_field.set_text(character.name if character else "")
    bio_field.set_text(character.bio if character else "")
    game.edit_look = character.sprite if character else "player"
    game.edit_voice = character.voice if character else "default"
    game.edit_portrait = character.portrait if character else ""
    game.edit_spells = list(character.spells) if character else []
    game.edit_attacks = list(character.attacks) if character else []
    edit_error.set_text("")
    show_edit_choices()
    open_menu(edit_menu)
    name_field.focus()


def edit_look_asset():
    """The look being chosen in the editor (the character's own, or from the library)."""
    if game.edit_look == OWN:
        path = game.editing.own_look_file() if game.editing is not None else None
        return look_asset(path, "character", OWN) if path is not None else None
    return find(list_looks(), game.edit_look)


def edit_voice_asset():
    if game.edit_voice == OWN:
        path = game.editing.own_voice_file() if game.editing is not None else None
        return voice_asset(path, "character", OWN) if path is not None else None
    return find(list_voices(), game.edit_voice)


def edit_portraits():
    return load_portraits(game.editing.portraits_dir) if game.editing is not None else None


def show_edit_choices():
    """The chosen look, voice and portraits, on the editor's buttons and preview."""
    look, voice, faces = edit_look_asset(), edit_voice_asset(), edit_portraits()
    spells_button.set_text(f"Spells: {len(game.edit_spells)}" if game.edit_spells else "Spells: none")
    attacks_button.set_text(f"Attacks: {len(game.edit_attacks)}" if game.edit_attacks else "Attacks: none")
    look_button.set_text(f"Look: {look.title if look else game.edit_look}")
    voice_button.set_text(f"Voice: {voice.title if voice else game.edit_voice}")
    count = len(faces.names) if faces else 0
    portraits_button.set_text(f"Portraits: {count} face{'s' if count != 1 else ''}" if count
                              else "Portraits: none")
    look_preview.set_sheet(load_look_file(look.path)[0] if look is not None and look.usable
                           else load_look("player")[0])


def open_portraits(note=None):
    """The character's faces: pick their usual expression, open the folder to add more."""
    faces = edit_portraits()
    portrait_strip.set_faces(faces, game.edit_portrait)
    lines = [note] if note else []
    if game.editing is None:
        lines.append(("Save the character first: their portraits live in their own folder.", NOTE_COLOR))
    elif faces is None:
        lines.append(("No portraits yet. Put one .png per expression (neutral.png, happy.png...) in "
                      "their Portraits Folder, then press Refresh.", GREY))
    else:
        if not faces.shareable:
            lines.append((f"These are {faces.total_bytes >> 10} KB: over 256 KB, so others won't see "
                          "them online. Smaller images fix that.", NOTE_COLOR))
        lines.append(("Click a face to make it their usual expression.", GREY))
        for problem in faces.problems[:2]:
            lines.append((problem, ERROR_COLOR))
    portrait_details.set_lines(lines)
    portrait_for.set_text(f"for {game.editing.name}" if game.editing else "")
    show_portrait()
    portraits_folder_button.enabled = game.editing is not None
    open_menu(portrait_menu)


def show_portrait():
    faces = portrait_strip.faces
    name = portrait_strip.selected
    if faces is not None and name is not None:
        image = faces.surface(name)
        w, h = image.get_size()
        scale = max(1, min(170 // max(w, 1), 170 // max(h, 1)))
        portrait_big.set_image(pygame.transform.scale(image, (w * scale, h * scale)), name)
    else:
        portrait_big.set_image(None, "")


def pick_portrait(name):
    game.edit_portrait = name
    show_portrait()


def open_portraits_folder():
    if game.editing is None:
        return
    folder = game.editing.portraits_dir
    if not desktop.open_folder(folder):
        open_portraits(note=(f"Couldn't open it. It's at {folder}", ERROR_COLOR))


def open_spells(note=None):
    """The editor's Spells: what this character can cast in battles (they cost TP)."""
    rows = []
    for spell_id, spell in SPELLS.items():
        chosen = spell_id in game.edit_spells
        rows.append((f"{spell.name}  -  {spell.tp}% TP", ("Known. " if chosen else "") + spell.description,
                     YELLOW if chosen else WHITE))
    spell_list.set_items(rows)
    spell_note.set_lines([(note or f"{len(game.edit_spells)} of 4 chosen. Click one to learn or forget it.", GREY)])
    open_menu(spell_menu)


def toggle_spell(index):
    spell_id = list(SPELLS)[index]
    if spell_id in game.edit_spells:
        game.edit_spells.remove(spell_id)
    elif len(game.edit_spells) >= 4:
        return open_spells("Up to 4 spells. Forget one first.")
    else:
        game.edit_spells.append(spell_id)
    open_spells()


def open_attacks(note=None):
    """The editor's Attacks: the patterns this character attacks with in battles between
    players (FIGHT picks one): the game's patterns, which every world has, then your own
    (UserData/patterns, 15b), which go with you into the battle."""
    book = PatternBook()
    own = [e for e in list_patterns(yours()) if e.usable]
    have = {OWN_ATTACK + e.id for e in own}
    game.edit_attacks = [a for a in game.edit_attacks if not a.startswith(OWN_ATTACK) or a in have]   # (deleted since)
    game.attack_ids = book.names() + [OWN_ATTACK + e.id for e in own]
    rows = []
    for pattern_id in book.names():
        chosen = pattern_id in game.edit_attacks
        rows.append((book.get(pattern_id).name, ("Chosen. " if chosen else "") +
                     f"{book.get(pattern_id).duration:.0f} seconds of bullets", YELLOW if chosen else WHITE))
    for entry in own:
        chosen = OWN_ATTACK + entry.id in game.edit_attacks
        rows.append((entry.name, ("Chosen. " if chosen else "") + f"Yours. {entry.duration:g} seconds of bullets",
                     YELLOW if chosen else WHITE))
    attack_list.set_items(rows)
    attack_note.set_lines([(note or f"{len(game.edit_attacks)} of 4 chosen. Click to add or remove. "
                            "(None: Rain and Aimed shots.)", GREY)])
    open_menu(attack_menu)


def new_attack():
    """Attacks > New attack: make a pattern; once it's saved it's one of this character's attacks."""
    game.attack_flow = True
    close_menu()
    pattern_screen.new_attack(on_cancel=lambda: (setattr(game, "attack_flow", False), open_attacks()))


def toggle_attack(index):
    pattern_id = game.attack_ids[index]
    if pattern_id in game.edit_attacks:
        game.edit_attacks.remove(pattern_id)
    elif len(game.edit_attacks) >= 4:
        return open_attacks("Up to 4 attacks. Remove one first.")
    else:
        game.edit_attacks.append(pattern_id)
    open_attacks()


def return_to_editor():
    show_edit_choices()
    open_menu(edit_menu)


def finish_edit():
    name, problem = check_name(name_field.text, game.characters, editing=game.editing)
    if problem:
        edit_error.set_text(problem, ERROR_COLOR)
        name_field.focus()
        return
    bio = clean_text(bio_field.text, MAX_BIO)
    if game.editing is not None:
        character = game.editing
        character.name, character.bio = name, bio
        character.sprite, character.voice = game.edit_look, game.edit_voice
        character.portrait = game.edit_portrait
    else:
        character = new_character(name, bio, game.edit_look, game.edit_voice)
    character.spells = list(game.edit_spells)
    character.attacks = list(game.edit_attacks)
    try:
        save_character(character)
    except OSError as err:
        edit_error.set_text(f"Couldn't save the character ({err}).", ERROR_COLOR)
        return
    message = f"Saved {character.name}." if game.editing else f"Made {character.name}."
    refresh_characters(select_id=character.id, note=(message, OK_COLOR))
    open_menu(pick_menu)


# --- Look gallery and voice list (see assets.py and gallery.py) ---

def rule_badge(kind):
    """A badge for each look or voice: allowed or not by the picked world's rules.
    None when that world lets anything in (then tiles just say Built-in / Yours)."""
    checker = game.pick_checker
    if checker is None or (checker.rule.looks if kind == LOOK else checker.rule.voices) == "any":
        return None
    return lambda asset: (("Allowed", OK_COLOR) if checker.allows(asset)
                          else ("Not allowed", ERROR_COLOR))


def report_problems(assets):
    """Print each look or voice problem to the console once."""
    new = [a.problem for a in assets if a.problem and a.problem not in game.look_problems]
    for problem in new:
        print(f"[assets] {problem}")
    game.look_problems.update(new)


def open_look_gallery(note=None, select=None):
    own = game.editing.own_look_file() if game.editing is not None else None
    looks = ([look_asset(own, "character", OWN)] if own is not None else []) + list_looks()
    report_problems(looks)
    badge = rule_badge(LOOK)
    gallery_for.set_text(f"Badges show what {game.pending_world_name} allows" if badge else
                         "Double-click a look to wear it")
    look_grid.set_looks(looks, select or game.edit_look, badge)
    show_gallery_look(note)
    open_menu(gallery_menu)


def show_gallery_look(note=None):
    asset = look_grid.selected_asset
    big_preview.set_sheet(look_grid.sheet(asset))
    choose_look_button.enabled = asset is not None and asset.usable
    copy_look_button.enabled = asset is not None and asset.fingerprint is not None
    own_look_button.enabled = (asset is not None and asset.usable and asset.source != "character"
                               and game.editing is not None)
    lines = [note] if note else []
    if asset is None:
        lines.append(("No looks yet. Put a look's .png and .json in the Looks Folder, "
                      "then press Refresh.", GREY))
    elif not asset.usable:
        lines.append((asset.problem, ERROR_COLOR))
    else:
        lines.append((f"{asset.title}  -  {SOURCE_NAMES[asset.source]}  -  "
                      f"fingerprint {asset.short}...", WHITE))
        if asset.warnings:
            lines.append((f"{len(asset.warnings)} small problem(s): {asset.warnings[0]}",
                          NOTE_COLOR))
    gallery_details.set_lines(lines)


def choose_look():
    asset = look_grid.selected_asset
    if asset is not None and asset.usable:
        game.edit_look = asset.name
        return_to_editor()


def make_own(kind):
    """Copy the selected library look or voice into the character's folder, as theirs."""
    character = game.editing
    asset = look_grid.selected_asset if kind == LOOK else selected_voice()
    if character is None or asset is None or not asset.usable:
        return
    try:
        if kind == LOOK:
            for old in list(character.folder.glob("look.*")) + [character.folder / "look.png"]:
                if old.is_file():
                    old.unlink()
            data = json.loads(asset.path.read_bytes())
            image = data.get("image", asset.path.stem + ".png") if isinstance(data, dict) else ""
            image_name = image if "image" in data else "look.png"   # (keeps its fingerprint)
            shutil.copyfile(asset.path.with_name(image), character.folder / image_name)
            shutil.copyfile(asset.path, character.folder / "look.json")
            game.edit_look = OWN
            open_look_gallery(note=(f"{asset.title} is now {character.name}'s own: it travels with "
                                    "them when you export or share them.", OK_COLOR), select=OWN)
        else:
            for ext in (".wav", ".ogg"):
                (character.folder / f"voice{ext}").unlink(missing_ok=True)
            shutil.copyfile(asset.path, character.folder / f"voice{asset.path.suffix.lower()}")
            game.edit_voice = OWN
            open_voice_list(note=(f"{asset.title} is now {character.name}'s own voice.", OK_COLOR),
                            select=OWN)
    except (OSError, ValueError) as err:
        show = show_gallery_look if kind == LOOK else show_voice
        show(note=(f"Couldn't copy it: {err}", ERROR_COLOR))


def copy_fingerprint(asset, show):
    if asset is None or asset.fingerprint is None:
        return
    if desktop.copy_text(asset.fingerprint):
        show(note=("Copied its fingerprint. Paste it into a rule's approved list.", OK_COLOR))
    else:
        show(note=(f"Couldn't copy it here. The fingerprint is {asset.fingerprint}", NOTE_COLOR))


def open_asset_folder(folder, what, show):
    if desktop.open_folder(folder):
        show(note=(f"Put {what} there, then press Refresh.", GREY))
    else:
        show(note=(f"Couldn't open it. It's at {folder}", ERROR_COLOR))


def open_voice_list(note=None, select=None):
    own = game.editing.own_voice_file() if game.editing is not None else None
    voices = ([voice_asset(own, "character", OWN)] if own is not None else []) + list_voices()
    report_problems(voices)
    game.voices = voices
    badge = rule_badge(VOICE)
    voice_for.set_text(f"Badges show what {game.pending_world_name} allows" if badge else
                       "Click a voice to hear it")
    rows = []
    for voice in voices:
        if not voice.usable:
            subtitle = "Broken - select it to see why"
        else:
            subtitle = SOURCE_NAMES[voice.source] + (f"  -  {badge(voice)[0]}" if badge else "")
        rows.append((voice.title, subtitle, WHITE if voice.usable else GREY))
    names = [v.name for v in voices]
    wanted = select or game.edit_voice
    voice_list.set_items(rows, names.index(wanted) if wanted in names else (0 if names else None))
    show_voice(note=note)
    open_menu(voice_menu)


def selected_voice():
    index = voice_list.selected
    return game.voices[index] if index is not None and index < len(game.voices) else None


def show_voice(index=None, note=None):
    voice = selected_voice()
    usable = voice is not None and voice.usable
    choose_voice_button.enabled = play_voice_button.enabled = usable
    copy_voice_button.enabled = voice is not None and voice.fingerprint is not None
    own_voice_button.enabled = usable and voice.source != "character" and game.editing is not None
    lines = [note] if note else []
    if voice is None:
        lines.append(("No voices. Put a .wav or .ogg in the Voices Folder, then press "
                      "Refresh.", GREY))
    elif not usable:
        lines.append((voice.problem, ERROR_COLOR))
    else:
        lines.append((f"{voice.title}  -  {SOURCE_NAMES[voice.source]}  -  "
                      f"fingerprint {voice.short}...", WHITE))
        if index is not None:
            play_sample(voice)   # clicking a voice plays it
    voice_details.set_lines(lines)


def play_sample(voice=None):
    voice = voice or selected_voice()
    if voice is not None and voice.usable:
        game.sample = [voice.path, 6, 0.0]   # a few blips, like someone talking


def choose_voice():
    voice = selected_voice()
    if voice is not None and voice.usable:
        game.edit_voice = voice.name
        return_to_editor()


def refresh_voices():
    voice = selected_voice()
    open_voice_list(note=("Voices reloaded.", OK_COLOR), select=voice.name if voice else None)


def refresh_looks():
    asset = look_grid.selected_asset
    open_look_gallery(note=("Looks reloaded.", OK_COLOR), select=asset.name if asset else None)


def export_selected_character():
    character = selected_character()
    if character is None:
        return
    try:
        path = export_character(character)
    except OSError as err:
        show_character(note=(f"Couldn't export {character.name}: {err}", ERROR_COLOR))
        return
    desktop.open_folder(path.parent)
    show_character(note=(f"Exported {character.name} to {path.name} (in UserData/exports). "
                         "Send that file to share them.", OK_COLOR))


def import_character_with_dialog():
    path = desktop.pick_zip("Choose a character's .zip")
    if path is None and not desktop.dialogs_available():
        show_character(note=("Drag a character's .zip onto this window to import it.", GREY))
    elif path is not None:
        import_character_from(path)


def import_character_from(path):
    try:
        pending = prepare_character_import(path)
    except CharacterImportError as err:
        print(f"[characters] Import of {path} refused: {err}")
        refresh_characters(note=(f"Import failed: {err}", ERROR_COLOR))
        return
    if pending.existing is None:
        finish_character_import(pending, keep_both=False)
        return
    game.importing = pending

    def when(stamp):
        return time.strftime("%d %b %Y, %H:%M", time.localtime(stamp)) if stamp else "unknown"
    clash_text.set_lines([
        (f"You already have {pending.existing.name}.", WHITE),
        (f"Yours: changed {when(pending.existing_changed)}.  Imported: changed {when(pending.changed)}.", GREY),
        ("Replace: the imported one takes its place, keeping all its progress.", GREY),
        ("Keep Both: it becomes a separate character with no progress yet.", GREY)])
    open_menu(clash_menu)


def finish_character_import(pending, keep_both):
    game.importing = None
    try:
        character = pending.commit(keep_both=keep_both)
    except CharacterImportError as err:
        pending.cancel()
        refresh_characters(note=(f"Import failed: {err}", ERROR_COLOR))
        open_menu(pick_menu)
        return
    refresh_characters(select_id=character.id, note=(f"Imported {character.name}.", OK_COLOR))
    open_menu(pick_menu)


def cancel_character_import():
    if game.importing is not None:
        game.importing.cancel()
        game.importing = None
    refresh_characters(note=("Import cancelled.", GREY))
    open_menu(pick_menu)


def delete_selected_character():
    character = selected_character()
    if character is None:
        return

    def really_delete():
        try:
            delete_character(character)
        except OSError as err:
            refresh_characters(select_id=character.id,
                               note=(f"Couldn't delete them: {err}", ERROR_COLOR))
            return
        refresh_characters(note=(f"Deleted {character.name}.", OK_COLOR))

    ask(f"Delete {character.name}? Their progress in every world goes too. "
        "This can't be undone.", on_yes=really_delete, back_to=pick_menu)


pick_for = Label("", small_font, color=GREY)
character_list = ListBox(font, small_font, 820, rows=3, on_select=show_character,
                         empty_text="No characters yet")
character_details = TextBlock(small_font, 820, lines=4)
pick_play = Button("Play", font, (0, 0), play_selected_character)
pick_new = Button("New", font, (0, 0), lambda: open_editor(None))
pick_edit = Button("Edit", font, (0, 0), lambda: open_editor(selected_character()))
pick_delete = Button("Delete", font, (0, 0), delete_selected_character)
pick_menu.add(Label("Choose a character", font))
pick_menu.add(pick_for)
pick_menu.add(character_list, space_before=4)
pick_menu.add(character_details)
pick_menu.add(Row([pick_play, pick_new, pick_edit, pick_delete]), space_before=4)
pick_back = Button("Back", font, (0, 0), go_back)
pick_rules_button = Button("Rules", font, (0, 0), show_pick_rules)
pick_import = Button("Import", font, (0, 0), import_character_with_dialog)
pick_export = Button("Export", font, (0, 0), export_selected_character)
pick_bottom = Row([pick_import, pick_export, pick_back], spacing=40)
pick_menu.add(pick_bottom)

edit_title = Label("New character", font)
name_field = TextField(font, 600, MAX_NAME, placeholder="Name",
                       on_enter=lambda: bio_field.focus())
bio_field = TextField(small_font, 600, MAX_BIO, lines=3,
                      placeholder="A few words about them (optional)", on_enter=finish_edit)
look_button = Button("Look: Default", font, (0, 0), lambda: open_look_gallery(), padding=5)
voice_button = Button("Voice: Default", font, (0, 0), lambda: open_voice_list(), padding=5)
portraits_button = Button("Portraits: none", font, (0, 0), lambda: open_portraits(), padding=5)
look_preview = SpritePreview()
edit_error = TextBlock(small_font, 600, lines=2, align="center")
edit_menu.add(edit_title)
edit_menu.add(Label("Name", small_font, color=GREY), space_before=2)
edit_menu.add(name_field)
edit_menu.add(Label("Bio", small_font, color=GREY))
edit_menu.add(bio_field)
edit_menu.add(Row([look_preview, Column([look_button, voice_button, portraits_button], spacing=2)],
                  spacing=30))
edit_menu.add(edit_error)
spells_button = Button("Spells: none", small_font, (0, 0), lambda: open_spells())
attacks_button = Button("Attacks: none", small_font, (0, 0), lambda: open_attacks())
edit_menu.add(Row([Button("Save", font, (0, 0), finish_edit), spells_button, attacks_button,
                   Button("Cancel", font, (0, 0), go_back)], spacing=34))
spell_list = ListBox(font, small_font, 820, rows=4, on_select=toggle_spell)
spell_note = TextBlock(small_font, 820, lines=1, align="center")
spell_menu.add(Label("Spells", font))
spell_menu.add(Label("What this character can cast in battles (MAGIC). Spells cost TP.", small_font, color=GREY))
spell_menu.add(spell_list)
spell_menu.add(spell_note)
spell_menu.add(Button("Done", font, (0, 0), return_to_editor))
attack_list = ListBox(font, small_font, 820, rows=4, on_select=toggle_attack)
attack_note = TextBlock(small_font, 820, lines=1, align="center")
attack_menu.add(Label("Attacks", font))
attack_menu.add(Label("What this character attacks with in battles between players (FIGHT).", small_font, color=GREY))
attack_menu.add(attack_list)
attack_menu.add(attack_note)
attack_menu.add(Row([Button("New attack", font, (0, 0), new_attack),
                     Button("Done", font, (0, 0), return_to_editor)], spacing=60))

gallery_for = Label("", small_font, color=GREY)
big_preview = SpritePreview(size=(180, 310), zoom=6)
look_grid = LookGrid(font, small_font, on_select=show_gallery_look, on_choose=choose_look)
gallery_details = TextBlock(small_font, 980, lines=3)
choose_look_button = Button("Choose", font, (0, 0), choose_look)
copy_look_button = Button("Copy Fingerprint", font, (0, 0),
                          lambda: copy_fingerprint(look_grid.selected_asset, show_gallery_look))
gallery_menu.add(Label("Choose a look", font))
gallery_menu.add(gallery_for)
gallery_menu.add(Row([big_preview, look_grid], spacing=30), space_before=4)
gallery_menu.add(gallery_details)
own_look_button = Button("Make Own", font, (0, 0), lambda: make_own(LOOK))
gallery_menu.add(Row([choose_look_button, own_look_button, copy_look_button,
                      Button("Refresh", font, (0, 0), refresh_looks),
                      Button("Folder", font, (0, 0), lambda: open_asset_folder(
                          USER_SPRITES_DIR, "a look's .png and .json", show_gallery_look)),
                      Button("Back", font, (0, 0), go_back)], spacing=12))

voice_for = Label("", small_font, color=GREY)
voice_list = ListBox(font, small_font, 820, rows=4, on_select=show_voice, empty_text="No voices")
voice_details = TextBlock(small_font, 820, lines=2)
choose_voice_button = Button("Choose", font, (0, 0), choose_voice)
play_voice_button = Button("Play", font, (0, 0), play_sample)
copy_voice_button = Button("Copy Fingerprint", font, (0, 0),
                           lambda: copy_fingerprint(selected_voice(), show_voice))
voice_menu.add(Label("Choose a voice", font))
voice_menu.add(voice_for)
voice_menu.add(voice_list, space_before=4)
voice_menu.add(voice_details)
own_voice_button = Button("Make Own", font, (0, 0), lambda: make_own(VOICE))
voice_menu.add(Row([choose_voice_button, play_voice_button, own_voice_button, copy_voice_button],
                   spacing=24))
voice_menu.add(Row([Button("Refresh", font, (0, 0), refresh_voices),
                    Button("Voices Folder", font, (0, 0), lambda: open_asset_folder(
                        USER_VOICES_DIR, "a .wav or .ogg", show_voice)),
                    Button("Back", font, (0, 0), go_back)], spacing=40))

portrait_for = Label("", small_font, color=GREY)
portrait_strip = PortraitStrip(small_font, width=900, on_pick=pick_portrait, keys=True)
portrait_big = FacePreview(small_font, (180, 180))
portrait_details = TextBlock(small_font, 900, lines=3, align="center")
portraits_folder_button = Button("Portraits Folder", font, (0, 0), open_portraits_folder)
portrait_menu.add(Label("Portraits", font))
portrait_menu.add(portrait_for)
portrait_menu.add(portrait_big, space_before=4)
portrait_menu.add(portrait_strip)
portrait_menu.add(portrait_details)
portrait_menu.add(Row([portraits_folder_button,
                       Button("Refresh", font, (0, 0), lambda: open_portraits(note=("Portraits reloaded.", OK_COLOR))),
                       Button("Done", font, (0, 0), go_back)], spacing=40))

# Replace / Keep both / Cancel, when importing a character you already have
clash_text = TextBlock(small_font, 760, lines=7, align="center")
clash_menu.add(Label("Import a character", font))
clash_menu.add(clash_text)
clash_menu.add(Row([Button("Replace", font, (0, 0), lambda: finish_character_import(game.importing, False)),
                    Button("Keep Both", font, (0, 0), lambda: finish_character_import(game.importing, True)),
                    Button("Cancel", font, (0, 0), cancel_character_import)], spacing=40))

# --- Host and Join (see server.py, netclient.py and online.py) ---

def open_host_menu(note=None):
    entries = [e for e in list_worlds() if e.info is not None]
    ids = [e.info.id for e in entries] or ["sandbox"]
    names = {e.info.id: e.info.name for e in entries}
    current = host_world.value if host_world.value in ids else ("sandbox" if "sandbox" in ids else ids[0])
    host_world.set_options(ids, current, names)
    host_name_field.set_text(settings["host_name"] or "My server")
    host_port_field.set_text(str(settings["host_port"]))
    host_lan.set_value(settings["show_on_lan"])
    has_master = bool(settings["master_server"].strip())
    host_public.enabled = has_master
    host_public.set_value(settings["list_publicly"] and has_master)
    host_router.set_value(settings["open_router_port"])
    if note:
        host_error.set_lines([note])
    elif not has_master:
        host_error.set_lines([("No master server is set (Settings), so only your network and people "
                               "with your address can join.", GREY)])
    else:
        host_error.set_lines([("You'll get a join code to give friends.", GREY)])
    open_menu(host_menu)


def toggle_router(value):
    """Opening a port on the router needs a yes to a warning first."""
    if not value:
        set_setting(settings, "open_router_port", False)
        return
    host_router.set_value(False)

    def agreed():
        host_router.set_value(True)
        set_setting(settings, "open_router_port", True)
    ask("Open a port on your router? Anyone online who finds it can try to connect. "
        "It closes when you stop hosting.", on_yes=agreed, back_to=host_menu)


def start_hosting():
    name = " ".join(host_name_field.text.split())
    if not name:
        host_error.set_lines([("Give the server a name.", ERROR_COLOR)])
        return
    try:
        port = int(host_port_field.text.strip())
        if not 1024 <= port <= 65535:
            raise ValueError
    except ValueError:
        host_error.set_lines([("The port must be a number from 1024 to 65535 (7777 is usual).",
                               ERROR_COLOR)])
        return
    try:
        master = master_address(settings["master_server"])
    except ValueError as err:
        host_error.set_lines([(f"The master server setting isn't an address ({err}).", ERROR_COLOR)])
        return
    set_setting(settings, "host_name", name)
    set_setting(settings, "host_port", port)
    set_setting(settings, "show_on_lan", host_lan.value)
    if master is not None:
        set_setting(settings, "list_publicly", host_public.value)
    world_id = host_world.value
    try:
        if game.identity is None:
            game.identity = load_identity()
        server = Server(world_id, port, name, data_dir=USER_DIR / "servers" / world_id,
                        lan=host_lan.value, master=master, listed=host_public.value and master is not None,
                        upnp=host_router.value, owner=game.identity.player_id)   # you own it
        server.start()
    except (WorldError, OSError) as err:
        host_error.set_lines([(str(err), ERROR_COLOR)])
        return
    server.run_in_background()
    game.server = server
    open_picker(world_id, online={"host": "127.0.0.1", "port": server.port,
                                  "info": server.info(), "hosting": True})


def open_join_menu(note=None):
    if game.finder is None:
        try:
            game.finder = LanFinder()
        except OSError as err:
            note = note or (f"Can't look for games on your network ({err}).", ERROR_COLOR)
    join_address_field.set_text(settings["join_address"])
    game.lan_shown = None
    game.online_games, game.master_problem, game.listed_at = [], None, -100.0
    game.master_list = None
    update_lan_list()
    hint = ("Pick a game, or type an address or join code." if settings["master_server"].strip()
            else "Pick a game, or type an address.")
    join_status.set_lines([note] if note else [(hint, GREY)])
    open_menu(join_menu)


def update_online_list():
    """Ask the master for its public list now and then while the Join screen is open."""
    try:
        master = master_address(settings["master_server"])
    except ValueError:
        master = None
    if master is None:
        return
    if game.master_list is not None and game.master_list.done:
        query, game.master_list = game.master_list, None
        if query.error:
            game.master_problem, game.online_games = query.error, []
            if not game.asking and not game.finding:
                join_status.set_lines([(query.error, GREY)])
        else:
            games = query.result.get("servers") if query.result else None
            game.online_games = [g for g in games if isinstance(g, dict)][:50] if isinstance(games, list) else []
            game.master_problem = None
    if game.master_list is None and game.time - game.listed_at >= 15:
        game.listed_at = game.time
        game.master_list = MasterQuery(master, {"t": "list"})


def update_lan_list():
    """Refresh the list of games on the network (only when something changed)."""
    if game.finder is not None:
        game.finder.poll()
        servers = game.finder.servers
    else:
        servers = []
    update_online_list()
    servers = servers + [dict(g, address=None) for g in game.online_games]
    shown = [(s["address"], s.get("code"), s.get("players"), s.get("name")) for s in servers]
    if shown == game.lan_shown:
        return
    game.lan_shown = shown
    selected = lan_list.selected
    old = ((game.lan_servers[selected]["address"], game.lan_servers[selected].get("code"))
           if selected is not None and selected < len(game.lan_servers) else None)
    game.lan_servers = servers
    rows = []
    for server in servers:
        world = server.get("world") if isinstance(server.get("world"), dict) else {}
        ok = server.get("protocol") == PROTOCOL
        where = (f"{server['address'][0]}:{server['address'][1]}" if server["address"]
                 else f"online, code {server.get('code')}")
        detail = (f"{world.get('name', '?')}  -  {server.get('players', '?')}/{server.get('max', '?')}"
                  f" players  -  {where}") if ok else "A different version of the game"
        rows.append((str(server.get("name", "?"))[:40], detail, WHITE if ok else GREY))
    keys = [(s["address"], s.get("code")) for s in servers]
    lan_list.set_items(rows, keys.index(old) if old in keys else None)


def pick_lan_server(index):
    if index is not None and index < len(game.lan_servers):
        server = game.lan_servers[index]
        if server["address"]:
            join_address_field.set_text(f"{server['address'][0]}:{server['address'][1]}")
        else:
            join_address_field.set_text(str(server.get("code", "")))


def join_typed_address():
    code = normalize_code(join_address_field.text)
    if code is not None:
        return join_by_code(code)
    try:
        host, port = parse_address(join_address_field.text)
    except ValueError as err:
        join_status.set_lines([(str(err), ERROR_COLOR)])
        return
    set_setting(settings, "join_address", join_address_field.text.strip())
    if game.asking is not None:
        game.asking.close()
    game.asking = NetClient(host, port, "info")
    game.asking_address = (host, port)
    join_status.set_lines([(f"Asking {host}:{port}...", GREY)])


def join_by_code(code):
    try:
        master = master_address(settings["master_server"])
    except ValueError:
        master = None
    if master is None:
        join_status.set_lines([("Join codes need a master server. Set its address in Settings.",
                                ERROR_COLOR)])
        return
    set_setting(settings, "join_address", code)
    game.finding, game.finding_code = MasterQuery(master, {"t": "find", "code": code}), code
    join_status.set_lines([(f"Looking up {code}...", GREY)])


def update_finding():
    """Called every frame while the master looks up a join code."""
    query = game.finding
    if not query.done:
        return
    game.finding = None
    if query.error:
        join_status.set_lines([(query.error, ERROR_COLOR)])
    elif query.result.get("t") == "found" and isinstance(query.result.get("info"), dict):
        server_answered(query.result["info"], code=query.result.get("code", game.finding_code),
                        rules=query.result.get("rules"))
    else:
        join_status.set_lines([("The master server answered oddly.", ERROR_COLOR)])


def update_asking():
    """Called every frame while asking a server about itself."""
    client = game.asking
    client.poll()
    if client.status == "done":
        game.asking = None
        server_answered(client.info, *game.asking_address)
    elif not client.active:
        game.asking = None
        join_status.set_lines([(client.error or "No answer.", ERROR_COLOR)])


def server_answered(info, host=None, port=None, code=None, rules=None):
    """A server described itself: check we can play there, then pick a character.
    code: reached through the master server by its join code (host and port are None)."""
    world = info.get("world") if isinstance(info.get("world"), dict) else {}
    name = str(info.get("name", "The server"))[:40]
    if info.get("protocol") != PROTOCOL:
        problem = (f"{name} runs a different version of Linked Reality "
                   f"({str(info.get('game'))[:12]}; you have {GAME_VERSION}).")
    elif info.get("players", 0) >= info.get("max", 1):
        problem = f"{name} is full."
    else:
        try:
            local = open_world(str(world.get("id")))
            problem = None
            if content_hash(local.root) != world.get("hash"):
                problem = (f"{name} runs {world.get('name', 'a world')}, but your copy is different "
                           "from theirs. You both need the same version.")
        except WorldError:
            problem = (f"{name} runs {world.get('name', 'a world')} ({world.get('id')}), which you "
                       "don't have. Import it from the Worlds menu (content sharing will download "
                       "worlds later).")
    if problem:
        join_status.set_lines([(problem, ERROR_COLOR)])
        return
    if game.finder is not None:
        game.finder.close()
        game.finder = None
    open_picker(world["id"], online={"host": host, "port": port, "code": code, "info": info,
                                     "rules": rules, "hosting": False})


host_world = Cycle("World", font, ["sandbox"], "sandbox")
host_name_field = TextField(font, 420, 40, placeholder="Server name")
host_port_field = TextField(font, 150, 5, placeholder="7777")
host_lan = Toggle("On my network", font, True, lambda value: None)
host_public = Toggle("List publicly", font, False, lambda value: None)
host_router = Toggle("Open router port", font, False, toggle_router)
SECURITY_NOTE = "Not encrypted yet: don't share passwords or personal info in-game."
host_error = TextBlock(small_font, 640, lines=2, align="center")
host_menu.add(Label("Host a game", font))
host_menu.add(Label(SECURITY_NOTE, small_font, color=GREY))
host_menu.add(host_world, space_before=8)
host_menu.add(Row([Column([Label("Server name", small_font, color=GREY), host_name_field], spacing=4),
                   Column([Label("Port", small_font, color=GREY), host_port_field], spacing=4)],
                  spacing=24))
host_menu.add(Row([host_lan, host_public], spacing=40))
host_menu.add(host_router)
host_menu.add(host_error)
host_menu.add(Row([Button("Start", font, (0, 0), start_hosting),
                   Button("Rules", font, (0, 0), edit_host_rules),
                   Button("Back", font, (0, 0), go_back)], spacing=60))

lan_list = ListBox(font, small_font, 760, rows=3, on_select=pick_lan_server,
                   empty_text="Looking for games...")
join_address_field = TextField(font, 560, 120, placeholder="192.168.1.20:7777 or K7Q-2MX",
                               on_enter=join_typed_address)
join_status = TextBlock(small_font, 760, lines=2, align="center")
join_menu.add(Label("Join a game", font))
join_menu.add(Label(SECURITY_NOTE, small_font, color=GREY))
join_menu.add(lan_list, space_before=4)
join_menu.add(join_address_field)
join_menu.add(join_status)
join_menu.add(Row([Button("Join", font, (0, 0), join_typed_address),
                   Button("Back", font, (0, 0), go_back)], spacing=60))

# Settings menu
def keep_master_setting():
    """Save the Master server field (on Enter and when leaving Settings)."""
    text = master_field.text.strip()
    if text == settings["master_server"]:
        return True
    try:
        master_address(text)
    except ValueError as err:
        toast.show(f"Master server: {err}", ERROR_COLOR)
        master_field.set_text(settings["master_server"])
        return False
    set_setting(settings, "master_server", text)
    toast.show(f"Master server set to {text}." if text else "No master server: join codes are off.")
    return True


fullscreen_toggle = Toggle("Fullscreen", font, settings["fullscreen"], on_fullscreen_toggled)
master_field = TextField(font, 440, 120, placeholder="none (e.g. master.example.com)",
                         on_enter=keep_master_setting)
master_field.set_text(settings["master_server"])
settings_menu.add(Label("Settings", font))
settings_menu.add(volume_slider("Master", "master", release_sound="click"), space_before=8)
settings_menu.add(volume_slider("Music", "music"))
settings_menu.add(volume_slider("Sound FX", "sfx", release_sound="click"))
settings_menu.add(Row([Toggle("Mute", font, settings["muted"], on_mute_toggled), fullscreen_toggle],
                      spacing=40), space_before=8)
settings_menu.add(Row([Button("Chat", font, (0, 0), lambda: open_menu(chat_settings_menu)),
                       Button("Copy my player ID", font, (0, 0), copy_player_id)], spacing=40))
settings_menu.add(Label("Master server (join codes, online games)", small_font, color=GREY))
settings_menu.add(master_field)
settings_menu.add(Button("Back", font, center=(0, 0), callback=go_back), space_before=8)

# Settings > Chat
chat_settings_menu.add(Label("Chat", font))
chat_settings_menu.add(Toggle("IC as boxes", font, settings["chat_boxes"],
                              lambda on: set_setting(settings, "chat_boxes", on)), space_before=8)
chat_settings_menu.add(Label("Show every IC line as a Deltarune box, not a bubble", small_font, color=GREY))
chat_settings_menu.add(Toggle("Save chat logs", font, settings["chat_logs"], on_chat_logs_toggled))
chat_settings_menu.add(Label("A copy of chat in UserData/chatlogs", small_font, color=GREY))
chat_settings_menu.add(Row([Toggle("Word filter", font, settings["word_filter"], on_word_filter_toggled),
                            Button("Edit list", font, (0, 0), edit_word_list)], spacing=40))
chat_settings_menu.add(Label("Words on your list show as **** (only for you)", small_font, color=GREY))
chat_settings_menu.add(Button("Back", font, (0, 0), go_back), space_before=8)

# Pause menu (Escape while in a world)
pause_menu.add(Label("Paused", font))
pause_menu.add(Button("Resume", font, center=(0, 0), callback=close_menu), space_before=8)
pause_menu.add(Button("Character", font, center=(0, 0),
                      callback=lambda: open_character_menu(True)))
pause_menu.add(Button("Settings", font, center=(0, 0), callback=lambda: open_settings(False)))
pause_rules_button = Button("Rules", font, center=(0, 0), callback=show_session_rules)
pause_menu.add(pause_rules_button)
pause_players_button = Button("Players", font, center=(0, 0), callback=lambda: show_players())
pause_menu.add(pause_players_button)
pause_menu.add(Button("Title Screen", font, center=(0, 0), callback=leave_world_from_pause))


def handle_menu_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
            play_sound("click")  # same as pressing Back
        return

    if evt.type == pygame.DROPFILE and pattern_screen.visible:   # a pattern's .json or .zip
        pattern_screen.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and pick_menu.visible:   # a character's .zip
        import_character_from(evt.file)
        return
    if evt.type == pygame.DROPFILE:  # a folder or .zip dragged onto the window
        if confirm_menu.visible:
            toast.show("Answer the question first, then drop the world again.")
            return
        if not worlds_menu.visible:
            open_worlds_menu()
        import_world_from(evt.file)
        return

    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        if (evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1
                and DEV_TRIGGER.collidepoint(evt.pos)):
            count_dev_click()
            return
        for b in main_buttons:
            b.handle_event(evt)


def send_to_open_menu(evt):
    """Give an event to the menu that's open. Only that one: if it opens another menu,
    the new one mustn't also act on the same click."""
    for m in [m for m in submenus if m.visible]:
        m.handle_event(evt)


# --- Patterns (step 15a): the list (patternmenu.py) and the editor (patterneditor.py) ---

def open_patterns(select=None):
    close_menu()
    pattern_screen.open(select=select)


def open_pattern_editor(place, pattern_id, data, saved=None):
    close_menu()
    game.state = "patterns"
    pattern_editor.open(place, pattern_id, data, ask=pattern_screen.ask, on_exit=leave_pattern_editor, saved=saved)


def leave_pattern_editor(pattern_id):
    game.state = "menu"
    if game.attack_flow:   # (from the character editor's New attack: back there)
        game.attack_flow = False
        note = None
        if pattern_id:
            attack = OWN_ATTACK + pattern_id
            name = next((e.name for e in list_patterns(yours()) if e.id == pattern_id), pattern_id)
            if attack in game.edit_attacks:
                note = f"{name} is one of this character's attacks."
            elif len(game.edit_attacks) >= 4:
                note = f"{name} is saved, but there are 4 attacks already: remove one, then pick it."
            else:
                game.edit_attacks.append(attack)
                note = f"Added {name} ({len(game.edit_attacks)} of 4)."
        return_to_editor()
        open_attacks(note)
        return
    pattern_screen.open(select=pattern_id)


def handle_patterns_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()   # (a question over the editor: Escape picks its last answer)
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        toast.show("Go back to the pattern list to import patterns.")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        pattern_editor.handle_event(evt)


# --- Players screen (Pause > Players) and poses (E) ---

def show_players():
    close_menu()
    players_screen.open(game.session, on_back=lambda: open_menu(pause_menu), on_message=message_player,
                        on_challenge=lambda target: offer_to_challenge(target["id"], target["name"]))


def message_player(name):
    """Players > Message: back to the world, with /msg Name typed in the chat box."""
    close_menu()
    chat.open_input(f"/msg {name} ")


def open_poses():
    names = pose_names(game.overworld.player.sprite)
    if not names:
        toast.show("This look has no poses to play (looks can have ones like sit or wave).")
        return
    emote_menu.open(names)


def play_pose(name):
    """Play a pose of your look (the E menu, or /sit in chat). False if it hasn't got it."""
    overworld = game.overworld
    if overworld is None or name not in pose_names(overworld.player.sprite):
        return False
    close_menu()
    if overworld.busy:
        toast.show("Not now: something is happening.")
        return True
    overworld.animate(None, name)
    return True


# --- Character menu (C in a world, or Pause > Character) ---

def open_character_menu(from_pause, tab="self"):
    game.menu_from_pause = from_pause
    close_menu()
    char_menu.overworld = game.overworld
    char_menu.open(tab)


def leave_character_menu():
    if game.menu_from_pause:
        open_menu(pause_menu)
    else:
        close_menu()


def open_settings(from_character_menu):
    game.settings_from_menu = from_character_menu
    open_menu(settings_menu)


char_menu.on_exit = leave_character_menu
char_menu.on_close = close_menu
char_menu.on_settings = lambda: open_settings(True)


class NoKeys:
    """pygame.key.get_pressed() with nothing held: what walking sees while you type in chat."""
    def __getitem__(self, key):
        return False


def handle_overworld_event(evt):
    # Chat first: while you type, every key is for it (T opens it, L the log; see chatui.py)
    if chat.handle_event(evt, can_open=TextField.focused is None and not rules_screen.visible):
        return

    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        else:
            open_menu(pause_menu)
        play_sound("click")
        return

    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_c
            and not any_submenu_open() and not game.overworld.busy):
        open_character_menu(False)
        play_sound("click")
        return

    if evt.type == pygame.KEYDOWN and emote_menu.visible and emote_menu.handle_key(evt.key):
        return
    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_e
            and not any_submenu_open() and not game.overworld.busy):
        open_poses()
        play_sound("click")
        return

    if evt.type == pygame.DROPFILE:
        toast.show("Go back to the title screen to import worlds.")
        return

    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        game.overworld.handle_event(evt)  # talking, and the text box's keys


# A port a crashed game left open on the router is closed again
if upnp.record_file().exists():
    threading.Thread(target=upnp.cleanup_leftovers, name="upnp", daemon=True).start()

# --- Main loop ---
while running:
    mouse_pos = pygame.mouse.get_pos()
    game.time += dt
    audio.update(dt)

    if game.sample:   # a voice sample: a few blips in a row
        path, left, wait = game.sample
        wait -= dt
        if wait <= 0:
            audio.play_sfx(path)
            left, wait = left - 1, 0.07
        game.sample = [path, left, wait] if left > 0 else None

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        if game.state == "menu":
            handle_menu_event(event)
        elif game.state == "overworld":
            handle_overworld_event(event)
        elif game.state == "battle":
            handle_battle_event(event)
        elif game.state == "patterns":
            handle_patterns_event(event)

    screen.fill("black")

    rules_screen.tick(dt)
    pause_rules_button.enabled = pause_players_button.enabled = game.session is not None
    players_screen.tick()
    if game.state in ("overworld", "battle") and game.session is not None:
        game.session.update(dt)   # online: the server doesn't pause
        for message in game.session.take_chat():
            chat.receive(message)
        for message in game.session.take_coop():
            handle_coop(message)
        offer_invite()
        offer_challenge()
        if game.session.lost:
            reason = game.session.lost
            return_to_title(save=False)
            toast.show(f"Disconnected: {reason}", ERROR_COLOR)
        elif (game.session.needs_agree and not rules_screen.visible and not confirm_menu.visible
              and not game.overworld.busy and game.state == "overworld"):   # new rules: once you're free
            show_changed_rules()
    elif game.state == "menu":
        if game.asking is not None:
            if join_menu.visible:
                update_asking()
            else:   # backed out while waiting
                game.asking.close()
                game.asking = None
        if game.finding is not None:
            if join_menu.visible:
                update_finding()
            else:
                game.finding = None
        if game.joining is not None:
            update_joining()
        if game.rules_query is not None:
            update_rules_query()
        if game.pending_join is not None:
            update_pending_join()
        if join_menu.visible and game.time - game.lan_polled >= 0.5:
            game.lan_polled = game.time
            update_lan_list()
        elif game.finder is not None and not join_menu.visible:
            game.finder.close()
            game.finder = None

    if chat.typing and (rules_screen.visible or TextField.focused is not None):
        chat.input.close()   # no chat on the rules screen; a text field was clicked
    chat.update(dt)
    if game.state == "overworld":
        paused = any_submenu_open()
        game.play_time += dt
        if not paused:
            game.overworld.update(dt, NoKeys() if chat.typing else pygame.key.get_pressed())
            if game.overworld.save_wanted and not game.overworld.busy:
                save_progress()  # a new room, or a script's {"do": "save"}
        elif game.session is not None:
            game.overworld.animate_others(dt)   # other players keep walking
        game.overworld.draw(screen)
        chat.draw_world(screen, game.overworld)   # speech bubbles and "*" boxes
        if paused:
            screen.blit(dim, (0, 0))
            for submenu in submenus:
                submenu.update(mouse_pos)
            for submenu in submenus:
                submenu.draw(screen)
        chat.draw_ui(screen)   # the chat log and the box you type in, over everything

    elif game.state == "battle":
        paused = any_submenu_open()
        game.play_time += dt
        if not paused:
            game.view.update(dt, NoKeys() if chat.typing else pygame.key.get_pressed())
        elif game.view.shared:
            game.view.update(dt, NoKeys())   # co-op: the others don't wait for your menu
        elif game.session is not None:
            game.overworld.animate_others(dt)
        game.view.draw(screen)
        chat.draw_battle(screen)   # bubbles, and chat boxes in place of the flavor line
        if paused:
            screen.blit(dim, (0, 0))
            for submenu in submenus:
                submenu.update(mouse_pos)
            for submenu in submenus:
                submenu.draw(screen)
        chat.draw_ui(screen)

    elif game.state == "patterns":
        asking = any_submenu_open()
        if not asking:
            pattern_editor.update(dt, pygame.key.get_pressed())
        pattern_editor.draw(screen)
        if asking:
            screen.blit(dim, (0, 0))
            for submenu in submenus:
                submenu.update(mouse_pos)
            for submenu in submenus:
                submenu.draw(screen)

    elif game.state == "menu":
        if any_submenu_open():
            for submenu in submenus:
                submenu.update(mouse_pos)
        else:  # main buttons are hidden behind a submenu, so they can't be hovered
            for button in main_buttons:
                button.update(mouse_pos)

        screen.blit(main_menu_surface, (0, 0))

        if not any_submenu_open():
            for button in main_buttons:
                button.draw(screen)

        for submenu in submenus:
            submenu.draw(screen)

    toast.update(dt)
    toast.lift = chat.bottom_space()
    toast.draw(screen)
    pygame.display.flip()
    # Capped so a long pause (a file dialog, dragging the window) isn't one giant frame
    dt = min(clock.tick(60) / 1000, 0.1)

if game.state in ("overworld", "battle"):
    save_progress()  # closing the window mid-game keeps your progress
if game.state == "patterns":
    pattern_editor.keep_draft()   # closing the window in the editor keeps unsaved work as a draft
leave_online()
pygame.quit()
