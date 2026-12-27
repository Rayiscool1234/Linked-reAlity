import json
import shutil
import sys
import threading
import zipfile
from types import SimpleNamespace
import copy
import time
from pathlib import Path
from typing import Any

import crashlog   # (first: an error that ends the game is also written to UserData/crash.log)
crashlog.install()

import pygame

import desktop
import paths   # (18a fix 1: where your data is)
from audio import AudioManager
from abilities import (ABILITIES, DEFAULT_ELEMENTS, ELEMENT_NAMES, ELEMENTS, KINDS, MONSTER_SOUL, abilities_of,   # (19f.1)
                       clean_elements, clean_kind, words_for)
from assets import (LOOK, PORTRAITS, SOURCE_NAMES, VOICE, Checker, character_look,
                    character_portraits, character_voice, find, list_looks, list_voices,
                    look_asset, look_fingerprint, voice_asset)
import maplib   # (18a)
import placelib
import stamplib   # (18a)
import userdata   # (18a fix 1: your data in one place for every version)
from characters import (MAX_BIO, MAX_CHARACTERS, MAX_NAME, OWN, CharacterImportError, copy_own_look,
                        check_name, clean_text, export_character, prepare_character_import,
                        delete_character, list_characters, mark_played, new_character,
                        save_character, DEFAULT_SPRITE, DEFAULT_VOICE)
from battle import SPELLS, BattleDef, BattleError, EnemyAttack, EnemyDef, Fight, Member
import battlescreen   # (19d: COLOUR_NUMBERS, a Settings switch)
from coop import (ASK_TIME as JOIN_ASK_TIME, MAX_PLAYERS, Coop, CoopBattleScreen, companion_member, companion_stats,
                  companions_from, joiner, joiner_stats)
from duel import DuelScreen
from duelrules import Duel, side_from
from patterns import PatternBook
from ownattacks import OWN as OWN_ATTACK, Limits, pack as pack_own, unpack as unpack_own, fitted_already
from patternlib import USER_PATTERNS_DIR, list_patterns, yours
from patterneditor import PatternEditor
from patternmenu import PatternScreen
import enemylib
from enemyeditor import EnemyEditor
from enemymenu import BattleList, CreateHub, EnemyScreen, ItemList, MapList, RoomList, ShopList
import battlelib
from battleeditor import BattleEditor
from roomeditor import RoomEditor
import shoplib   # (16d: shops; itemeditor.py, shopeditor.py, shopscreen.py)
from itemeditor import ItemEditor
from shopeditor import ShopEditor
from shopscreen import ShopScreen, WorldShopView
from playershop import Keeping, PlayerShopView, ShopSetup, keep_setup, load_setup
from tradescreen import TradeScreen
from stakesscreen import StakesScreen   # (20.5a: serious fights)
from seriousscreen import SeriousScreen
from partyfightscreen import PartyFightScreen   # (20.5b)
from seriousplay import SeriousPlay
from charmenu import CharacterMenu
from chatui import Chat
from emotemenu import EmoteMenu, pose_names
from travelmenu import TravelMenu
from gamesplay import GamesPlay   # (19f.3)
from events import ScriptReader
from gamestate import ConditionError, GameState, compile_condition
import areas   # (19f.3) areas and travel doors
from overworld import ZOOM as ROOM_ZOOM, Overworld
from pad import Pad, pressed   # (19.5)
from transitions import Run, make_stage   # (19b)
import transitionlib   # (19c) Create > Transitions: the list, the maker and its preview
from transitionmenu import TransitionList
from transitioneditor import TransitionEditor
from transitionpreview import Previewer
from gallery import FacePreview, LookGrid, PortraitStrip
from identity import load_identity
from netclient import LanFinder, NetClient
from netproto import PROTOCOL, lan_address, normalize_code, parse_address
from online import OnlineSession
from masterfind import MasterFinder   # (19e fix 2)
from updatenotice import UpdateNotice   # (19f.3)
from rendezvous import InternetDialer, MasterQuery, master_address
from rulesmenu import RulesScreen
from paths import ASSETS_DIR, BUILTIN_WORLDS_DIR, FONTS_DIR, USER_DIR, USER_SPRITES_DIR, USER_VOICES_DIR, WORLDS_DIR
from playersmenu import PlayersScreen
from portraits import MAX_FACES, load_portraits
from sharing import LIMITS as SHARE_LIMITS, ContentStore, Exchange, look_size
from saves import (Progress, SaveError, load_progress, play_time_text, progress_from_dict, read_json, time_ago,
                   write_progress)
from server import Server
from serverrules import load_rules, parse_rules, save_rules
from serious import shown_record   # (20.5a)
from settings import load_settings, save_settings, set_setting
from versions import MASTER_SERVER   # (19e fix 2)
from sprites import SpriteError, SpritePreview, load_look, load_look_file
import upnp
from textbox import TextBox
from titlerooms import TitleRooms, shadowed   # (20.5a fix 1)
import ui   # (19d fix 1: ui.ANIMATIONS)
from ui import (GREY, WHITE, YELLOW, Button, Column, Cycle, KeyCursor, KeyRepeat, Label, Lines, ListBox, Menu, Panel, Row, Slider, Tabs,
                TextBlock, TextField, Toast, Toggle, list_tabs, play_sound, set_sound_player, start_tab, with_paste, wrap_text)
from world_library import (WorldImportError, cleanup_leftovers, content_hash, delete_world,
                           list_worlds, prepare_import)
from world_library import MAX_WORLD_NAME, check_world_name, duplicate_world, export_world   # (17b)
from importer import ImportKindError, recognise   # (17b: one Import for everything)
from lookimport import LookImporter, LookImportError, compose, preset_from_names, read_pictures   # (17b fix 1)
from lookimport import drop_look_draft, find_look_draft   # (18b)
from lookimport import form_faces, take_faces   # (19f.1.5)
import pixeleditor   # (18b) the sprite maker
import library as shared_library   # (18c) the library on the master server
import libitems
import portraitsets
from lookfaces import LookFaces, by_form, count_in, faces_of, write_faces
from worldlooks import list_world_looks
from libraryscreen import LibraryScreen
import soulstates   # (19a)
from soulpicker import SoulPicker
from pixeleditor import PixelEditor
from lookshare import LookShareError, export_look, install as install_look, prepare_look_import   # (17c)
from importmenu import ImportWhere
import builtabilities   # (19f.2) abilities for a SOUL of your own colour
import soullib
from soulsmenu import SoulsScreen
from souleditor import SoulEditor
import vesselpacks   # (19g.2)
import vessels
from partseditor import PartsEditor
from parties import MAX_PARTY   # (20a)
from partsmenu import PartsScreen, sheet_kind
from partyplay import PartyPlay   # (20a)
from companionplay import PLACES as CREW_PLACES, CompanionPlay   # (20b)
import companionlib   # (20c)
from companioneditor import CompanionEditor
from companionmenu import BringList, CompanionList
from vesselmaker import VesselMaker
from vesselset import SetError
from vesselsteps import VesselSteps
import patternlib
from versions import (VERSION as GAME_VERSION, differs as version_differs,   # (16b.5)
                      mismatch as version_mismatch, shown as shown_version, FEATURES, has as versions_has)
from wordfilter import WordFilter
from worlds import World, WorldError, discover_worlds, open_world, pin_world, read_manifest, unpin_worlds
from downloads import (DownloadEntry, WorldDownload, about as download_about, delete_copy, find_copy,
                       list_downloads, size_text, touch as touch_download)

WINDOW_SIZE = (1280, 720)
BUSY_EVENTS = (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.TEXTINPUT, pygame.MOUSEWHEEL)   # (19b: not during a transition)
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
PANEL_SLICE: int = 20
PANEL_SCALE = 1
PANEL_CUT = (3, 2, 548, 390)   # (20.5a fix 1) the frame itself in the picture: around it is an uneven black edge, and
#                                a stray grey line at the very bottom, which showed under every menu

# --- Setup ---
settings = load_settings()  # creates UserData/ and settings.json on first launch

pygame.init()
# The window's title and icon (set before the window opens: some systems can't change the icon after)
pygame.display.set_caption("Linked Reality")
try:
    pygame.display.set_icon(pygame.image.load(str(ASSETS_DIR / "icon.png")))
except (pygame.error, OSError):
    pass   # (no icon file: pygame's own)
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

main_menu_surface = pygame.image.load(str(ASSETS_DIR / "Menus" / "Main_Menu.png")).convert()
# Load Undertale Font from Fonts folder
font = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), size=32)
small_font = pygame.font.Font(str(FONTS_DIR / "8bitoperator_jve.ttf"), size=24)
cleanup_leftovers()  # finish tidying any import that was interrupted last time

if PANEL_SLICE:
    panel_art = pygame.image.load(str(ASSETS_DIR / "Menus" / "Default Menu.png"))
    if panel_art.get_size() == (560, 400):   # (another picture is used whole)
        panel_art = panel_art.subsurface(PANEL_CUT)
    panel = Panel.from_image(
        panel_art,
        PANEL_SLICE, PANEL_SCALE)
else:
    panel = Panel.procedural()

toast = Toast(font)
textbox = TextBox(font, panel, WINDOW_SIZE)  # dialogue; uses the same border as the menus
word_filter = WordFilter()   # Settings > Chat > Word filter (wordfilter.py)
chat = Chat(font, small_font, panel, audio, settings, report=toast.show, textbox=textbox,
            words=word_filter, on_pose=lambda name: play_pose(name),
            on_form=lambda name: form_command(name))  # chatui.py
battle_screen = CoopBattleScreen(font, small_font, panel, audio, WINDOW_SIZE)   # battlescreen.py, coop.py
duel_screen = DuelScreen(font, small_font, panel, audio, WINDOW_SIZE)   # battles between players: duel.py
serious_screen = SeriousScreen(font, small_font, panel, audio, WINDOW_SIZE)   # (20.5a) with something at stake: seriousscreen.py
party_fight_screen = PartyFightScreen(font, small_font, panel, audio, WINDOW_SIZE)   # (20.5b) between two sides: partyfightscreen.py
version_label = small_font.render(f"Version {shown_version(GAME_VERSION)}", True, GREY)   # (16b.5)
version_over_rooms = shadowed(small_font, f"Version {shown_version(GAME_VERSION)}")
title_rooms = TitleRooms(main_menu_surface)   # (20.5a fix 1) the title screen's right side
dim = pygame.Surface(WINDOW_SIZE)  # darkens the world behind the pause menu
dim.set_alpha(140)   # (19d fix 1: DIM_ALPHA; draw_menus fades it with the menus)


class Game:
    """What the game is doing right now. Callbacks change it without needing `global`."""
    state: Any = "menu"      # "menu" (title screen) or "overworld"; later "lobby", "battle"...
    overworld: Any = None    # the Overworld while in a world
    time = 0.0          # seconds since launch
    dev_clicks = 0
    last_dev_click = -99.0
    world_entries = []  # what the Worlds menu lists, in order
    problem_cache = {}  # (folder, content hash) -> World.check() result
    confirm_yes: Any = None  # what the confirm dialog's Yes / No buttons do
    confirm_no: Any = None
    confirm_third: Any = None  # ...and its third button, when it has one (16b.5: Refuse)
    confirm_back: Any = None  # the menu the question returns to
    menu_from_pause = False     # the character menu was opened from the pause menu
    settings_from_menu = False  # Settings was opened from the character menu's CONFIG
    pending_world: Any = None   # the world waiting for a character to be picked
    picker_from_worlds = False  # the picker was opened from the Worlds menu (Back returns)
    characters = []             # what the character picker lists, in order
    editing: Any = None              # the character being edited (None = making a new one)
    character: Any = None       # who's playing right now
    soul_here: Any = None       # (19a) the SOUL colour a server keeps for you (its rules lock it), or None
    built_here: Any = None      # (19f.2) ...and the ability built for it
    kind_here: Any = None            # (19f.1) (kind, elements) a server keeps for you (likewise), or None
    edit_soul = "red"           # (19a) the SOUL colour, while editing a character
    edit_built: Any = None      # (19f.2) the ability built for it, likewise (None: the starter)
    page_built: Any = None      # ...and while its SOUL page is open
    play_time = 0.0             # seconds this character has spent in this world
    look_problems = set()       # look and voice problems already printed to the console
    pick_checker: Any = None    # the rules of the world the picker is for (assets.Checker)
    pending_world_name = ""
    edit_look = "player"        # the look and voice chosen in the editor
    edit_voice = "default"
    voices = []                 # what the voice list shows, in order
    sample: Any = None               # a voice sample playing: [path, blips left, seconds to next]
    identity: Any = None        # who you are online (identity.py), loaded when first needed
    server: Any = None          # the server.Server you're hosting, if any
    online: Any = None               # the picker is for a server: {host, port, info, hosting}
    asking: Any = None               # a NetClient asking a server about itself (Join screen)
    asking_address: Any = None
    joining: Any = None              # a NetClient joining a server (from the picker)
    download: Any = None             # 17a: a downloads.WorldDownload of a server's world
    download_then: Any = None   # 17a: what to do once it's done (go on joining)
    joining_character: Any = None
    session: Any = None              # online.OnlineSession while in a world on a server
    finder: Any = None               # netclient.LanFinder while the Join screen is open
    lan_servers = []            # what the Join screen lists
    lan_shown: Any = None
    lan_polled = 0.0
    master_list: Any = None          # a MasterQuery for the public list (Join screen)
    online_games = []           # what it last returned
    master_problem: Any = None
    master_then: Any = None          # (19e fix 2) (what, still wanted) waiting until the master server's address is found
    code_master: Any = None     # (19e fix 2) (host, port) of the master server the join code was found on
    shown_code: Any = None      # (19e fix 2) the join code on the pause menu's button
    listed_at = -100.0
    finding: Any = None              # a MasterQuery looking up a join code
    finding_code: Any = None
    joining_stage: Any = None
    pick_rules: Any = None      # the picked server's rules (serverrules.ServerRules), once known
    rules_query: Any = None          # a NetClient asking a server for its rules (Join by address)
    pending_join: Any = None         # joined, waiting for "I agree"
    pick_note: Any = None
    edit_portrait = ""          # the usual expression, while editing
    edit_own_from: Any = None   # (19f.1.5) a world's look picked as their own: its .json, copied on Save
    edit_own_name: Any = None   # (19f.1.5) ...and its name in the gallery
    joining_faces: Any = None   # (19f.1.5) the portraits you're joining a server with
    music_before: Any = None         # (19f.1.5) what played before a battle: (track or None,)
    manage: Any = None          # (18c) "looks" or "voices": the gallery or voice list opened from Create
    library_from: Any = None         # (18c) (state, back, world place) to go back to from the library
    renaming: Any = None             # (18c) what the rename box is renaming: (kind, thing)
    face_job: Any = None        # (18c) while a face is being drawn: (its portrait set, its name)
    exchange: Any = None        # sharing.Exchange for the server being joined
    importing: Any = None       # a characters.PendingCharacter waiting for Replace / Keep both
    store: Any = None           # what other players shared with us (sharing.ContentStore)
    look_cache = {}             # other players' looks, by fingerprint
    battle_done: Any = None          # a battle's script waits for this: done(outcome)
    transition: Any = None           # (19b) a transitions.Run over the whole screen: a battle starting or ending
    battle_starting = False     # (19b) a battle's intro is playing: it's on screen at its swap
    last_saved: Any = None      # the last save (saves.Progress), for Respawn after a Game Over
    edit_spells = []            # the spells chosen in the editor
    edit_kind = "human"         # (19f.1) human or monster, and a monster's elements
    edit_elements = DEFAULT_ELEMENTS
    invite: Any = None               # co-op: {"battle", "from"} someone near asked you to join
    vessel_made: Any = None     # (19g.1) (vessel, name) for a new character, on its way out of the maker
    sign_music: Any = None      # (19f.3) what was playing before a game at a sign: a track or None
    challenge: Any = None       # 14c: {"id", "from", "name", "at"} someone challenged you
    challenge_shown = False
    duel_with: Any = None       # the player whose challenge you're in (their id)
    view: Any = battle_screen   # the battle on screen: battle_screen, or duel_screen
    edit_attacks = []           # the attacks chosen in the editor (battles between players)
    duel_me: Any = None         # 15b: your character as last sent for a battle between players
    duel_blocked = []           # ...your own attacks that couldn't go (greyed out in FIGHT)
    duel_you: Any = None        # ...yours as the server passed it on (fitted to its limits)
    duel_own = {}               # ...both players' own attacks once it starts: {pid: {"@id": Pattern}}
    attack_flow = False         # the pattern editor was opened by the character editor's New attack
    enemy_flow: Any = None      # 16a: ...or by the enemy editor: "edit" or "new"
    test_back: Any = None            # 16a/16b: a test battle ("testfight"): back to the editor it came from
    walk_test = False           # 16c: the room editor's Walk around (nothing is saved; Escape goes back)
    walk_back: Any = None            # 16c.5: (overworld, character) to go back to after a Walk around online
    shop_done: Any = None       # 16d: a shop's script waits for this: (done(), whether its music changed)
    keeping = Keeping()         # 16d: your player shop, and what you hold for sales in progress
    shop_view: Any = None       # 16d: the player's shop you're in (a PlayerShopView)
    trade_ask: Any = None            # 16e: {"request", "name", "from", "at"} someone asked you to trade
    trade_ask_shown = False
    party_ask: Any = None            # 20a: {"invite", "name", "from", "at", "party"} someone invited you
    party_ask_shown: Any = False
    trade: Any = None           # 16e: the trade you're in (its id), shown by trade_screen
    import_back: Any = None          # 17b: a character import from the one Import: where to go afterwards
    duplicating: Any = None     # 17b: the world Worlds > Duplicate is copying (its entry)
    flip_warned: Any = None     # 20.5a fix 3: the same for mirrored poses
    form_warned: Any = None     # 17c: the session already told that its server doesn't pass forms on
    look_from_gallery = False   # 17b fix 1: the look importer came from the gallery or the editor
    look_back: Any = None       # ...or where it goes back to otherwise
    edit_select: Any = None     # 16c.5: a world thing to pick when Edit this room opens (F on it)
    carrying: Any = None        # 16c.5: F > Move: (room id, thing id) being carried
    test_ask: Any = None        # ...and how that editor asks questions
    invite_shown = False        # ...and the question is on screen
    kind_before: Any
    attack_ids: Any
    soul_tester: Any
    download_asked: Any
    face_pick: Any
    portrait_sets: Any


game = Game()
running = True
dt = 0

# Main-screen button positions (adjust to match your Main_Menu.png artwork)
join_menu_pos = (220, 300)
host_menu_pos = (220, 365)
worlds_menu_pos = (220, 430)
create_menu_pos = (220, 495)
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
create_main_button = Button("* Create", font, center=create_menu_pos,
                            callback=lambda: open_create())
settings_main_button = Button("* Settings", font, center=settings_menu_pos,
                              callback=lambda: open_settings(False))
quit_main_button = Button("* Quit", font, center=quit_menu_pos,
                          callback=quit_game)
main_buttons = [join_main_button, host_main_button, worlds_main_button, create_main_button,
                settings_main_button, quit_main_button]
title_cursor = KeyCursor(lambda: main_buttons)   # (19.5: arrow keys, or a controller)

# --- Submenus (each one sizes itself to fit what's in it) ---
join_menu = Menu(panel, screen_center, size=(880, None), spacing=8)
download_menu = Menu(panel, screen_center, size=(820, None), spacing=8)   # (17a) a world downloading
host_menu = Menu(panel, screen_center, size=(880, None), spacing=10)
settings_menu = Menu(panel, screen_center, size=(1000, None), padding=(40, 24), spacing=8)
pause_menu = Menu(panel, screen_center, min_size=(420, 0))
worlds_menu = Menu(panel, screen_center, size=(900, None), padding=(40, 24), spacing=8)
confirm_menu = Menu(panel, screen_center, min_size=(640, 0))
pick_menu = Menu(panel, screen_center, size=(900, None), padding=(40, 20), spacing=8)  # who plays
edit_menu = Menu(panel, screen_center, size=(920, None), spacing=8)  # new / edit character
gallery_menu = Menu(panel, screen_center, size=(1200, None), padding=(40, 20), spacing=4)  # pick a look (18c: wider, for its buttons)
voice_menu = Menu(panel, screen_center, size=(1120, None), padding=(40, 24), spacing=8)  # pick a voice (18c: wider, for its buttons)
portrait_menu = Menu(panel, screen_center, size=(1200, None), padding=(40, 20), spacing=6)  # a character's faces (18c: wider)
clash_menu = Menu(panel, screen_center, size=(860, None), spacing=12)  # importing one you have
char_menu = CharacterMenu(font, small_font, panel)  # C in a world; see charmenu.py
rules_screen = RulesScreen(panel, screen_center, font, small_font)   # a server's rules; rulesmenu.py
players_screen = PlayersScreen(panel, screen_center, font, small_font)   # Pause > Players; playersmenu.py
emote_menu = EmoteMenu(panel, screen_center, font, small_font, on_pick=lambda name: play_pose(name),
                       on_form=lambda form: pick_form(form), on_flip=lambda flip: flip_poses(flip))  # E (17c: and forms)
party_play = PartyPlay(toast, small_font, lambda: free_for_party())   # (20a) your side of a party
companion_play = CompanionPlay(toast, small_font, lambda: free_to_comment())   # (20b) companions in rooms
games_play = GamesPlay(panel, screen_center, font, small_font, WINDOW_SIZE, audio, SimpleNamespace(   # (19f.3)
    session=lambda: game.session if not game.walk_test else None, overworld=lambda: game.overworld,
    soul=lambda: soul_now(), flip=lambda: kind_now()[0] == "monster", won=lambda flag: won_game(flag),
    close_menu=lambda: close_menu(), toast=lambda text: toast.show(text, NOTE_COLOR),
    rejoin_music=lambda always=False: games_music(always)))   # games at signs; gamesplay.py
travel_menu = TravelMenu(panel, screen_center, font, small_font)   # (19f.3) a travel door's list; travelmenu.py
soul_menu = Menu(panel, screen_center, size=(900, None), spacing=10)   # (19a) the character's SOUL
rename_menu = Menu(panel, screen_center, min_size=(760, 0), spacing=12)   # (18c) renaming a look, voice, set or face
portrait_sets_menu = Menu(panel, screen_center, size=(1120, None), padding=(40, 20), spacing=8)   # (18c) Create > Portraits
set_pick_menu = Menu(panel, screen_center, size=(900, None), spacing=10)   # (18c) a character picks a set
spell_menu = Menu(panel, screen_center, size=(900, None), spacing=10)   # the editor's Spells
kind_menu = Menu(panel, screen_center, size=(900, None), spacing=10)   # (19f.1) the editor's Human or Monster
attack_menu = Menu(panel, screen_center, size=(900, None), spacing=10)  # the editor's Attacks
create_hub = CreateHub(panel, screen_center, font, small_font,   # * Create (16a); enemymenu.py
                       on_patterns=lambda: open_patterns(), on_enemies=lambda: open_enemies(),
                       on_battles=lambda: open_battles(), on_close=lambda: close_menu(),
                       on_rooms=lambda: open_maps(), on_items=lambda: open_items(), on_shops=lambda: open_shops(),
                       on_import=lambda: import_with_picker(), on_looks=lambda: open_create_looks(),   # (18c)
                       on_voices=lambda: open_create_voices(), on_portraits=lambda: open_portrait_sets(),
                       on_library=lambda: open_library("look", back=open_create),
                       on_transitions=lambda: open_transitions(),   # (19c)
                       on_souls=lambda: open_souls(), on_parts=lambda: open_parts(),   # (19f.2, 19g.2)
                       on_companions=lambda: open_companions())   # (20c)
pattern_screen = PatternScreen(panel, screen_center, font, small_font,   # Create > Patterns; patternmenu.py
                               on_edit=lambda *args: open_pattern_editor(*args), on_close=lambda: open_create())
pattern_screen.on_library = lambda: open_library("pattern", back=lambda: pattern_screen.open())   # (19a)
pattern_editor = PatternEditor(font, small_font)   # the pattern editor; patterneditor.py
enemy_screen = EnemyScreen(panel, screen_center, font, small_font,   # Create > Enemies; enemymenu.py
                           on_edit=lambda *args: open_enemy_editor(*args), on_close=lambda: open_create())
enemy_editor = EnemyEditor(font, small_font)   # the enemy editor; enemyeditor.py
look_importer = LookImporter(font, small_font)   # (17b fix 1) a character's look from pictures; lookimport.py
pixeleditor.pens_store = (lambda: settings["pens"], lambda pens: set_setting(settings, "pens", pens))   # (18b)
battle_list = BattleList(panel, screen_center, font, small_font,   # Create > Battles (16b); enemymenu.py
                         on_edit=lambda *args: open_battle_editor(*args), on_close=lambda: open_create())
battle_editor = BattleEditor(font, small_font)   # the battle editor; battleeditor.py
transition_list = TransitionList(panel, screen_center, font, small_font,   # (19c) Create > Transitions; transitionmenu.py
                                 on_edit=lambda *args: open_transition_editor(*args), on_close=lambda: open_create())
transition_list.on_library = lambda: open_library("transition", back=lambda: transition_list.open(),
                                                  place=transition_list.place)
transition_previewer = Previewer(font, small_font, panel)   # what the maker's preview plays between
transition_editor = TransitionEditor(font, small_font, transition_previewer, audio)   # the maker; transitioneditor.py
map_list = MapList(panel, screen_center, font, small_font,   # (18a) Create > Maps; enemymenu.py
                   on_open=lambda place: open_rooms(place_key=place.key), on_close=lambda: open_create())
room_list = RoomList(panel, screen_center, font, small_font,   # Create > Maps > a map's rooms (16c); enemymenu.py
                     on_edit=lambda *args: open_room_editor(*args),
                     on_close=lambda: open_maps(select=room_list.place.key if room_list.place else None))
room_list.hosting = lambda: game.server is not None   # (16c.5: "From the server" waits until you stop)
room_editor = RoomEditor(font, small_font)   # the room editor; roomeditor.py
room_editor.on_library = lambda: open_library("tileset", only=("tileset", "stamp"), place=room_editor.place)   # (18c)
library_screen = LibraryScreen(font, small_font)   # (18c) Create > Library; libraryscreen.py
face_editor = PixelEditor(font, small_font)   # (18c) drawing a face for a portrait set
item_list = ItemList(panel, screen_center, font, small_font,   # Create > Items (16d); enemymenu.py
                     on_edit=lambda *args: open_item_editor(*args), on_close=lambda: open_create())
item_editor = ItemEditor(font, small_font)   # the item editor; itemeditor.py
souls_screen = SoulsScreen(panel, screen_center, font, small_font,   # (19f.2) Create > SOULs; soulsmenu.py
                           on_edit=lambda *args: open_soul_editor(*args), on_close=lambda: open_create())
souls_screen.on_library = lambda: open_library("soul", back=lambda: souls_screen.open())
souls_screen.on_copied = lambda old, new: libitems.copy_origin("soul", old.id, new.id)
soul_editor = SoulEditor(font, small_font)   # the SOUL builder; souleditor.py
vessel_maker = VesselMaker(font, small_font)   # (19g.1) a character from parts; vesselmaker.py
vessel_steps = VesselSteps(font, small_font)   # ...and the first time, step by step; vesselsteps.py
parts_screen = PartsScreen(panel, screen_center, font, small_font,   # (19g.2) Create > Vessel parts; partsmenu.py
                           on_edit=lambda *args: open_parts_editor(*args), on_close=lambda: open_create())
parts_screen.on_library = lambda: open_library("parts", back=lambda: parts_screen.open())
parts_screen.on_copied = lambda old, new: libitems.copy_origin("parts", old.folder, new.folder)
parts_screen.author = lambda: settings["library_name"]
parts_editor = PartsEditor(font, small_font)   # ...and making parts; partseditor.py
shop_list = ShopList(panel, screen_center, font, small_font,   # Create > Shops (16d); enemymenu.py
                     on_edit=lambda *args: open_shop_editor(*args), on_close=lambda: open_create())
shop_editor = ShopEditor(font, small_font, panel)   # the shop editor; shopeditor.py
shop_screen = ShopScreen(font, small_font, panel, audio, WINDOW_SIZE)   # a shop, as players see it; shopscreen.py
companion_list = CompanionList(panel, screen_center, font, small_font,   # (20c) Create > Companions; companionmenu.py
                               on_edit=lambda *args: open_companion_editor(*args), on_close=lambda: open_create(),
                               characters=lambda: list_characters()[0])
companion_list.on_library = lambda: open_library("companion", back=lambda: companion_list.open(), place=companion_list.place)
companion_editor = CompanionEditor(font, small_font, panel)   # the companion editor; companioneditor.py
bring_list = BringList(panel, screen_center, font, small_font,   # (20c) C > PARTY > Your companions
                       on_close=lambda: open_character_menu(game.menu_from_pause, "party"))
shop_setup = ShopSetup(font, small_font)   # (16d) /shop: your own shop; playershop.py
trade_screen = TradeScreen(font, small_font, panel)   # (16e) a trade, over the world; tradescreen.py
stakes_screen = StakesScreen(font, small_font, panel)   # (20.5a) what's at stake in a serious fight; stakesscreen.py


def table_open():
    """(20.5a) Whether a trade or the stakes of a serious fight are on the table: they stand still for it. (20.5c) And
    while an attack is about to begin."""
    return trade_screen.visible or stakes_screen.visible or serious_play.table is not None


live_menu = Menu(panel, screen_center, size=(620, None), padding=(40, 20), spacing=8)   # 16c.5: /place and F
import_where = ImportWhere(panel, screen_center, font, small_font)   # (17b) the one Import's "Into which world?"
world_name_menu = Menu(panel, screen_center, size=(860, None), spacing=12)   # (17b) Worlds > Duplicate
submenus = [join_menu, download_menu, host_menu, settings_menu, pause_menu, worlds_menu, confirm_menu,
            pick_menu, edit_menu, gallery_menu, voice_menu, char_menu, rules_screen.menu,
            portrait_menu, clash_menu, players_screen.menu, emote_menu.menu, travel_menu.menu, *games_play.menus,
            spell_menu, attack_menu, rename_menu, portrait_sets_menu, set_pick_menu,
            soul_menu, kind_menu] + pattern_screen.menus + [create_hub.menu] + enemy_screen.menus \
    + battle_list.menus + transition_list.menus + map_list.menus + room_list.menus + [live_menu] \
    + item_list.menus + shop_list.menus + souls_screen.menus + parts_screen.menus + [import_where.menu, world_name_menu] \
    + companion_list.menus + [bring_list.menu]


def any_submenu_open():
    return any(m.visible for m in submenus)


def open_menu(menu_to_open):
    close_menu()
    menu_to_open.open()


DIM_ALPHA = 140
SCREEN_FADE = 0.17            # (19d fix 1) seconds a screen fades into the next
OWN_TRANSITIONS = ("overworld", "battle", "shop")   # these come and go with transitions of their own (19b)
screen_change: dict = {"key": None, "fade": None}   # the screen shown last frame; (when, a picture of it) while fading


def _screen_key() -> Any:
    """Which screen this is: the game's state and, for the editors, whether the editor (or
    the list it's opened from) shows."""
    view = {"enemies": lambda: (enemy_editor.visible, enemy_editor.importer.visible),
            "battles": lambda: battle_editor.visible, "items": lambda: item_editor.visible,
            "souls": lambda: soul_editor.visible,   # (19f.2)
            "vessel": lambda: vessel_maker.visible, "vesselsteps": lambda: vessel_steps.visible,   # (19g.1)
            "parts": lambda: (parts_editor.visible, parts_editor.painter.visible),   # (19g.2)
            "companions": lambda: companion_editor.visible,   # (20c)
            "shops": lambda: shop_editor.visible, "patterns": lambda: pattern_editor.visible,
            "rooms": lambda: room_editor.visible, "transitions": lambda: transition_editor.visible,
            "library": lambda: library_screen.visible, "lookimport": lambda: look_importer.visible}.get(game.state)
    try:
        return game.state, view() if view else None
    except AttributeError:
        return game.state, None


def watch_screen_change():
    """(19d fix 1) Moving to another screen (the title to Create's lists, a list to its editor
    and back): keep a picture of the last frame, which fades out over the new one."""
    key = _screen_key()
    old: Any = screen_change["key"]
    screen_change["key"] = key
    if old is None or old == key or not ui.ANIMATIONS or game.transition is not None:
        return
    if old[0] in OWN_TRANSITIONS or key[0] in OWN_TRANSITIONS:
        return
    screen_change["fade"] = (time.perf_counter(), screen.copy())


def draw_screen_fade():
    fade = screen_change["fade"]
    if fade is None:
        return
    left = 1.0 - (time.perf_counter() - fade[0]) / SCREEN_FADE
    if left <= 0 or not ui.ANIMATIONS:
        screen_change["fade"] = None
        return
    picture = fade[1]
    picture.set_alpha(round(255 * left))
    screen.blit(picture, (0, 0))


def draw_menus(mouse_pos):
    """(19d fix 1) Over a world, battle, shop or editor: the dimming and the menus, including
    one still fading out as it closes (the dimming fades with it)."""
    shown = max((m.opacity() if hasattr(m, "opacity") else float(m.visible) for m in submenus), default=0.0)
    if shown <= 0:
        return
    dim.set_alpha(round(DIM_ALPHA * shown))
    screen.blit(dim, (0, 0))
    for submenu in submenus:
        submenu.update(mouse_pos)
    for submenu in submenus:
        submenu.draw(screen)


def close_menu():
    for m in submenus:
        m.close()


settings_widgets = []   # (18a fix 1) (widget, key): shown again after settings come in from an older version


def watch(widget, key):
    settings_widgets.append((widget, key))
    return widget


def volume_slider(label, key, release_sound=None, width=360):
    # Dragging changes the volume live; settings.json is written once, on release
    return watch(Slider(label, font, settings[key], width=width,
                        on_change=lambda value: set_setting(settings, key, value, save=False),
                        on_release=lambda _value: save_settings(settings),
                        release_sound=release_sound), key)


def go_back():
    """Back buttons and Escape: return to whatever menu this one was opened from."""
    if travel_menu.visible:   # (19f.3)
        travel_menu.cancel()
        return
    if import_where.visible:   # (17b)
        import_where.cancel()
        return
    if world_name_menu.visible:
        cancel_duplicate()
        return
    if pattern_screen.visible:
        pattern_screen.back()
        return
    if enemy_screen.visible:
        enemy_screen.back()
        return
    if battle_list.visible:
        battle_list.back()
        return
    if transition_list.visible:   # (19c)
        transition_list.back()
        return
    if room_list.visible:
        room_list.back()
        return
    if map_list.visible:   # (18a)
        map_list.back()
        return
    if item_list.visible:   # (16d)
        item_list.back()
        return
    if souls_screen.visible:   # (19f.2)
        souls_screen.back()
        return
    if parts_screen.visible:   # (19g.2)
        parts_screen.back()
        return
    if companion_list.visible:   # (20c)
        companion_list.back()
        return
    if bring_list.visible:
        bring_list.back()
        return
    if shop_list.visible:
        shop_list.back()
        return
    if create_hub.visible:
        create_hub.back()
        return
    if rules_screen.visible:
        rules_screen.back()   # (agreeing can't be skipped this way)
        return
    if settings_menu.visible:
        keep_master_setting()
    if confirm_menu.visible:
        cancel = confirm_third_button in confirm_row.widgets and confirm_third_button.text == "Cancel"
        answer("third" if cancel else False)   # (19g.1: Escape is Cancel wherever there's a Cancel)
    elif players_screen.visible:
        players_screen.back()
    elif settings_menu.visible and game.state in ("overworld", "battle"):
        if game.settings_from_menu:
            open_character_menu(game.menu_from_pause, tab="config")
        else:
            open_menu(pause_menu)
    elif char_menu.visible:
        char_menu.back()  # one step back inside it, or out of it
    elif rename_menu.visible:   # (18c)
        leave_rename()
    elif set_pick_menu.visible:
        open_portraits()
    elif portrait_sets_menu.visible:
        open_create()
    elif spell_menu.visible:   # (19f.1: it's in the Human or Monster page)
        show_kind()
        open_menu(kind_menu)
    elif kind_menu.visible:
        cancel_kind()
    elif (gallery_menu.visible or voice_menu.visible or portrait_menu.visible
          or attack_menu.visible or soul_menu.visible):
        return_to_editor()
    elif clash_menu.visible:
        cancel_character_import()
    elif edit_menu.visible:
        open_menu(pick_menu)
    elif pick_menu.visible and game.online is not None:
        leave_online_picker()
    elif pick_menu.visible and game.picker_from_worlds:
        open_worlds_menu()
    elif download_menu.visible:   # (17a)
        leave_download()
    elif host_menu.visible or join_menu.visible:
        close_menu()
    else:
        close_menu()


def ask(question, on_yes, on_no=None, back_to=None, yes="Yes", no="No", third=None):
    """Show a Yes / No question. Either answer goes back to `back_to` (the Worlds menu
    unless told otherwise). yes, no: the buttons' words; third: (words, action) for a
    third button (16b.5: "Refuse")."""
    lines = len(wrap_text(font, question, confirm_text.rect.width))
    confirm_text.max_lines = max(4, min(7, lines))   # (16b.5: room for a long question)
    confirm_text.rect.height = confirm_text.max_lines * font.get_height()
    confirm_text.set_text(question)
    confirm_yes_button.set_text(yes)
    confirm_no_button.set_text(no)
    confirm_third_button.set_text(third[0] if third else "")
    confirm_row.widgets = [confirm_yes_button, confirm_no_button] + ([confirm_third_button] if third else [])
    game.confirm_yes, game.confirm_no = on_yes, on_no
    game.confirm_third = third[1] if third else None
    game.confirm_back = worlds_menu if back_to is None else back_to   # (False: no menu after)
    open_menu(confirm_menu)


def answer(yes):
    """yes: True, False, or "third" (the third button)."""
    action = game.confirm_third if yes == "third" else game.confirm_yes if yes else game.confirm_no
    game.confirm_yes = game.confirm_no = game.confirm_third = None
    if game.confirm_back is not None and not game.confirm_back:   # (False, exactly: None is the Worlds menu)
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
        companion_play.own_into(world, character.name)   # (20c: the player's own companions, before their progress is read)
        if online is None:
            game.soul_here = game.kind_here = None   # (19a) playing alone: your own SOUL colour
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
            kept = online.welcome.get("soul")   # (19a) a server whose rules lock SOUL colours keeps yours
            game.soul_here = soulstates.clean(kept) if isinstance(kept, str) else None
            game.built_here = builtabilities.clean(online.welcome.get("built"))   # (19f.2)
            if game.soul_here and game.soul_here != character.soul:
                toast.show(f"This server keeps your SOUL {soulstates.name_of(game.soul_here)}: its rules lock SOUL "
                           "colours.")
            kept = online.welcome.get("kind")   # (19f.1) and the same for human or monster
            game.kind_here = ((clean_kind(kept.get("kind")), clean_elements(kept.get("elements")))
                              if isinstance(kept, dict) else None)
            if game.kind_here and game.kind_here != (character.kind, tuple(character.elements)) \
                    and (character.kind, game.kind_here[0]) != ("human", "human"):
                toast.show(f"This server keeps you as you first joined: {words_for(game.kind_here[0], game.kind_here[1])}.")
            stand_in_note = " ".join(str(r) for r in (wear.get("reasons") or [])[:4])[:300] or None
            if isinstance(wear.get("look"), dict):
                asset: Any = find_look(wear["look"], world)
            else:
                asset = character_look(character)
            look = asset.path if asset is not None else ""
        if online is not None:
            progress: Any = None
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
        overworld.on_shop = start_shop   # (16d)
        overworld.on_travel = start_travel   # (19f.3)
        join_games(overworld)
        overworld.on_join = lambda other: offer_fight(other) if other.fight else ask_to_join(other.id, None)   # Z on someone "(in battle)"
        overworld.on_door = serious_play.ask_before   # (20.5c)
        overworld.on_player = lambda other: offer_player(other)   # Z on someone else (14c; 16d: their shop)
    except WorldError as err:
        print(f"[world] {err}")
        toast.show(str(err), ERROR_COLOR)
        if online is not None:
            online.close()
        return
    for problem in problems:
        print(f"[world] {problem}")
    if problems:   # (the first one; all of them are in the console, which a built game doesn't have)
        toast.show(f"{world.info.name} loaded with {len(problems)} problem(s): {problems[0]}", ERROR_COLOR)
    elif note:
        toast.show(note, ERROR_COLOR)
    elif stand_in_note:
        toast.show(stand_in_note, NOTE_COLOR)
    elif game.server is not None and online is not None:
        if game.server.link is not None:
            toast.show(f"Hosting {game.server.name}. Join code {game.server.link.code}"
                       + (" (listed publicly)" if game.server.listed else "") + ". Esc > Copy join code")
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
        party_play.attach(game.session, overworld)   # (20a)
        chat.start(game.session, character, world, shared_store(), faces=game.joining_faces)
        world.text_filter = live_text   # (16c.5: what live things say goes through your word filter)
    companion_play.attach(overworld, game.session, party_play if game.session is not None else None)   # (20b)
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
    game.soul_here = game.kind_here = None   # (19a, 19f.1)
    char_menu.session = None
    companion_play.detach()   # (20b)
    party_play.detach()   # (20a)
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
    elif game.state == "battle" and game.view in (serious_screen, party_fight_screen) and not game.view.ended and not serious_play.watching:   # (20.5a)
        ask("Leave in the middle of a serious fight? It waits for a minute. After that, it counts as a loss.",
            on_yes=return_to_title, back_to=pause_menu, yes="Leave", no="Cancel")
    else:
        return_to_title()


# --- Battles (battle.py, battlescreen.py) ---

def start_battle(args, done, joins=None):
    """A script's {"do": "battle"}. The server's rules come first, then the world's.
    joins (20a): the party members who come in at the start, [(id, their character), ...]."""
    overworld = game.overworld
    world, state = overworld.world, overworld.state
    rules: Any = game.session.rules if game.session is not None else None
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
    if joins is None and game.session is not None and not game.walk_test \
            and party_play.gather(lambda joined: start_battle(args, done, joined)):
        return   # (20a: the party's games answer first, so everyone's in it from the start)
    kind, elements = kind_now()   # (19f.1)
    you = Member(game.character.name, state.stats["hp"], state.stats["max_hp"], state.stat("at"),
                 state.stat("df"), spells=game.character.spells, sheet=overworld.player.sprite,
                 player=True, lv=state.stat("lv"), kind=kind, elements=elements)
    you.form = overworld.player.form   # (17c: a form's battle poses, if it has them)
    party = [you] + (party_joining(joins) if joins else [])   # (20a)
    crew = battle_crew(joins or [])   # (20b)
    along = crew[:max(0, MAX_PLAYERS - len(party))]
    party += along
    for ally in fight_def.party[:max(0, MAX_PLAYERS - len(party))] if joins or along else fight_def.party:
        sheet = world.sheet(ally.sprite)[0] if ally.sprite else None
        party.append(Member(ally.name, ally.hp, ally.hp, ally.at, ally.df, ally.spells, sheet, rogue=ally.rogue,
                            sprite=ally.sprite))
    fight = Fight(fight_def, enemies, party, flee=fight_def.flee, items=world.items(), state=state)
    fight.crew = crew
    fight.old_spells, fight.off = magic_here(rules, book)   # (19f.1)
    you.built, fight.built_rules = built_now(), built_rules_here(rules)   # (19f.2)
    if rules is not None and rules.game_over is not None:
        game_over = rules.game_over
    elif fight_def.game_over is not None:
        game_over = fight_def.game_over
    else:
        game_over = book.settings.game_over
    if game.walk_test:
        game_over = False   # (16c: Walk around has no Game Over)
    background = battle_scene(world, fight_def, enemies, music=False)
    close_menu()
    game.battle_done = done
    game.invite, game.invite_shown = None, False
    battle_screen.soul_fill = soul_now()   # (19a) your SOUL's colour
    battle_screen.start(fight, world, on_end=finish_battle, game_over=game_over,
                        rewards=rules is None or rules.rewards,
                        spells=None if rules is None else rules.spells,
                        alert=chat.alert, lock=chat.lock, background=background,
                        coop=coop_setup() if game.session is not None and not game.walk_test else None)
    battle_screen.friends = {m["id"] for m in party_play.party["members"]} if party_play.party else set()   # (20a)
    battle_screen.bring_in([m.pid for m in party if m.remote])

    def begin():   # (19b: at the intro's swap; the battle waits for the rest of it)
        game.battle_starting = False
        battle_music(world, fight_def, enemies)
        game.state = "battle"
        game.view = battle_screen
        chat.enter_battle(battle_screen)   # chat shows in the battle's own way

    def going():   # (19b: once the intro is over)
        if game.session is not None and not game.walk_test and game.view is battle_screen and battle_screen.active:
            game.session.send_status(True)
            game.session.send_coop("open")   # players near you are asked to join (if the server allows)
    battle_intro(world.transition("battle_start", fight_def.start_transition), overworld, begin, then=going)


def party_joining(joins):
    """(20a) The party's members as they come into a battle at its start (the server is told they're in)."""
    setup = coop_setup()
    members = []
    for pid, me in joins:
        member = joiner(pid, me)
        if member is not None:
            member.sheet = setup.sheet_for(pid, None)
            member.form = setup.form_for(pid)
            members.append(member)
        game.session.send_coop("answer", to=pid, ok=member is not None)
    return members


def battle_crew(joins):
    """(20b) The companions who came to a battle that starts here, as Members, in the party's
    order: yours, and those of the party members who come in at its start."""
    world = game.overworld.world

    def sheet_for(_pid, sprite):
        return world.sheet(sprite)[0]
    crew = [companion_member(m.who, companion_play.you, companion_stats(m), sheet_for) for m in companion_play.along()]
    for pid, me in joins:
        crew += companions_from(pid, me, world.companions(), sheet_for)
    order: Any = [list(slot) for slot in party_play.party.get("slots", ())] if party_play.party is not None else []
    return sorted([m for m in crew if m is not None], key=lambda m: order.index(m.companion) if m.companion in order else len(order))


def pulled_into_battle(message):
    """(20a) Someone in your party starts a battle here: your game goes along at once."""
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    if game.state != "overworld" or game.walk_test or game.battle_starting or game.transition is not None:
        return
    if chat.typing:
        chat.input.close()
    game.overworld.player.walking = False
    game.session.send_coop("join", **{"with": sender.get("id"), "battle": message.get("battle"), "me": joining_me()})


def joining_me():
    """Your character as it is now, for someone else's battle."""
    me = joiner_stats(game.overworld.state, game.character.name, game.character.spells, *kind_now(), built_now())
    me["soul"] = soulstates.clean(soul_now())   # (19d: older games ignore it)
    along = companion_play.along()   # (20b: likewise)
    if along:
        me["companions"] = [companion_stats(m) for m in along]
    return me


def battle_intro(transition, overworld, begin, walked_into=True, then=None, view: Any = battle_screen):
    """(19b) Play a battle's start transition: the room until its swap (begin() puts the
    battle on screen), then the battle, which waits for it to end (then then()). The party,
    the enemy you walked into and your SOUL are drawn moving by it, so they don't stand in
    the room meanwhile."""
    stage = None
    if transition is not None and transition.special:
        stage, overworld.hidden = battle_stage(view, overworld, walked_into=walked_into)
    game.battle_starting = True
    if transition is not None:
        view.hold_ui()   # (19d: the party's boxes and the buttons slide up once it's over)

    def ended():
        overworld.hidden.clear()
        view.show_ui()
        if then is not None:
            then()
    play_transition(transition, begin, on_end=ended, stage=stage)


def battle_scene(world, fight_def, enemies=(), music=True):
    """A battle's background (a Surface, or None for the grid), and (unless music=False:
    19b, it waits for the intro's swap) its music started: battle_music()."""
    background = None
    if fight_def is not None and fight_def.background:
        try:
            image = pygame.image.load(str(world.root / "backgrounds" / f"{fight_def.background}.png"))
            background = pygame.transform.scale(image, (WINDOW_SIZE[0], 380))
        except (pygame.error, OSError) as err:
            print(f"[battle] background {fight_def.background}: {err}")
    if music:
        battle_music(world, fight_def, enemies)
    return background


BATTLE_MUSIC = "battle"   # (19e fix 1) every battle's music unless it has its own: Assets/Audio/Music/battle.ogg


def battle_music(world, fight_def, enemies=()):
    """A battle's music: the battle's, else the first enemy's own (16a), else (19e fix 1) the
    battle music: the world's own music/battle if it has one, else the game's. A track the
    world doesn't have is passed over, so a battle is never left with the room's music."""
    if game.music_before is None:   # (19f.1.5: end_battle() goes back to it)
        game.music_before = (audio.wanted,)
    names = [fight_def.music if fight_def is not None else None] + [e.music for e in enemies] + [BATTLE_MUSIC]
    for name in names:
        if name and world.has_music(name):
            audio.play_music(world.music(name))
            return


# --- (19b) Transitions over the whole screen: a battle starting and ending (transitions.py) ---

def transition_sound(name):
    world: Any = game.overworld.world if game.overworld is not None else None
    path = world.sound(name) if world is not None else None
    if path is not None:
        audio.play_sfx(path)


def play_transition(transition, on_swap, on_end=None, stage=None):
    """Play a transition over the screen: what's on screen changes at its swap (on_swap()),
    and nothing takes keys until it's over (on_end()). None: both straight away."""
    if game.transition is not None:
        game.transition.finish()   # (one at a time: one still going ends at once)
    if transition is None:
        on_swap()
        if on_end is not None:
            on_end()
        return

    def ended():
        game.transition = None
        if on_end is not None:
            on_end()
    game.transition = Run(transition, stage, on_swap=on_swap, on_end=ended, play=transition_sound, size=WINDOW_SIZE)


def battle_stage(view, overworld, walked_into=True):
    """Who and what a battle's transition moves (transitions.make_stage), and what to hide in
    the room meanwhile. walked_into: the enemy you walked into (if what you talked to is one)
    slides in from where it stood; False: they all fade in."""
    actor: Any = overworld.talked if walked_into else None
    if actor is not None and actor.obj.properties.get("enemy") is not True:
        actor = None   # (someone who starts a battle by talking isn't the enemy: it fades in)
    return make_stage(view, overworld, actor, ROOM_ZOOM, WINDOW_SIZE)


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

    def form_for(pid):   # (17c)
        if pid == session.you:
            return overworld.player.form
        other = overworld.others.get(pid)
        return other.form if other is not None else None

    def chooser_for(owner):   # (20b) the party's mode: their own player, or (Authoritative) its leader
        party = party_play.party
        if party is None or party.get("mode") == "vote" or owner not in party_ids():
            return owner
        leader = party["leader"]
        return leader if leader == session.you or versions_has(session.version_of(leader), "companions") else owner

    return Coop(session.send_coop, session.you, session.rules.choose_time, sheet_for, world.battles().patterns,
                session.version_of, form_for, world.companions(), chooser_for)


def handle_coop(message):
    """A co-op message from the server (battlerelay.py)."""
    action = message.get("do")
    if party_play.gather_message(message):   # (20a)
        return
    if action == "pull":
        pulled_into_battle(message)
    elif action == "invite":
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
        if message.get("ok") is True and sender.get("id") in party_ids():
            pass   # (20a: the party comes along without asking)
        elif message.get("ok") is True:
            toast.show(f"Joining {clean_text(str(sender.get('name') or 'their'), 20)}'s battle...")
        else:
            toast.show(str(message.get("reason") or "You couldn't join that battle.")[:200], ERROR_COLOR)
    elif action == "data" and isinstance(message.get("data"), dict) and message["data"].get("k") == "joining" \
            and game.state == "overworld" and not game.battle_starting:
        join_battle(message["data"])
    elif action in ("challenged", "challenge_sent", "declined", "refused", "duel") or (
            action == "data" and isinstance(message.get("data"), dict) and message["data"].get("k") == "start"
            and game.state == "overworld" and not game.battle_starting):
        handle_challenge(message)
    elif game.state == "battle":
        game.view.receive(message)
    elif game.battle_starting:   # (19b: your battle's intro is playing; it's on screen at the swap)
        battle_screen.receive(message)


def offer_invite():
    """Ask about a co-op invite once you're free to answer."""
    overworld = game.overworld
    if (game.invite is None or game.invite_shown or game.state != "overworld" or any_submenu_open()
            or overworld.busy or chat.typing or rules_screen.visible or game.transition is not None):
        return
    invite = game.invite
    game.invite_shown = True

    def yes():
        game.invite = None
        ask_to_join(invite["id"], invite["battle"], invite["name"], asked=True)

    def no():
        game.invite, game.invite_shown = None, False

    ask(join_question(invite["id"], invite["name"]), on_yes=yes, on_no=no, back_to=False)


def join_question(player_id, name):
    """ "Kris is in a battle! Join?", saying so when they're on another version (16b.5)."""
    other = version_mismatch(name, game.session.version_of(player_id)) if game.session is not None else ""
    return f"{name} is in a battle! " + (f"{other} " if other else "") + "Join?"


def ask_to_join(player_id, battle_id, name=None, asked=False):
    """Ask to join the battle someone is in (the invite, or Z on them). Their game asks
    them first (16b.5). asked: the player already said yes to joining (the invite);
    Z on someone on another version asks first, so the version note is seen."""
    overworld, session = game.overworld, game.session
    if session is None or overworld is None or game.state != "overworld":
        return False
    if overworld.busy:
        toast.show("Finish what you're doing first.")
        return True
    if name is None:
        name = next((clean_text(str(p.get("name") or ""), 20) for p in session.roster
                     if isinstance(p, dict) and p.get("id") == player_id), "") or "them"
    if not asked and version_differs(session.version_of(player_id)):
        ask(join_question(player_id, name), back_to=False,
            on_yes=lambda: ask_to_join(player_id, battle_id, name, asked=True))
        return True
    session.send_coop("join", **{"with": player_id, "battle": battle_id, "me": joining_me()})
    toast.show(f"Asking {name} to let you in...")
    toast.time_left = JOIN_ASK_TIME   # (their answer, or "didn't answer", replaces it)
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
        battle_screen.soul_fill = soul_now()   # (19a) your SOUL's colour
        battle_screen.start_follower(state, world, book, overworld.state, on_end=finish_battle, game_over=game_over,
                                     rewards=rules.rewards, spells=rules.spells, alert=chat.alert, lock=chat.lock,
                                     background=None, coop=coop_setup())
    except BattleError as err:
        print(f"[coop] {err}")
        toast.show(f"Couldn't join: {err}", ERROR_COLOR)
        session.send_coop("leave")
        return
    enemies = [f.enemy for f in battle_screen.fight.foes]
    battle_screen.background = battle_scene(world, fight_def, enemies, music=False)
    close_menu()
    overworld.player.walking = False
    game.battle_done = None   # (the battle's script is the leader's)
    game.invite, game.invite_shown = None, False

    def begin():   # (19b: at the intro's swap)
        game.battle_starting = False
        battle_music(world, fight_def, enemies)
        game.view = battle_screen
        game.state = "battle"
        chat.enter_battle(battle_screen)
        session.send_status(True)
    battle_intro(world.transition("battle_start", fight_def.start_transition if fight_def is not None else None),
                 overworld, begin, walked_into=False)


# --- Battles between players (duel.py; the server's side is battlerelay.py) ---

CHALLENGE_TIME = 60.0   # seconds a challenge waits for your answer


def my_fighter():
    """Your character as it is now, for a battle between players. Your own attacks go with
    it (their patterns), except those over the server's limits (greyed out in FIGHT)."""
    me = joiner_stats(game.overworld.state, game.character.name, game.character.spells, *kind_now(), built_now())
    me["soul"] = soulstates.clean(soul_now())   # (19f.1: it's their ability now)
    rules = game.session.rules
    me["attacks"], me["own"], game.duel_blocked = pack_own(game.character.attacks, Limits.of(rules),
                                                           rules.own_attacks, USER_PATTERNS_DIR)
    game.duel_me = me
    return me


def my_side():
    """(20.5b) my_fighter(), with the patterns of yours that your companions attack with (the server knows the rest of
    them: seriousplay.SeriousPlay sends it with your progress)."""
    me, rules = my_fighter(), game.session.rules
    crew = game.overworld.state.crew
    wanted = [a for companion in (crew.active(CREW_PLACES) if crew else []) for a in companion.who.attacks
              if a.startswith(OWN_ATTACK)]
    if wanted:
        ids, own, _blocked = pack_own(list(dict.fromkeys(wanted))[:8], Limits.of(rules), rules.own_attacks, USER_PATTERNS_DIR)
        me = dict(me, crew_attacks=ids, own={**own, **me["own"]})
    return me


def duel_own(you_me, opponent):
    """Both players' own attacks for the battle, as the server passed them on (fitted to its
    limits), checked again here with the same code."""
    rules = game.session.rules
    limits, allowed = Limits.of(rules), rules.own_attacks
    them = opponent.get("me") if isinstance(opponent.get("me"), dict) else {}
    return {game.session.you: unpack_own(you_me, limits, allowed),
            opponent.get("id"): unpack_own(them, limits, allowed)}


def offer_player(other):
    """Z on another player: (16e) Trade or Challenge, and (16d) Shop if their shop is open.
    On a server older than 16e: a challenge, or the shop's menu."""
    session = game.session
    if session is None or game.state != "overworld" or game.overworld.busy:
        return False
    shop = other.shop and session.server_has("shops")
    if not session.server_has("trades") and not shop and not session.server_has("parties"):
        return offer_to_challenge(other.id, other.name)

    def enter_shop():
        close_menu()
        session.send_shop("enter", seller=other.id)

    def ask_trade():
        close_menu()
        session.send_trade("ask", to=other.id)

    def challenge():
        close_menu()
        offer_to_challenge(other.id, other.name)
    buttons = []
    if shop:
        buttons.append(("Shop", enter_shop, True))
    if session.server_has("trades"):
        why = trade_why_not(other)
        buttons.append((f"Trade ({why})" if why else "Trade", ask_trade, why is None))
    buttons += party_buttons(other)   # (20a)

    def then(what):   # (20b)
        close_menu()
        what()
    buttons += [(label, lambda do=what: then(do), True) for label, what in companion_play.choices_about(other)]
    if serious_play.can_attack_here and other.id not in party_ids() and versions_has(session.version_of(other.id), "marked_rooms"):   # (20.5c)
        buttons.append(("Attack", lambda: then(lambda: serious_play.attack(other.id)), True))
    buttons += [("Challenge", challenge, True),
                ("Back", close_menu, True)]
    if shop:
        note = "Their shop is open." if not other.shopping else "Their shop is open (someone may be in it)."
    else:
        note = "(trading)" if other.trading else ""
    record = shown_record(next((p for p in session.roster if isinstance(p, dict) and p.get("id") == other.id), None))
    if record:   # (20.5a)
        note = f"{note}  Serious fights: {record}".strip()
    show_live_menu(f"{other.name}'s shop" if shop else other.name, note, buttons)
    return True


def offer_fight(other):
    """(20.5c) Z on somebody in a serious fight: watch it, or help their side while that's possible."""
    if game.session is None or game.state != "overworld" or game.overworld.busy:
        return False

    def then(what):
        close_menu()
        what(other.id)
    buttons = [(f"Help {other.name}", lambda: then(serious_play.join), True)] if other.fight == "help" else []
    show_live_menu(other.name, "In a serious fight." + (" Others can join their side until the first turn is over." if buttons else ""),
                   buttons + [("Watch", lambda: then(serious_play.watch), True), ("Back", close_menu, True)])
    return True


def party_buttons(other):
    """(20a) What Z on another player can do about parties."""
    session = game.session
    if not session.server_has("parties") or not session.rules.parties:
        return []

    def do(action, **fields):
        close_menu()
        party_play.send(action, **fields)

    def follow():
        close_menu()
        party_play.follow(True)
    if other.id in party_ids():
        if party_play.party["leader"] == other.id and not party_play.following:
            return [("Follow", follow, True)]
        return []
    why = party_why_not(other.id)
    return [(f"Invite to party ({why})" if why else "Invite to party", lambda: do("invite", to=other.id), why is None)]


char_menu.play, char_menu.invite_why = party_play, lambda pid: party_why_not(pid)
char_menu.crew_play = companion_play   # (20b)


def open_bring_list():
    """(20c) C > PARTY > Your companions: bring one the player made along, or send one home."""
    close_menu()
    bring_list.open(game.overworld.state.crew, companion_play.own_changed)


char_menu.on_own = open_bring_list


def party_ids():
    return {m["id"] for m in party_play.party["members"]} if party_play.party is not None else set()


def party_why_not(player_id):
    """(20a) Why someone can't be invited, in a few words, or None (the server checks again)."""
    session = game.session
    if not session.rules.parties:
        return "off on this server"
    if party_play.party is not None and not party_play.leads:
        return "only the leader can"
    if party_play.party is not None and len(party_play.party["members"]) >= MAX_PARTY:
        return "the party is full"
    if not versions_has(session.version_of(player_id), "parties"):
        return f"they need {shown_version(FEATURES['parties'])}"
    return None


def trade_why_not(other):
    """(16e) Why Trade is greyed out for this player, in a few words, or None (the server
    checks everything again, and says the rest)."""
    session = game.session
    if session.rules.trades == "off":
        return "off on this server"
    version = session.version_of(other.id)
    if version is not None and not versions_has(version, "trades"):
        return f"they need {shown_version(FEATURES['trades'])}"
    return None


def offer_to_challenge(player_id, name):
    """Z on another player, or Challenge on the Players screen: ask first. (20.5a) A friendly battle or
    a serious fight, where there are both."""
    session = game.session
    if session is None or game.state != "overworld" or game.overworld.busy:
        return False
    if not session.rules.pvp or session.rules.battles == "off":
        toast.show("Battles between players are off on this server.")
        return True
    off = game.overworld.room.no_battles
    serious = session.server_has("serious") and session.rules.serious != "off" and "serious" not in off \
        and versions_has(session.version_of(player_id), "serious")
    if "friendly" in off and not serious:   # (19f.3)
        toast.show(areas.NO_BATTLES["friendly"])
        return True
    if serious:
        both = "friendly" not in off

        def friendly():
            session.send_coop("challenge", to=player_id, me=my_fighter())
        ask(f"Challenge {name}? " + ("Nothing is lost in a friendly battle. " if both else "")
            + "In a serious fight, lost HP stays lost, and something can be at stake.",
            on_yes=friendly if both else lambda: serious_play.ask(player_id),
            on_no=(lambda: serious_play.ask(player_id)) if both else None, back_to=False,
            yes="Friendly" if both else "Serious", no="Serious" if both else "Cancel", third=("Cancel", None) if both else None)
        return True
    other = version_mismatch(name, session.version_of(player_id))   # (16b.5)
    ask(f"Challenge {name} to a friendly battle?" + (f" {other}" if other else ""),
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
    if game.challenge_shown or any_submenu_open() or overworld.busy or chat.typing or rules_screen.visible \
            or game.transition is not None:   # (19b: not while the screen changes)
        return
    game.challenge_shown = True
    session = game.session

    def yes():
        game.challenge = None
        session.send_coop("accept", challenge=challenge["id"], me=my_fighter())

    def no(why=None):
        game.challenge, game.challenge_shown = None, False
        session.send_coop("decline", challenge=challenge["id"], **({"why": why} if why else {}))

    other = version_mismatch(challenge["name"], session.version_of(challenge.get("from")))   # (16b.5)
    if other:
        ask(f"{challenge['name']} challenges you to a friendly battle! {other}", on_yes=yes, on_no=no,
            back_to=False, yes="Accept", no="Decline", third=("Refuse", lambda: no("versions")))
    else:
        ask(f"{challenge['name']} challenges you to a friendly battle! Accept?", on_yes=yes, on_no=no, back_to=False)


def handle_challenge(message):
    action, session = message.get("do"), game.session
    sender = message.get("from") if isinstance(message.get("from"), dict) else {}
    if action == "challenged":
        if game.state == "overworld" and game.challenge is None:
            game.challenge = {"id": message.get("challenge"), "name": clean_text(str(sender.get("name") or "Someone"), 20),
                              "from": sender.get("id"), "at": game.time}
            game.challenge_shown = False
        else:
            session.send_coop("decline", challenge=message.get("challenge"))
    elif action == "challenge_sent":
        to = message.get("to") if isinstance(message.get("to"), dict) else {}
        toast.show(f"Challenge sent to {clean_text(str(to.get('name') or 'them'), 20)}.")
    elif action == "declined":
        by = clean_text(str(message.get('by') or 'They'), 20)
        toast.show(f"{by} refused because you're on different versions." if message.get("why") == "versions"
                   else f"{by} turned down your challenge.")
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


class FightHost:
    """(20.5a) What the game lends seriousplay.SeriousPlay, your side of a serious fight."""
    overworld = staticmethod(lambda: real_overworld())
    name = staticmethod(lambda: game.character.name)
    time = staticmethod(lambda: game.time)
    keeping = staticmethod(lambda: game.keeping)
    takes = staticmethod(lambda: settings.get("fight_requests") != "nobody")

    @staticmethod
    def toast(text, bad=False):
        toast.show(text, ERROR_COLOR if bad else WHITE)

    @staticmethod
    def hush():
        """The message at the bottom goes: something else is coming there."""
        toast.time_left = 0.0

    @staticmethod
    def question(text, yes, no, words):
        ask(text, on_yes=yes, on_no=no, back_to=False, yes=words[0], no=words[1])

    @staticmethod
    def drop_question():
        if confirm_menu.visible or live_menu.visible:
            close_menu()

    @staticmethod
    def can_be_asked():
        return game.state == "overworld" and not game.walk_test and game.trade is None and game.trade_ask is None \
            and games_play.contest is None and not game.battle_starting

    @staticmethod
    def free():
        return free_for_party() and not game.overworld.busy and not chat.typing

    @staticmethod
    def fighter():
        return my_side()

    # (20.5c) Attacks

    with_crew = staticmethod(lambda: settings.get("fight_crew") is not False)

    @staticmethod
    def can_fight(watching):
        """Whether an attack can begin now, as far as what's going on here goes (menus aside)."""
        return (game.state == "battle" if watching else FightHost.can_be_asked()) and game.transition is None \
            and not game.battle_starting and not game.overworld.busy and companion_play.acting is None

    @staticmethod
    def menu_open():
        return any_submenu_open() or shop_setup.visible

    @staticmethod
    def close_menus():
        close_menu()
        if shop_setup.visible:
            shop_setup.close()

    @staticmethod
    def on_view():
        """Whether the fight somebody watches is on the screen, its intro over."""
        return game.state == "battle" and game.view is party_fight_screen and game.transition is None and not game.battle_starting

    @staticmethod
    def can_show(resume):
        """Whether the fight can go on the screen now. When it was waiting for them to come back, whatever
        the room does as they arrive makes way for it."""
        overworld = game.overworld
        if game.state != "overworld" or game.transition is not None or rules_screen.visible or overworld is None \
                or game.battle_starting:
            return False
        if resume or overworld.busy:
            overworld.stop_scripts()
            textbox.close()
        return True

    @staticmethod
    def show(begin, stakes, here):
        (show_party_fight if begin.get("party") is True else show_fight)(begin, stakes, here)

    @staticmethod
    def after(home):
        """Once the fight is off the screen: finished, back to the last save."""
        game.battle_done = None if home is None else lambda _outcome: FightHost.go_home(home)

    @staticmethod
    def go_home(home):
        overworld, info = game.overworld, game.overworld.world.info
        try:
            spot = progress_from_dict(dict(home, format=1, state={}))
        except ValueError:
            spot = None
        if spot is None or not overworld.resume(spot):
            overworld.enter(info.start_room, info.start_spawn)
        toast.show("Back to the last save.")


def show_fight(begin, stakes, here):
    """(20.5a) A serious fight, run by the server, on the screen (seriousscreen.py): the battle's intro, and then
    here() says it's there."""
    session, overworld = game.session, game.overworld
    world, rules = overworld.world, session.rules
    other: Any = begin.get("with") if isinstance(begin.get("with"), dict) else {}
    if begin.get("resume") is True:
        my_fighter()   # (which of their own attacks can't be used here: game.duel_blocked)

    def them():
        return overworld.others.get(other.get("id"))

    def sheet_for(seat):
        return overworld.player.sprite if seat == begin.get("seat") else getattr(them(), "sheet", None)

    def form_for(seat):
        return overworld.player.form if seat == begin.get("seat") else getattr(them(), "form", None)
    close_menu()
    overworld.player.walking = False
    game.battle_done = None
    game.invite, game.invite_shown = None, False
    serious_screen.soul_fill, serious_screen.states = soul_now(), rules.pvp_states
    serious_screen.start_fight(
        begin, stakes, world, on_end=finish_battle, net=session.send_fight, choose_time=rules.choose_time,
        patterns=world.battles().patterns, sheet_for=sheet_for, alert=chat.alert, lock=chat.lock, spells=rules.spells,
        own={begin.get("seat"): fitted_already(begin.get("you")), other.get("seat"): fitted_already(begin.get("them"))},
        blocked=game.duel_blocked, form_for=form_for)
    on_screen(serious_screen, here)


def show_party_fight(begin, stakes, here):
    """(20.5b) The same for a fight between two sides."""
    session, overworld = game.session, game.overworld
    world, rules = overworld.world, session.rules
    if begin.get("resume") is True:
        my_fighter()

    def look_for(entry):
        """(the look, the form) of somebody in it: a player, or a companion."""
        pid, mine = entry.get("id"), entry.get("id") == session.you
        if entry.get("companion") is not None:
            who = world.companions().of(pid, entry["companion"])
            return (world.sheet(who.sprite)[0] if who is not None else None), None
        if mine:
            return overworld.player.sprite, overworld.player.form
        other = overworld.others.get(pid)
        return getattr(other, "sheet", None), getattr(other, "form", None)
    raw: Any = begin.get("own") if isinstance(begin.get("own"), dict) else {}
    own = {int(seat): fitted_already({"own": patterns}) for seat, patterns in raw.items() if str(seat).isdigit()}
    joined = begin.get("joined") is True and serious_play.watching   # (20.5c: it's on the screen already)
    if begin.get("joined") is True:
        my_fighter()
    close_menu()
    overworld.player.walking = False
    game.battle_done = None
    game.invite, game.invite_shown = None, False
    party_fight_screen.soul_fill, party_fight_screen.states = soul_now(), rules.pvp_states
    party_fight_screen.start_fight(
        begin, stakes, world, on_end=finish_battle, net=session.send_fight, choose_time=rules.choose_time,
        patterns=world.battles().patterns, look_for=look_for, alert=chat.alert, lock=chat.lock, spells=rules.spells,
        own=own, blocked=game.duel_blocked, fit=lambda patterns: fitted_already({"own": patterns}),
        stake_words=serious_play.in_words)
    if joined:
        party_fight_screen.show_ui(at_once=True)
        session.send_status(True)
        here()
        return
    on_screen(party_fight_screen, here)


def on_screen(view, here):
    """The intro of a serious fight, and then here()."""
    session, overworld = game.session, game.overworld

    def swap():
        game.battle_starting = False
        game.view, game.state = view, "battle"
        chat.enter_battle(view)
        if not serious_play.watching:
            session.send_status(True)
        battle_music(overworld.world, None)
    battle_intro(overworld.world.transition("battle_start", None), overworld, swap, walked_into=False, then=here, view=view)


serious_play = SeriousPlay(serious_screen, stakes_screen, FightHost(), party_fight_screen)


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
    old_spells, off = magic_here(rules, world.battles())   # (19f.1)
    duel = Duel(mine, theirs, allowed_spells=rules.spells, old_spells=old_spells, off=off,
                built_rules=built_rules_here(rules))   # (19f.2)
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

    def form_for(pid):   # (17c)
        if pid == session.you:
            return overworld.player.form
        other = overworld.others.get(pid)
        return other.form if other is not None else None

    close_menu()
    overworld.player.walking = False
    game.battle_done = None
    game.view = duel_screen
    game.state = "battle"
    game.invite, game.invite_shown = None, False
    duel_screen.soul_fill = soul_now()   # (19a) your SOUL's colour
    duel_screen.states = session.rules.pvp_states   # (19a) attacks may set the SOUL's state
    duel_screen.start_duel(session.you, opponent_id, state, world, on_end=finish_battle, net=session.send_coop,
                           lead=lead, duel=duel, choose_time=session.rules.choose_time,
                           patterns=world.battles().patterns, sheet_for=sheet_for, alert=chat.alert,
                           lock=chat.lock, spells=session.rules.spells, own=game.duel_own,
                           blocked=game.duel_blocked, form_for=form_for)
    chat.enter_battle(duel_screen)
    session.send_status(True)
    battle_music(world, None)   # (19e fix 1: friendly battles get the battle music too)


def finish_battle(outcome, choice):
    """The battle is over (its effects on your stats are made already). (19b) Back to the
    room with the battle's end transition, unless it was cancelled or ended in a Game Over
    (that has its own: the shattering heart, then Respawn or the title screen)."""
    overworld = game.overworld
    view = game.view if game.view in (serious_screen, party_fight_screen) else battle_screen   # (20.5a)
    fight = view.fight
    if outcome in ("cancelled", "watched") or choice is not None or fight is None:   # (20.5c: "watched")
        overworld.hidden.clear()
        end_battle(outcome, choice)
        return
    transition = overworld.world.transition("battle_end", getattr(fight.battle, "end_transition", None))
    stage, hidden = None, set()
    if transition is not None and transition.special:
        stage, hidden = battle_stage(view, overworld, walked_into=False)

    def swap():
        overworld.hidden = hidden
        end_battle(outcome, choice)
    play_transition(transition, swap, on_end=lambda: overworld.hidden.clear(), stage=stage)


def end_battle(outcome: Any, choice):
    """Back in the room: what the battle's end means (finish_battle() decides when)."""
    overworld = game.overworld
    game.state = "overworld"
    chat.leave_battle()
    if game.session is not None and not game.walk_test:
        game.session.send_status(False)
    # (19f.1.5) What was playing before the battle comes back: the room's music, or what a script or an
    # earlier room left on (it used to be only the room's, so in rooms without any the battle's played on)
    before, game.music_before = game.music_before, None
    music = before[0] if before is not None else overworld.world.music_for(overworld.room)
    if music == "" or (music is None and before is not None):
        audio.stop_music()
    elif music is not None:
        audio.play_music(music)
    done, game.battle_done = game.battle_done, None
    if outcome == "cancelled":
        toast.show("The battle was cancelled.")
        return
    if outcome == "watched":   # (20.5c)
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
    wanted = world.battles().settings
    if wanted.respawn == "revive":
        overworld.state.heal()
        steps = ScriptReader([]).steps([wanted.revive_text], "revive")[0]
        overworld.run(steps)
        return
    progress = game.last_saved
    state = (GameState.from_dict(progress.state, world.stat_rules()) if progress is not None
             else world.new_state())
    if game.session is not None:
        state.limit(game.session.rules.limits(world, lambda msg: toast.show(msg, ERROR_COLOR)))
    overworld.state = state
    if progress is None or not overworld.resume(progress):
        overworld.enter(world.info.start_room, world.info.start_spawn)
    toast.show("Back to your last save.")


def pause():
    """(19d) Escape in the game: the pause menu slides in."""
    pause_menu.slide_next = True
    pause_menu.cursor.at = None   # (19.5: on Resume again; back from Settings it's still on Settings)
    open_menu(pause_menu)


def handle_battle_event(evt):
    if chat.handle_event(evt, can_open=TextField.focused is None and not rules_screen.visible):
        return
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        else:
            pause()
        play_sound("click")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        game.view.handle_event(evt)


def find_look(look, world: Any = None) -> Any:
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
    if game.walk_test:   # (16c: Walk around keeps nothing)
        overworld.save_wanted = False
        return True
    if game.keeping.holding:   # (16d: a sale is half done: save once it's finished or called off)
        overworld.save_wanted = True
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
    if game.walk_test and game.walk_back is None:   # (16c: from Walk around, the title screen is the room editor)
        end_walk()
        return
    if game.walk_test:   # (16c.5: a Walk around online, and the connection went: back to the real world first)
        end_walk()
    if room_editor.visible and room_editor.live is not None:
        room_editor.close()
    if shop_editor.visible and shop_editor.server is not None:   # (16d: a server's shop)
        shop_editor.close()
    shop_setup.close()
    trade_screen.close()   # (16e)
    serious_play.leaving()   # (20.5a)
    game.trade, game.trade_ask, game.trade_ask_shown = None, None, False
    game.party_ask, game.party_ask_shown = None, False   # (20a)
    if game.keeping.holding and game.overworld is not None:   # (16d: a sale half done goes back; 16e: a trade)
        game.keeping.give_back(game.overworld.state)
    game.keeping = Keeping()
    game.shop_view = None
    stop_carrying()
    games_play.reset()            # (19f.3)
    game.transition = None        # (19b: one playing just stops)
    game.battle_starting = False
    if save:
        save_progress()
    if game.state == "battle":
        game.view.leave()   # (co-op: the others carry on, or it's cancelled for them; a duel: they win)
    battle_screen.active = duel_screen.active = False
    shop_screen.close()   # (16d)
    game.shop_done = None
    game.invite, game.invite_shown = None, False
    game.challenge, game.challenge_shown = None, False
    game.battle_done = None
    game.music_before = game.sign_music = None   # (19f.3 fix 3: left in the middle of a battle or a game)
    leave_online()
    close_menu()
    textbox.close()
    game.state = "menu"
    game.overworld = None
    game.character = None
    unpin_worlds()   # (17a: a downloaded copy was only for that game)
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
        toast.show("Chat is saved in UserData/chatlogs while playing online.")


def on_word_filter_toggled(on):
    set_setting(settings, "word_filter", on)
    if on:
        word_filter.ensure_file()
        toast.show("Words on the list now show as ****. Edit list opens it.")


def edit_word_list():
    path = word_filter.ensure_file()
    if not desktop.open_file(path):
        toast.show(f"The word list is {path}")


def join_code_now():
    """(19e fix 2) The join code of the server you're on (hosting it, or joined with it), or None."""
    if game.session is None:
        return None
    if game.server is not None:
        return game.server.link.code if game.server.link is not None else None
    return getattr(game.session.client.dialer, "code", None)


def show_join_code():
    """Every frame: the pause menu has a Copy join code button while there's a code to copy."""
    code = join_code_now()
    if code == game.shown_code:
        return
    game.shown_code = code
    items = [item for item in pause_menu.items if item[0] is not pause_code_button]
    if code is not None:
        pause_code_button.set_text(f"Copy join code {code}")
        items.insert([widget for widget, _ in items].index(pause_players_button) + 1, (pause_code_button, 0))
    pause_menu.items = items
    pause_menu.layout()


def copy_join_code():
    code = join_code_now()
    if code is None:
        return
    link: Any = game.server.link if game.server is not None else None
    if not desktop.copy_text(code):
        toast.show(f"The join code is {code}", NOTE_COLOR)
    elif link is not None and link.status != "online":
        toast.show(f"Join code {code} is copied, but it works only once the master server is reached.", NOTE_COLOR)
    else:
        toast.show(f"Join code {code} is copied. Friends paste it on the Join screen.")


def copy_player_id():
    """Settings > Copy my player ID: what a server's owner needs to make you staff."""
    if game.identity is None:
        game.identity = load_identity()
    player_id = game.identity.player_id
    if desktop.copy_text(player_id):
        toast.show(f"Player ID {player_id} is copied. Server owners need it to make someone staff.")
    else:
        toast.show(f"Player ID: {player_id}", NOTE_COLOR)


def on_fullscreen_toggled(_wanted):
    pygame.display.toggle_fullscreen()
    # Save what the window actually is now, so the file can't drift from reality
    actual = pygame.display.is_fullscreen()
    set_setting(settings, "fullscreen", actual)
    fullscreen_toggle.set_value(actual)


# --- Worlds menu: list, play, import, delete ---

def open_worlds_menu():
    refresh_worlds()
    start_tab(world_tabs, bool(game.world_entries))   # (19.5)
    open_menu(worlds_menu)


def refresh_worlds(select_root=None, note=None):
    """Re-read the world folders and fill the list. note = (text, colour) shown first.
    (17a) Downloaded copies come after your worlds and the built-in ones."""
    unpin_worlds()
    entries = list_worlds() + list_downloads()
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
    origin = (f"Downloaded from {entry.server}" if isinstance(entry, DownloadEntry)
              else "Built-in" if entry.builtin else f"Based on {info.based_on}" if info.based_on   # (17b)
              else "Imported")
    parts = [f"by {info.author}" if info.author else "", f"v{info.version}" if info.version else "", origin]
    return "  -  ".join(p for p in parts if p)


def selected_world() -> Any:
    index = world_list.selected
    return game.world_entries[index] if index is not None else None


def show_world(_index=None, note=None):
    """Fill the details box and enable the buttons for the selected world."""
    entry = selected_world()
    play_button.enabled = entry is not None and entry.info is not None
    duplicate_button.enabled = export_button.enabled = play_button.enabled   # (17b: any world)
    downloaded = isinstance(entry, DownloadEntry)   # (17a)
    delete_button.enabled = entry is not None and (downloaded or not entry.builtin)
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
            based = f"Based on {entry.info.based_on}.  " if entry.info.based_on else ""   # (17b)
            lines.append((f"{based}Content hash: {fingerprint[:16]}", GREY))
            if downloaded:
                lines.append(("Kept apart from your worlds: play or host it, not change it.", GREY))
            elif entry.replaces_builtin:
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
        if isinstance(entry, DownloadEntry):   # (17a: that exact copy)
            pin_world(entry.info.id, entry.root, entry.server)
            touch_download(entry.root)
        else:
            unpin_worlds()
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
        question = (f"'{old.name}' (v{old.version or '?'}) is here already. "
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
    if isinstance(entry, DownloadEntry):   # (17a)
        def delete_download():
            try:
                delete_copy(entry)
            except OSError as err:
                show_world(note=(f"Couldn't delete it: {err}", ERROR_COLOR))
                return
            refresh_worlds(note=(f"Deleted the copy of '{entry.name}' from {entry.server}.", OK_COLOR))

        ask(f"Delete this copy of '{entry.name}' downloaded from {entry.server}? Its saves are kept, "
            "and joining there downloads it again.", on_yes=delete_download)
        return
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


def export_selected_world():
    """(17b) The world as one .zip in UserData/exports, to send by hand."""
    entry = selected_world()
    if entry is None or entry.info is None:
        return
    try:
        path, left_out = export_world(entry)
    except (WorldImportError, OSError) as err:
        show_world(note=(f"Couldn't export it: {err}", ERROR_COLOR))
        return
    desktop.open_folder(path.parent)
    message = f"Exported to {path.name} (in UserData/exports): send that file to share the world."
    if left_out:
        print(f"[worlds] Left out of {path.name}: {', '.join(left_out)}")
        message += f" {len(left_out)} file(s) a world can't hold were left out."
    show_world(note=(message, OK_COLOR))


def start_duplicate():
    """(17b) Worlds > Duplicate: a new world of yours made from the one selected."""
    entry = selected_world()
    if entry is None or entry.info is None:
        return
    game.duplicating = entry
    base = f"{entry.info.name[:MAX_WORLD_NAME - 5].rstrip()} copy"
    name, n = base, 2
    while check_world_name(name, game.world_entries) and n < 100:
        suffix = f" {n}"
        name, n = base[:MAX_WORLD_NAME - len(suffix)].rstrip() + suffix, n + 1
    world_name_title.set_text(f"Duplicate {entry.info.name}")
    world_name_field.set_text(name)
    world_name_note.set_lines([(f"A new world of yours, with everything in {entry.info.name}, to change in Create. "
                                "It has its own saves, which start fresh.", GREY)])
    open_menu(world_name_menu)
    world_name_field.focus()


def finish_duplicate():
    entry = game.duplicating
    if entry is None:
        return
    entries = game.world_entries
    try:
        info, left_out = duplicate_world(entry, world_name_field.text,
                                         taken=[e.info.id for e in entries if e.info is not None], entries=entries)
    except (WorldImportError, OSError) as err:
        world_name_note.set_text(str(err) if isinstance(err, WorldImportError) else f"Couldn't make it: {err}",
                                 ERROR_COLOR)
        return
    game.duplicating = None
    world_name_field.blur()
    message = f"Made '{info.name}', a world of yours. Change it in Create."
    if left_out:
        print(f"[worlds] Left out of {info.name}: {', '.join(left_out)}")
        message += f" {len(left_out)} file(s) a world can't hold were left out."
    refresh_worlds(select_root=info.root, note=(message, OK_COLOR))
    open_menu(worlds_menu)


def cancel_duplicate():
    game.duplicating = None
    world_name_field.blur()
    open_menu(worlds_menu)


world_list = ListBox(font, small_font, 820, rows=3, on_select=show_world,
                     empty_text="No worlds found")
world_details = TextBlock(small_font, 820, lines=5)
play_button = Button("Play", font, (0, 0), play_selected_world)
duplicate_button = Button("Duplicate", font, (0, 0), start_duplicate)   # (17b)
export_button = Button("Export", font, (0, 0), export_selected_world)
delete_button = Button("Delete", font, (0, 0), delete_selected_world)
worlds_menu.add(Label("Worlds", font))
worlds_menu.add(world_list)
worlds_menu.add(world_details)
world_tabs = list_tabs(small_font, "world", [duplicate_button, delete_button],   # (19.5)
                       [Button("Import folder", font, (0, 0), lambda: import_with_dialog("folder")),
                        Button("Import .zip", font, (0, 0), lambda: import_with_dialog("zip"))],
                       [export_button], [Button("Open folder", font, (0, 0), open_worlds_folder)], width=820,
                       words={"This": "Make a copy to change in Create, or remove it",
                              "New": "Bring one in. (Maps are made in Create.)"})
worlds_menu.add(world_tabs)
world_list.button = play_button
worlds_menu.add(Row([play_button, Button("Back", font, (0, 0), go_back)], spacing=60))

# (17b) Duplicate: the new world's name
world_name_title = Label("Duplicate", font)
world_name_field = TextField(font, 640, MAX_WORLD_NAME, placeholder="Its name", on_enter=finish_duplicate)
world_name_note = TextBlock(small_font, 760, lines=3, align="center")
world_name_menu.add(world_name_title)
world_name_menu.add(world_name_field)
world_name_menu.add(world_name_note)
world_name_menu.add(Row([Button("Duplicate", font, (0, 0), finish_duplicate),
                         Button("Cancel", font, (0, 0), cancel_duplicate)], spacing=60))

# Yes / No question (over the Worlds menu)
confirm_text = TextBlock(font, 560, lines=4, align="center")
confirm_yes_button = Button("Yes", font, (0, 0), lambda: answer(True))
confirm_no_button = Button("No", font, (0, 0), lambda: answer(False))
confirm_third_button = Button("", font, (0, 0), lambda: answer("third"))   # (16b.5: Refuse)
confirm_row = Row([confirm_yes_button, confirm_no_button], spacing=60)
confirm_menu.add(confirm_text)
confirm_menu.add(confirm_row, space_before=10)
confirm_menu.cursor.start_last = True   # (19.5: on No or Cancel, so pressing Z twice doesn't delete something)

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
        pick_bottom.widgets = [pick_play, pick_rules_button, pick_back]
    else:
        pick_for.set_text(f"for {world.info.name}")
        pick_bottom.widgets = [pick_play, pick_back]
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


def people_choices(seen=None):
    """(19f.3) [(player id, name)] who can act as a character: who's online, then who was here."""
    out = {}
    info = game.session.staff_info if game.session is not None and seen is None else None
    if isinstance(info, dict):
        for entry in (info.get("players") or []) + (info.get("known") or []):
            if isinstance(entry, dict) and isinstance(entry.get("pid"), str):
                out.setdefault(entry["pid"], clean_text(str(entry.get("name") or "?"), 20))
    for pid, entry in sorted((seen or {}).items(), key=lambda i: -i[1].get("at", 0) if isinstance(i[1], dict) else 0)[:60]:
        if isinstance(entry, dict):
            out.setdefault(pid, clean_text(str(entry.get("name") or "?"), 20))
    return list(out.items())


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
                   on_save=save, players=people_choices(dict(game.server.mod.seen)))
        rules_screen.callbacks["on_back"] = back
    else:
        open_rules("view", game.pick_rules, world, f"Rules of {name}", back_to=pick_menu)


def host_choice():
    """(17a) The world id the Host screen has picked, pinning a downloaded copy if it's one."""
    value = host_world.value
    if not value.startswith("dl:"):
        unpin_worlds()
        return value
    _dl, short, world_id = value.split(":", 2)
    entry: Any = next((e for e in list_downloads(world_id) if e.hash[:16] == short), None)
    if entry is None:
        unpin_worlds()
        return world_id
    pin_world(world_id, entry.root, entry.server)
    touch_download(entry.root)
    return world_id


def edit_host_rules():
    """The Host screen's Rules button: the rules of the picked world's server, in its file."""
    world_id = host_choice()
    try:
        world = open_world(world_id)
    except WorldError as err:
        host_error.set_lines([(str(err), ERROR_COLOR)])
        return
    path = USER_DIR / "servers" / world_id / "rules.json"
    rules, problems = load_rules(path, world)
    for problem in problems:
        print(f"[rules] {problem}")
    note = (f"rules.json has {len(problems)} problem(s), left out: {problems[0]}"
            if problems else f"The rules for hosting {world.info.name}.")

    def save(new_rules):
        try:
            save_rules(path, new_rules)
        except OSError as why:
            return f"Couldn't save the rules: {why}"
        return None
    try:
        seen = read_json(path.with_name("seen.json"), 1024 * 1024)
    except (OSError, ValueError):
        seen = {}
    open_rules("edit", rules, world, "Rules", back_to=host_menu, note=note,
               editable=rules.editing, on_save=save, players=people_choices(seen if isinstance(seen, dict) else {}))


def show_session_rules():
    """Pause > Rules: the rules of the server you're on (the host can change them)."""
    session, world = game.session, game.overworld.world
    name = session.server_info.get("name", "this server")
    if game.server is not None:
        open_rules("edit", game.server.rules, world, f"Rules of {name}", back_to=pause_menu,
                   editable=game.server.rules.editing, on_save=game.server.update_rules,
                   players=people_choices(dict(game.server.mod.seen)),   # (19f.3)
                   live="Saved. Everyone online gets the new rules now.")
    elif session.can("rules"):   # an admin (moderation.py)
        session.send_mod("list")   # (19f.3: who can act as a character)
        open_rules("edit", session.rules, world, f"Rules of {name}", back_to=pause_menu,
                   editable=session.rules.editing, on_save=session.send_rules,
                   versions=session.server_has("versions"),   # (16b.5: an older server has no such rule)
                   placing=session.server_has("live_placing"),   # (16c.5: nor placing)
                   shops=session.server_has("shops"),   # (16d: nor player shops)
                   trades=session.server_has("trades"),   # (16e: nor trades)
                   share=session.server_has("world_download"),   # (17a: nor sharing the world)
                   magic=session.server_has("abilities"),   # (19f.1: nor turning abilities off)
                   built=session.server_has("built_abilities"),   # (19f.2: nor limits for built ones)
                   people=session.server_has("rp"), players=people_choices(),   # (19f.3)
                   parties=session.server_has("parties"),   # (20a)
                   companions=session.server_has("companions"),   # (20b)
                   own_companions=session.server_has("own_companions"),   # (20c)
                   serious=session.server_has("serious"), marked=session.server_has("marked_rooms"),   # (20.5a, 20.5c)
                   live="Sent. Everyone online gets the new rules once the server has them.")
    else:
        open_rules("view", session.rules, world, f"Rules of {name}", back_to=pause_menu, serious=session.server_has("serious"),
                   marked=session.server_has("marked_rooms"))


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
    start_tab(pick_tabs, bool(characters))   # (19.5)
    if problems and note is None:
        note = (f"{len(problems)} character file(s) left out: {problems[0]}", ERROR_COLOR)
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


def selected_character() -> Any:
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
            progress: Any = (None if game.online is not None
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
            lines.append(("None of the looks allowed here is on this PC yet.", GREY))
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
    their_game = (online.get("info") or {}).get("game")
    faces: Any = character_portraits(character, None if versions_has(their_game, "look_faces") else 32)   # (19f.1.5)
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
                           "voice_fp": own_voice.fingerprint if own_voice and own_voice.usable else None,
                           "soul": character.soul,   # (19a; older servers ignore it)
                           **({"built": character.built} if character.built else {}),   # (19f.2, likewise)
                           "kind": character.kind, "elements": list(character.elements)}}   # (19f.1, likewise)
    if online.get("code"):   # across the internet, through the master server
        master = game.code_master
        game.joining = NetClient(master[0], master[1], "join", hello, game.identity,
                                 dialer=InternetDialer(master, online["code"]))
    else:
        game.joining = NetClient(online["host"], online["port"], "join", hello, game.identity)
    own: dict = {}
    for kind, asset in ((LOOK, own_look), (VOICE, own_voice)):
        if asset is not None and asset.usable and asset.source != "builtin":
            own[(kind, asset.fingerprint)] = asset.path
    if faces is not None:
        own[(PORTRAITS, faces.fingerprint)] = faces.folder
    game.exchange = Exchange(shared_store(), world.root, own)
    game.joining_character = character
    game.joining_faces = faces   # (19f.1.5)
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
        show_character(note=("Playing there means agreeing to its rules.", ERROR_COLOR))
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
    game.edit_own_from = game.edit_own_name = None
    game.edit_spells = list(character.spells) if character else []
    game.edit_attacks = list(character.attacks) if character else []
    game.edit_soul = character.soul if character else "red"   # (19a)
    game.edit_built = character.built if character else None   # (19f.2)
    game.edit_kind = character.kind if character else "human"   # (19f.1)
    game.edit_elements = tuple(character.elements) if character else DEFAULT_ELEMENTS
    edit_error.set_text("")
    show_edit_choices()
    edit_tabs.show("Who they are")   # (19.5)
    open_menu(edit_menu)
    name_field.focus()


def edit_look_asset() -> Any:
    """The look being chosen in the editor (the character's own, or from the library)."""
    if game.edit_look == OWN:
        if game.edit_own_from is not None:   # (19f.1.5: a world's, theirs once saved)
            return look_asset(game.edit_own_from, "character", OWN)
        path = game.editing.own_look_file() if game.editing is not None else None
        return look_asset(path, "character", OWN) if path is not None else None
    return find(list_looks(), game.edit_look)


def edit_voice_asset() -> Any:
    if game.edit_voice == OWN:
        path = game.editing.own_voice_file() if game.editing is not None else None
        return voice_asset(path, "character", OWN) if path is not None else None
    return find(list_voices(), game.edit_voice)


def edit_portraits() -> Any:
    """The character's own faces, else (19f.1.5) the ones the chosen look brings."""
    own = load_portraits(game.editing.portraits_dir) if game.editing is not None else None
    if own is not None:
        return own
    look = edit_look_asset()
    return faces_of(look.path) if look is not None and look.usable else None


def show_edit_choices():
    """The chosen look, voice and portraits, on the editor's buttons and preview."""
    look, voice, faces = edit_look_asset(), edit_voice_asset(), edit_portraits()
    kind_button.set_text(words_for(game.edit_kind, game.edit_elements))   # (19f.1)
    attacks_button.set_text(f"Attacks: {len(game.edit_attacks)}" if game.edit_attacks else "Attacks: none")
    look_button.set_text(f"Look: {look.title if look else game.edit_look}")
    voice_button.set_text(f"Voice: {voice.title if voice else game.edit_voice}")
    count = len(faces.names) if faces else 0
    portraits_button.set_text((f"Portraits: {count} face{'s' if count != 1 else ''}"
                               + (" (the look's)" if isinstance(faces, LookFaces) else "")) if count   # (19f.1.5)
                              else "Portraits: none")
    monster = game.edit_kind == "monster"
    soul_button.set_text("SOUL: White" if monster else   # (19a; 19f.1: a monster's is white)
                         f"SOUL: {game.edit_soul.title()}" if not soulstates.is_custom(game.edit_soul) else
                         f"SOUL: {(game.edit_built or builtabilities.STARTER)['name']}")   # (19f.2: a custom one goes by its ability)
    soul_button.enabled = not monster
    look_preview.set_sheet(load_look_file(look.path)[0] if look is not None and look.usable
                           else load_look("player")[0])


def open_portraits(note=None):
    """The character's faces: pick their usual expression, open the folder to add more."""
    faces = edit_portraits()
    portrait_strip.set_faces(faces, game.edit_portrait)
    lines = [note] if note else []
    from_look = isinstance(faces, LookFaces)   # (19f.1.5)
    if from_look:
        lines.append(("These faces come with the look. Click one to make it their usual expression."
                      + (" In a form, chat shows that form's." if len(faces.by_form) > 1 else ""), GREY))
        lines.append(("To draw on them or add more: Save as a set, then Create > Portraits, then New > Use a set.", GREY))
    elif game.editing is None:
        lines.append(("Save the character first: their portraits live in their own folder.", NOTE_COLOR))
    elif faces is None:
        lines.append(("No portraits yet. Put one .png per expression (neutral.png, happy.png...) in "
                      "their folder (Files), then press Refresh.", GREY))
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
    own_faces = faces is not None and not from_look
    use_set_button.enabled = game.editing is not None and (bool(portraitsets.list_sets())   # (18c)
                                                           or (own_faces and look_face_count() > 0))   # (19f.1.5)
    save_set_button.enabled = faces is not None   # (20.5a fix 3: the look's too)
    into_look_button.enabled = own_faces   # (19f.1.5)
    if not portrait_menu.visible:   # (19.5)
        start_tab(portrait_tabs, faces is not None)
    open_menu(portrait_menu)


def show_portrait():
    faces = portrait_strip.faces
    name = portrait_strip.selected
    if faces is not None and name is not None:
        image = faces.surface(name)
        w, h = image.get_size()
        scale = max(1, min(170 // max(w, 1), 170 // max(h, 1)))
        portrait_big.set_image(pygame.transform.scale(image, (w * scale, h * scale)), faces.label(name, full=True))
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


def open_kind():
    """(19f.1) The editor's Human or Monster: what this character is, and so what they can do in
    battles besides fighting."""
    game.kind_before = (game.edit_kind, game.edit_elements)
    show_kind()
    open_menu(kind_menu)


def spells_done():
    show_kind()
    open_menu(kind_menu)


def show_kind():
    monster = game.edit_kind == "monster"
    first, second = game.edit_elements
    kind_pick.set_value(game.edit_kind)
    for pick, value in ((first_pick, first), (second_pick, second)):
        pick.set_options(list(ELEMENTS), value)
        pick.enabled = monster
    if monster:
        lines: list = [("MAGIC has these, and an Action that opens the enemy's ACTs:", GREY)]
    else:
        lines: list = [("The ACT list has these, below the enemy's own ACTs:", GREY)]
    last: Any = None
    ability: Any = None
    if not monster and soulstates.is_custom(game.edit_soul):   # (19f.2: the one built for it)
        own = game.edit_built or builtabilities.clean(builtabilities.STARTER)
        last = (f"{own['name']} ({builtabilities.cost(own)}% TP): "
                f"{builtabilities.facts(own) or 'It does nothing yet.'}", WHITE)
    for ability_id in abilities_of(game.edit_kind, game.edit_soul, game.edit_elements):
        ability = ABILITIES[ability_id]
        lines.append((f"{ability.name} ({ability.tp}% TP): {ability.description}", WHITE))
    if monster:
        lines.append(("A monster's SOUL is white and upside down.", GREY))
    elif soulstates.is_custom(game.edit_soul):
        lines += [last, ("That one is built for their SOUL: change it on the SOUL page.", GREY)]   # (19f.2)
    else:
        lines.append((f"{ability.name} comes from their SOUL's colour, {game.edit_soul}.", GREY))
    kind_words.set_lines(lines)
    count = len(game.edit_spells)
    spells_button.set_text(f"Old spells: {count}" if count else "Old spells: none")


def set_kind(value):
    game.edit_kind = value
    show_kind()


def set_element(place, value):
    """Pick a monster's first or second element; picking the other one's swaps them."""
    elements = list(game.edit_elements)
    if elements[1 - place] == value:
        elements[1 - place] = elements[place]
    elements[place] = value
    game.edit_elements = clean_elements(elements)
    show_kind()


def cancel_kind():
    game.edit_kind, game.edit_elements = game.kind_before
    return_to_editor()


def open_spells(note=None):
    """The editor's Spells: what this character can cast in battles (they cost TP). (19f.1: the old
    ones, for worlds and servers that let players use them.)"""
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
        open_spells("Up to 4 spells. Forget one first.")
        return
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

    def cancel():
        game.attack_flow = False
        open_attacks()
    pattern_screen.new_attack(on_cancel=cancel)


def toggle_attack(index):
    pattern_id = game.attack_ids[index]
    if pattern_id in game.edit_attacks:
        game.edit_attacks.remove(pattern_id)
    elif len(game.edit_attacks) >= 4:
        open_attacks("Up to 4 attacks. Remove one first.")
        return
    else:
        game.edit_attacks.append(pattern_id)
    open_attacks()


def return_to_editor():
    if game.manage is not None:   # (18c: opened from Create)
        game.manage = None
        open_create()
        return
    show_edit_choices()
    open_menu(edit_menu)
    if not name_field.text:
        edit_tabs.show("Who they are")
        name_field.focus()   # (19g.1: a new character: the look came first)


def finish_edit():
    name, problem = check_name(name_field.text, game.characters, editing=game.editing)
    if problem:
        edit_error.set_text(problem, ERROR_COLOR)
        edit_tabs.show("Who they are")   # (19.5)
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
    character.soul = soulstates.clean(game.edit_soul)   # (19a)
    character.built = builtabilities.clean(game.edit_built)   # (19f.2)
    character.kind, character.elements = clean_kind(game.edit_kind), clean_elements(game.edit_elements)   # (19f.1)
    character.spells = list(game.edit_spells)
    character.attacks = list(game.edit_attacks)
    try:
        save_character(character)
    except OSError as err:
        edit_error.set_text(f"Couldn't save the character ({err}).", ERROR_COLOR)
        return
    if game.edit_look == OWN and game.edit_own_from is not None:   # (19f.1.5: the world's look is theirs now)
        try:
            copy_own_look(character, game.edit_own_from)
        except (OSError, ValueError) as err:
            game.editing = character
            edit_error.set_text(f"Saved, but couldn't copy the look ({err}).", ERROR_COLOR)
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


def show_for_character(bottom: Any, choose, tabs: Any, make_own_button):
    """(19.5) A list of looks or voices opened from Create has nobody to choose for: no Choose or Make own."""
    back = bottom.widgets[-1]
    bottom.widgets = [back] if game.manage else [choose, back]
    look_grid.choosing = game.manage is None
    this = tabs.pages[0]
    this.widgets = [w for w in this.widgets if w is not make_own_button]
    if not game.manage:
        this.widgets.insert(1, make_own_button)


def open_look_gallery(note=None, select=None):
    own = game.editing.own_look_file() if game.editing is not None else None
    looks = ([look_asset(own, "character", OWN)] if own is not None else []) + list_looks()
    here = game.pick_checker.root if game.pick_checker is not None else None
    looks += list_world_looks(first=here)   # (19f.1.5: the ones your worlds bring)
    report_problems(looks)
    badge = rule_badge(LOOK)
    gallery_title.set_text("Looks" if game.manage else "Choose a look")
    gallery_for.set_text("Your looks and the game's. Characters pick theirs in the character editor."
                         if game.manage else f"Badges show what {game.pending_world_name} allows" if badge else
                         "Double-click a look to wear it")
    look_grid.set_looks(looks, select or game.edit_own_name or game.edit_look, badge)
    show_for_character(look_bottom, choose_look_button, look_tabs, own_look_button)   # (19.5)
    show_gallery_look(note)
    if not gallery_menu.visible:   # (19.5; Refresh stays on Files)
        start_tab(look_tabs, bool(looks))
    open_menu(gallery_menu)


def show_gallery_look(note=None):
    asset = look_grid.selected_asset
    big_preview.set_sheet(look_grid.sheet(asset))
    choose_look_button.enabled = asset is not None and asset.usable and game.manage is None
    copy_look_button.enabled = asset is not None and asset.fingerprint is not None
    rename_look_button.enabled = delete_look_button.enabled = asset is not None and asset.source == "yours"   # (18c)
    own_look_button.enabled = (asset is not None and asset.usable and asset.source != "character"
                               and game.editing is not None)
    edit_look_button.enabled = export_look_button.enabled = asset is not None and asset.source == "yours"   # (17c)
    lines = [note] if note else []
    if asset is None:
        lines.append(("No looks yet. New > Import makes one from pictures, or put a look's .png and .json "
                      "in the folder (Files), then press Refresh.", GREY))
    elif not asset.usable:
        lines.append((asset.problem, ERROR_COLOR))
    else:
        sheet, count = look_grid.sheet(asset), count_in(asset.path)
        extra = ([f"{len(sheet.forms) + 1} forms"] if sheet is not None and sheet.forms else []) \
            + ([f"{count} face{'s' if count != 1 else ''}"] if count else [])   # (19f.1.5)
        lines.append((f"{asset.title}  -  " + (f"From {asset.world}" if asset.world else SOURCE_NAMES[asset.source])
                      + "".join(f"  -  {e}" for e in extra) + f"  -  fingerprint {asset.short}...", WHITE))
        if asset.world and game.manage is None:
            lines.append(("Choose gives this character its own copy" + (", faces and all" if count else "")
                          + ": it goes with them everywhere.", GREY))
        if asset.warnings:
            lines.append((f"{len(asset.warnings)} small problem(s): {asset.warnings[0]}",
                          NOTE_COLOR))
        big = big_look_note(asset.path)
        if big:
            lines.append((big, NOTE_COLOR))
    gallery_details.set_lines(lines)


def big_look_note(json_path):
    """(17c fix 1) What to say when a look is too big to send to other players online, or None."""
    size: Any = look_size(json_path) if json_path is not None else None
    if not size or size <= SHARE_LIMITS[LOOK]:
        return None
    return (f"This look is {size_text(size)}: other players can only be sent {size_text(SHARE_LIMITS[LOOK])}, "
            "so online they'd see the Default look.")


def choose_look():
    asset = look_grid.selected_asset
    if asset is not None and asset.usable:
        game.edit_look = asset.name
        game.edit_own_from = game.edit_own_name = None
        if asset.world:   # (19f.1.5: theirs, copied when the character is saved)
            game.edit_look, game.edit_own_from, game.edit_own_name = OWN, asset.path, asset.name
        return_to_editor()
        big = big_look_note(asset.path)
        if big:
            toast.show(big, NOTE_COLOR)


def make_own(kind: Any):
    """Copy the selected library look or voice into the character's folder, as theirs."""
    character = game.editing
    asset: Any = look_grid.selected_asset if kind == LOOK else selected_voice()
    if character is None or asset is None or not asset.usable:
        return
    try:
        if kind == LOOK:
            copy_own_look(character, asset.path)
            game.edit_look = OWN
            game.edit_own_from = game.edit_own_name = None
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
    voice_title.set_text("Voices" if game.manage else "Choose a voice")
    show_for_character(voice_bottom, choose_voice_button, voice_tabs, own_voice_button)   # (19.5)
    voice_for.set_text("Your voices and the game's (drop a .wav or .ogg here to add one)" if game.manage else
                       f"Badges show what {game.pending_world_name} allows" if badge else "Click a voice to hear it")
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
    if not voice_menu.visible:   # (19.5)
        start_tab(voice_tabs, bool(voices))
    open_menu(voice_menu)


def selected_voice() -> Any:
    index = voice_list.selected
    return game.voices[index] if index is not None and index < len(game.voices) else None


def show_voice(index=None, note=None):
    voice: Any = selected_voice()
    usable = bool(voice) and voice.usable
    choose_voice_button.enabled = play_voice_button.enabled = usable
    choose_voice_button.enabled = usable and game.manage is None   # (18c: from Create, nobody to choose for)
    copy_voice_button.enabled = bool(voice) and voice.fingerprint is not None
    rename_voice_button.enabled = delete_voice_button.enabled = export_voice_button.enabled = \
        bool(voice) and voice.source == "yours"
    own_voice_button.enabled = usable and voice.source != "character" and game.editing is not None
    lines = [note] if note else []
    if voice is None:
        lines.append(("No voices. Put a .wav or .ogg in the folder (Files), then press "
                      "Refresh.", GREY))
    elif not usable:
        lines.append((voice.problem, ERROR_COLOR))
    else:
        lines.append((f"{voice.title}  -  {SOURCE_NAMES[voice.source]}  -  "
                      f"fingerprint {voice.short}...", WHITE))
        if index is not None:
            play_sample(voice)   # clicking a voice plays it
    voice_details.set_lines(lines)


def play_sample(voice: Any = None):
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


def import_character_from(path, back=None):
    """back: (17b) from the one Import, away from the character picker: where to go after
    it's done (what happened is said in a toast)."""
    try:
        pending = prepare_character_import(path)
    except CharacterImportError as err:
        print(f"[characters] Import of {path} refused: {err}")
        if back is not None:
            toast.show(f"Import failed: {err}", ERROR_COLOR)
            back()
            return
        refresh_characters(note=(f"Import failed: {err}", ERROR_COLOR))
        return
    game.import_back = back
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
    back, game.import_back = game.import_back, None
    try:
        character = pending.commit(keep_both=keep_both)
    except CharacterImportError as err:
        pending.cancel()
        if back is not None:
            toast.show(f"Import failed: {err}", ERROR_COLOR)
            back()
            return
        refresh_characters(note=(f"Import failed: {err}", ERROR_COLOR))
        open_menu(pick_menu)
        return
    if back is not None:   # (17b)
        toast.show(f"Imported {character.name}. Pick them to play a world.", OK_COLOR)
        back()
        return
    refresh_characters(select_id=character.id, note=(f"Imported {character.name}.", OK_COLOR))
    open_menu(pick_menu)


def cancel_character_import():
    if game.importing is not None:
        game.importing.cancel()
        game.importing = None
    back, game.import_back = game.import_back, None
    if back is not None:   # (17b)
        toast.show("Import cancelled.")
        back()
        return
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
pick_new = Button("Make one", font, (0, 0), lambda: ask_new_character())   # (19g.1: a vessel, or a look you have)
pick_edit = Button("Edit", font, (0, 0), lambda: open_editor(selected_character()))
pick_delete = Button("Delete", font, (0, 0), delete_selected_character)
pick_menu.add(Label("Choose a character", font, padding=4))
pick_menu.add(pick_for)
pick_menu.add(character_list, space_before=4)
pick_menu.add(character_details)
pick_back = Button("Back", font, (0, 0), go_back)
pick_rules_button = Button("Rules", font, (0, 0), show_pick_rules)
pick_import = Button("Import", font, (0, 0), import_character_with_dialog)
pick_export = Button("Export", font, (0, 0), export_selected_character)
pick_tabs = list_tabs(small_font, "character", [pick_edit, pick_delete], [pick_new, pick_import], [pick_export], width=820,   # (19.5)
                      words={"This": "Change or remove the picked one"})
pick_menu.add(pick_tabs)
character_list.button = pick_play
pick_bottom = Row([pick_play, pick_back], spacing=60)
pick_menu.add(pick_bottom)

edit_title = Label("New character", font)
name_field = TextField(font, 580, MAX_NAME, placeholder="Name",
                       on_enter=lambda: bio_field.focus())
bio_field = TextField(small_font, 580, MAX_BIO, lines=3,
                      placeholder="A few words about them (optional)", on_enter=finish_edit)
look_button = Button("Look: Default", font, (0, 0), lambda: open_look_gallery(), padding=5)
voice_button = Button("Voice: Default", font, (0, 0), lambda: open_voice_list(), padding=5)
portraits_button = Button("Portraits: none", font, (0, 0), lambda: open_portraits(), padding=5)
soul_button = Button("SOUL: Red", font, (0, 0), lambda: open_soul(), padding=5)   # (19a)
look_preview = SpritePreview(size=(190, 362), zoom=6)   # (19.5: bigger, and always there)
edit_error = TextBlock(small_font, 820, lines=1, align="center")
spells_button = Button("Old spells: none", small_font, (0, 0), lambda: open_spells())   # (19f.1: in kind_menu)
kind_button = Button("Human", font, (0, 0), lambda: open_kind(), padding=5)   # (19f.1)
attacks_button = Button("Attacks: none", font, (0, 0), lambda: open_attacks(), padding=5)


def about(words):
    """The grey line under a button, saying what it's for."""
    return Label(words, small_font, color=GREY, padding=4)


edit_tabs = Tabs(small_font, 620, [   # (19.5: the character at the left, what you change at the right)
    ("Who they are", None, Column([about("Name"), name_field, about("Bio"), bio_field, kind_button,
                                     about("Human or monster: it decides what they can do in battles")], spacing=4)),
    ("Look", None, Column([look_button, about("What they wear, and every way they stand and move"),
                           voice_button, about("The sound of their words when they talk"),
                           portraits_button, about("Their face beside what they say")], spacing=6)),
    ("Battle", None, Column([soul_button, about("Its colour, and the ability that comes with it"),
                             attacks_button, about("What they use in battles between players (FIGHT)")], spacing=6))])
edit_menu.add(edit_title)
edit_menu.add(Row([look_preview, edit_tabs], spacing=24))
edit_menu.add(edit_error)
edit_menu.add(Row([Button("Save", font, (0, 0), finish_edit), Button("Cancel", font, (0, 0), go_back)], spacing=60))
spell_list = ListBox(font, small_font, 820, rows=4, on_select=toggle_spell, toggles=True)
spell_note = TextBlock(small_font, 820, lines=1, align="center")
spell_menu.add(Label("Old spells", font))
spell_menu.add(Label("Only for worlds and servers that let players use them. They're in MAGIC, and cost TP.", small_font,
                     color=GREY))
spell_menu.add(spell_list)
spell_menu.add(spell_note)
spell_menu.add(Button("Done", font, (0, 0), lambda: spells_done()))
kind_pick = Cycle("They are", font, list(KINDS), "human", set_kind, {"human": "a Human", "monster": "a Monster"})   # (19f.1)
_element_names = {**ELEMENT_NAMES, "light": "Light (Holy)"}
first_pick = Cycle("First element", small_font, list(ELEMENTS), "dark", lambda value: set_element(0, value), _element_names)
second_pick = Cycle("Second element", small_font, list(ELEMENTS), "heal", lambda value: set_element(1, value),
                    _element_names)
kind_words = TextBlock(small_font, 820, lines=8)
kind_menu.add(Label("Human or monster", font))
kind_menu.add(Label("It decides what they can do in battles. It can be changed any time.", small_font, color=GREY))
kind_menu.add(kind_pick)
kind_menu.add(Row([first_pick, second_pick], spacing=40))
kind_menu.add(kind_words)
kind_menu.add(Row([Button("Done", font, (0, 0), return_to_editor), spells_button,
                   Button("Cancel", font, (0, 0), cancel_kind)], spacing=40))
attack_list = ListBox(font, small_font, 820, rows=4, on_select=toggle_attack, toggles=True)
attack_note = TextBlock(small_font, 820, lines=1, align="center")
attack_menu.add(Label("Attacks", font))
attack_menu.add(Label("What this character attacks with in battles between players (FIGHT).", small_font, color=GREY))
attack_menu.add(attack_list)
attack_menu.add(attack_note)
attack_menu.add(Row([Button("New attack", font, (0, 0), new_attack),
                     Button("Done", font, (0, 0), return_to_editor)], spacing=60))

gallery_for = Label("", small_font, color=GREY, padding=2)
big_preview = SpritePreview(size=(180, 310), zoom=6)
look_grid = LookGrid(font, small_font, on_select=show_gallery_look, on_choose=choose_look)
gallery_details = TextBlock(small_font, 980, lines=2)
choose_look_button = Button("Choose", font, (0, 0), choose_look)
copy_look_button = Button("Copy fingerprint", font, (0, 0),
                          lambda: copy_fingerprint(look_grid.selected_asset, show_gallery_look))
gallery_title = Label("Choose a look", font, padding=4)   # (18c: "Looks" from Create)
gallery_menu.add(gallery_title)
gallery_menu.add(gallery_for)
gallery_menu.add(Row([big_preview, look_grid], spacing=30), space_before=4)
gallery_menu.add(gallery_details)
own_look_button = Button("Make own", font, (0, 0), lambda: make_own(LOOK))
edit_look_button = Button("Edit", font, (0, 0), lambda: edit_selected_look())          # (17c)
export_look_button = Button("Export", font, (0, 0), lambda: export_selected_look())
rename_look_button = Button("Rename", font, (0, 0), lambda: rename_selected("look"))   # (18c)
delete_look_button = Button("Delete", font, (0, 0), lambda: delete_selected("look"))
look_tabs = Tabs(small_font, 1000, [   # (19.5: the same categories, in the same order, on every list)
    ("This look", "Change or remove the picked one", [edit_look_button, own_look_button, rename_look_button, delete_look_button]),
    ("New", "Put a look together from parts, bring in pictures, or draw one",
     [Button("Vessel", font, (0, 0), lambda: new_vessel_look()),   # (19g.1)
      Button("Import", font, (0, 0), lambda: import_look_with_dialog()),
      Button("Draw", font, (0, 0), lambda: draw_new_look())]),   # (18b)
    ("Share", "Save the picked one as a file, or see what others shared",
     [export_look_button, Button("Library", font, (0, 0),   # (18c)
                                 lambda: open_library("look", back=lambda: open_look_gallery()))]),
    ("Files", "Where looks are kept, and the code servers know them by",
     [Button("Folder", font, (0, 0), lambda: open_asset_folder(
         USER_SPRITES_DIR, "a look's .png and .json", show_gallery_look)),
      Button("Refresh", font, (0, 0), refresh_looks), copy_look_button])])
gallery_menu.add(look_tabs)
look_back_button = Button("Back", font, (0, 0), go_back)
look_bottom = Row([choose_look_button, look_back_button], spacing=60)
gallery_menu.add(look_bottom)

voice_for = Label("", small_font, color=GREY)
voice_list = ListBox(font, small_font, 900, rows=3, on_select=show_voice, empty_text="No voices")
voice_details = TextBlock(small_font, 900, lines=2)
choose_voice_button = Button("Choose", font, (0, 0), choose_voice)
play_voice_button = Button("Play", font, (0, 0), play_sample)
copy_voice_button = Button("Copy fingerprint", font, (0, 0),
                           lambda: copy_fingerprint(selected_voice(), show_voice))
voice_title = Label("Choose a voice", font)   # (18c: "Voices" from Create)
voice_menu.add(voice_title)
voice_menu.add(voice_for)
voice_menu.add(voice_list, space_before=4)
voice_menu.add(voice_details)
own_voice_button = Button("Make own", font, (0, 0), lambda: make_own(VOICE))
rename_voice_button = Button("Rename", font, (0, 0), lambda: rename_selected("voice"))   # (18c)
delete_voice_button = Button("Delete", font, (0, 0), lambda: delete_selected("voice"))
export_voice_button = Button("Export", font, (0, 0), lambda: export_selected_voice())
voice_tabs = list_tabs(small_font, "voice", [play_voice_button, own_voice_button, rename_voice_button, delete_voice_button],   # (19.5)
                       [Button("Import", font, (0, 0), lambda: import_voice_with_dialog())],
                       [export_voice_button, Button("Library", font, (0, 0),
                                                    lambda: open_library("voice", back=lambda: open_voice_list()))],
                       [Button("Folder", font, (0, 0), lambda: open_asset_folder(USER_VOICES_DIR, "a .wav or .ogg", show_voice)),
                        Button("Refresh", font, (0, 0), refresh_voices), copy_voice_button],
                       words={"This": "Hear the picked one, or change it", "New": "Bring in a sound: .wav or .ogg",
                              "Files": "Where voices are kept, and the code servers know them by"})
voice_menu.add(voice_tabs)
voice_list.button = choose_voice_button
voice_back_button = Button("Back", font, (0, 0), go_back)
voice_bottom = Row([choose_voice_button, voice_back_button], spacing=60)
voice_menu.add(voice_bottom)

portrait_for = Label("", small_font, color=GREY, padding=2)
portrait_strip = PortraitStrip(small_font, width=900, on_pick=pick_portrait, keys=True)
portrait_big = FacePreview(small_font, (150, 150))
portrait_details = TextBlock(small_font, 900, lines=3, align="center")
portraits_folder_button = Button("Folder", font, (0, 0), open_portraits_folder)
portrait_menu.add(Label("Portraits", font, padding=4))
portrait_menu.add(portrait_for)
portrait_menu.add(portrait_big, space_before=4)
portrait_menu.add(portrait_strip)
portrait_menu.add(portrait_details)
soul_picker = SoulPicker(font, small_font, on_change=lambda value: soul_page_buttons())   # (19a) the character's SOUL
soul_menu.add(Label("SOUL", font))
soul_menu.add(Label("The SOUL's colour: one of the seven (each has its own ability), or a custom one", small_font, color=GREY))
soul_menu.add(soul_picker, space_before=6)
soul_menu.cursor.letters = False   # (19.5: WASD try the SOUL)
build_button = Button("Build its ability", font, (0, 0), lambda: build_ability())   # (19f.2)
my_souls_button = Button("My SOULs", font, (0, 0), lambda: pick_my_soul())
keep_soul_button = Button("Save to My SOULs", font, (0, 0), lambda: save_to_my_souls())
soul_menu.add(Row([build_button, my_souls_button, keep_soul_button], spacing=40))
soul_note = TextBlock(small_font, 820, lines=1, align="center")
soul_menu.add(soul_note)
soul_menu.add(Row([Button("Done", font, (0, 0), lambda: keep_soul()), Button("Cancel", font, (0, 0), go_back)],
                  spacing=40))


def open_soul():
    game.page_built = game.edit_built   # (19f.2)
    show_soul_page(game.edit_soul)


def show_soul_page(colour, note=None):
    """(19f.2) The SOUL page as it is now: this colour, and the ability built for one of your own."""
    soul_picker.ability = game.page_built or builtabilities.clean(builtabilities.STARTER)
    soul_picker.set_value(colour)
    soul_page_buttons()
    soul_note.set_text(*(note or ("", GREY)))
    open_menu(soul_menu)


def soul_page_buttons():
    """An ability can be built for a colour of their own; the seven have theirs."""
    build_button.enabled = keep_soul_button.enabled = soulstates.is_custom(soul_picker.value)


def keep_soul():
    game.edit_soul, game.edit_built = soul_picker.value, game.page_built
    return_to_editor()


def build_ability():
    """The SOUL page's Build its ability: the builder, on this character's."""
    def keep(colour, ability):
        soul_picker.set_value(colour)
        game.page_built = ability
        return "Kept.", True

    def leave():
        game.state = "menu"
        show_soul_page(soul_picker.value, ("Done and then Save keep it.", OK_COLOR) if game.page_built is not before else None)
    before = game.page_built
    close_menu()
    game.state = "souls"
    who = name_field.text.strip() or "Kris"
    look = edit_look_asset()
    game.soul_tester = who, look
    soul_editor.open(soullib.Soul("", soul_picker.value, soul_picker.ability), ask=souls_screen.ask, on_exit=leave,
                     on_save=keep, on_try=try_soul, who=who, save_word="Use it", where=f"{who}'s SOUL")


def pick_my_soul():
    def use(one):
        game.page_built = one.ability
        show_soul_page(one.colour, (f"{one.name}: Done and then Save keep it.", OK_COLOR))
    souls_screen.pick(on_pick=use, on_cancel=lambda: show_soul_page(soul_picker.value))


def save_to_my_souls():
    """This character's SOUL, as one of yours (to give to others, or share)."""
    colour, ability = soul_picker.value, soul_picker.ability
    same: Any = next((s for s in soullib.list_souls() if not s.problem and s.name.lower() == ability["name"].lower()), None)

    def go(soul_id=None):
        try:
            kept = ability if soul_id else dict(ability, name=soullib.free_name(ability["name"]))
            one = soullib.save_soul(colour, kept, soul_id)
        except (soullib.SoulError, OSError) as err:
            soul_note.set_text(f"Couldn't save it: {err}", ERROR_COLOR)
            return
        soul_note.set_text(f"Saved {one.name}: it's in My SOULs and Create > SOULs.", OK_COLOR)
    if same is not None and (same.colour, same.ability) == (colour, ability):
        soul_note.set_text(f"{same.name} is in My SOULs already.", GREY)
    elif same is not None:
        ask(f"You have a SOUL called {same.name} already. Replace it, or keep both?", lambda: go(same.id), go,
            back_to=soul_menu, yes="Replace", no="Keep both", third=("Cancel", lambda: None))
    else:
        go()


# --- Vessels (19g.1): a character put together from parts (vessels.py) ---

def new_with_look():
    open_editor(None)
    open_look_gallery()


def ask_new_character():
    """The character picker's New: a vessel, or a look you have."""
    ask("Make a vessel, put together from parts? Or pick a look that's there already?", start_vessel_steps,
        new_with_look, back_to=pick_menu, yes="Make a vessel", no="Pick a look",
        third=("Cancel", None))


def open_vessel_draft(when_none, on_open):
    """Work on a new vessel that wasn't kept (the window closed): open that one, or start again."""
    found = vessels.find_draft()
    if found is None:
        when_none()
        return
    vessel, name, when = found
    ask(f"You were making {name or 'a vessel'} when the game closed ({time.strftime('%d %b, %H:%M', time.localtime(when))}). "
        "Open that one?", lambda: on_open(vessel, name), lambda: (vessels.drop_draft(), when_none()),
        back_to=gallery_menu if gallery_menu.visible else pick_menu, yes="Open it", no="Start again", third=("Cancel", None))


def start_vessel_steps():
    """A new character's vessel: step by step, with the voice (vesselsteps.py)."""
    open_vessel_draft(_start_vessel_steps, lambda vessel, name: open_vessel_for_character(vessel, name, draft=True))


def _start_vessel_steps():
    def back():
        game.state = "menu"
        audio.play_music("menu")
        open_menu(pick_menu)
    try:
        vessel_steps.open(on_done=vessel_character, on_skip=open_vessel_for_character, on_back=back)
    except SetError as err:
        toast.show(str(err), ERROR_COLOR)
        return
    close_menu()
    game.state = "vesselsteps"
    audio.play_music("vessel")


def vessel_character(vessel, name):
    """A finished vessel for a new character: it's one of your looks now, and the character editor has the rest."""
    game.state = "menu"
    audio.play_music("menu")
    open_editor(None)
    name_field.set_text(name)
    game.edit_kind = vessels.kind_of(vessel)
    try:
        game.edit_look = vessels.save(vessel, name)
    except OSError as err:
        edit_error.set_text(f"Couldn't keep the vessel ({err}).", ERROR_COLOR)
    show_edit_choices()


def open_vessel_for_character(vessel, name, draft=False):
    """The one screen, for a new character (Skip, or work that wasn't kept)."""
    audio.play_music("menu")

    def keep(made, new_name):
        game.vessel_made = made, new_name
        return "Kept.", True

    def leave():
        made, game.vessel_made = game.vessel_made, None
        if made is not None:
            vessel_character(*made)
        else:
            game.state = "menu"
            open_menu(pick_menu)
    game.vessel_made = None
    show_vessel_maker(vessel, name, on_save=keep, on_exit=leave, save_word="Use it", where="A new character", new=True, draft=draft)


def show_vessel_maker(vessel, name, look=None, **how):
    try:
        vessel_maker.open(vessel, name, ask=vessel_ask, **how)
    except SetError as err:
        toast.show(str(err), ERROR_COLOR)
        return
    vessel_maker.look = look
    close_menu()
    game.state = "vessel"


def vessel_ask(question, choices):
    """The maker's questions: two answers and Cancel."""
    (yes, on_yes), (no, on_no), third = choices
    ask(question, on_yes, on_no, back_to=False, yes=yes, no=no, third=third)


def new_vessel_look():
    """The gallery's Vessel: a new one, on the one screen."""
    open_vessel_draft(lambda: open_vessel_look(vessels.new(), ""),
                      lambda vessel, name: open_vessel_look(vessel, name, draft=True))


def edit_vessel(asset):
    """The gallery's Edit, on a look that was made from parts."""
    look_id, vessel, found = asset.path.stem, vessels.vessel_of(asset.path), vessels.find_draft(asset.path.stem)
    gone = vessels.missing(asset.path)   # (19g.2)

    def open_it():
        open_vessel_look(vessel, asset.title, look_id)

    def check():
        if gone:
            ask(f"It's made with parts you don't have: {', '.join(gone)}. Those are left out if you change it now. The "
                "library may have them. Go on?", open_it, back_to=gallery_menu, yes="Go on", no="Cancel")
        elif vessels.drawn_on(asset.path):
            ask(f"You've drawn on {asset.title} since it was made. Changing its parts makes all its pictures again, "
                "without what you drew (its faces stay). Go on?", open_it, back_to=gallery_menu, yes="Go on", no="Cancel")
        else:
            open_it()
    if found is None:
        check()
        return

    def start_again():
        vessels.drop_draft()
        check()
    ask(f"You were changing {asset.title} when the game closed ({time.strftime('%d %b, %H:%M', time.localtime(found[2]))}). "
        "Open that?", lambda: open_vessel_look(found[0], found[1], look_id, draft=True, saved=(vessel, asset.title)),
        start_again, back_to=gallery_menu, yes="Open it", no="Start again", third=("Cancel", None))


def open_vessel_look(vessel, name, look_id=None, draft=False, saved=None):
    """The one screen on a look of yours (None: a new one), from the gallery and back."""
    def keep(made, new_name):
        first = vessel_maker.look is None
        vessel_maker.look = vessels.save(made, new_name, vessel_maker.look)
        vessel_maker.where = f"{vessel_maker.look}.json"
        return (f"Saved {new_name}: it's in your looks." if first else
                f"Saved {new_name}. A character who has it as their own (Make own) keeps the old one until you press Make own again."), False

    def leave():
        game.state = "menu"
        open_look_gallery(select=vessel_maker.look)
    show_vessel_maker(vessel, name, look=look_id, on_save=keep, on_exit=leave, new=look_id is None, draft=draft, saved=saved,
                      where=f"{look_id}.json" if look_id else "Not saved yet")


# --- Create > Vessel parts (19g.2): the list (partsmenu.py) and the editor (partseditor.py) ---

def open_parts(select=None, note=None):
    close_menu()
    parts_screen.open(select=select, note=note)


def open_parts_editor(this_pack, sheet=None):
    """sheet: a filled sheet to read into it at once."""
    def leave(pack_id):
        game.state = "menu"
        parts_screen.open(select=pack_id)
    close_menu()
    game.state = "parts"
    parts_editor.open(this_pack, ask=parts_screen.ask, on_exit=leave, pick_png=pick_png if desktop.dialogs_available() else None,
                      show_folder=desktop.open_folder)
    if sheet is not None:
        parts_editor.read_sheet(sheet)


# --- Create > SOULs (19f.2): the list (soulsmenu.py), the builder (souleditor.py) and Try it ---

def open_souls(select=None, note=None):
    close_menu()
    souls_screen.open(select=select, note=note)


def open_soul_editor(soul, new=False, saved=None, draft=False):
    def keep(colour, ability):
        one = soullib.save_soul(colour, ability, soul_editor.soul_id or None)
        soul_editor.soul_id = one.id
        soul_editor.where = f"{one.id}.json"
        return f"Saved {one.name}.", False

    def leave():
        game.state = "menu"
        souls_screen.open(select=soul_editor.soul_id)
    close_menu()
    game.state = "souls"
    game.soul_tester = "Kris", None
    soul_editor.open(soul, ask=souls_screen.ask, on_exit=leave, on_save=keep, on_try=try_soul,
                     where=f"{soul.id}.json" if soul.id else "Not saved yet", new=new, saved=saved, draft=draft)


def handle_souls_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()   # (a question over the builder: Escape picks its last answer)
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        toast.show("SOULs are imported in Create > SOULs." if not any_submenu_open()
                   else "Answer the question first, then drop the file again.")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        soul_editor.handle_event(evt)


def back_to_soul_editor():
    close_menu()
    game.state = "souls"
    soul_editor.back()


def try_soul(colour, ability):
    """The builder's Try it: a battle with two dummies, the TP bar full every turn."""
    worlds_here, _problems = discover_worlds()
    infos = sorted(worlds_here.values(), key=lambda info: (info.id != "sandbox", info.root.parent != BUILTIN_WORLDS_DIR))
    try:
        if not infos:
            raise WorldError("there's no world to fight in")
        world = World(infos[0])
    except WorldError as err:
        back_to_soul_editor()
        toast.show(f"Can't try it: {err}", ERROR_COLOR)
        return
    who, look = game.soul_tester
    sheet = load_look_file(look.path)[0] if look is not None else load_look("player")[0]
    member = Member(who, 60, 100, 10, 2, sheet=sheet, player=True, lv=1, kind="human")
    member.soul, member.built = colour, ability
    book = world.battles()
    dressed = sorted((e for e in book.enemies.values() if e.sprite), key=lambda e: e.id != "dummy")
    sprite, scale = (dressed[0].sprite, dressed[0].scale) if dressed else (None, 3)   # (the sandbox has a dummy)
    patterns = book.patterns.patterns
    attacks = [EnemyAttack(patterns[name], 1.0) for name in ("rain", "ring", "sweep") if name in patterns] \
        or [EnemyAttack(next(iter(patterns.values())), 1.0)]
    dummies = [EnemyDef(f"dummy{i}", f"Dummy {i}", hp=300, attack=8, defense=2, exp=0, money=0, attacks=attacks, sprite=sprite, scale=scale,
                        check="A dummy to try things on.", flavor=["* The dummies wait for your next idea."]) for i in (1, 2)]
    fight = Fight(BattleDef("test", [d.id for d in dummies]), dummies, [member], items=world.items(), state=world.new_state())
    fight.tp, fight.practice = 100, True
    fight.built_rules = builtabilities.Rules(strong=True)
    battle_music(world, None)
    start_test_fight(world, fight, back_to_soul_editor, souls_screen.ask, False)


def kind_now() -> Any:
    """(19f.1) (human or monster, a monster's elements) right now: what a server keeps for you,
    else your character's."""
    if game.kind_here:
        return game.kind_here
    return clean_kind(getattr(game.character, "kind", None)), clean_elements(getattr(game.character, "elements", None))


def magic_here(rules, book):
    """(19f.1) (whether players' old spells work here, abilities and elements that don't): the
    server's rules first, then the world's."""
    old = rules.old_spells if rules is not None and rules.old_spells is not None else book.settings.old_spells
    return old, frozenset(rules.off if rules is not None else ())


def built_now():
    """(19f.2) The ability of your SOUL right now, when it's a colour of your own: the one a server
    keeps for you with its colour, else your character's (the starter until you build one)."""
    if not soulstates.is_custom(soul_now()) or kind_now()[0] == "monster":
        return None
    own = game.built_here if game.soul_here else getattr(game.character, "built", None)
    return own or builtabilities.clean(builtabilities.STARTER)


def built_rules_here(rules):
    """(19f.2) A server's limits for built abilities (none of them alone)."""
    return rules.built if rules is not None else builtabilities.Rules()


def soul_now():
    """(19a) Your SOUL's colour right now: what a server keeps for you, else your character's.
    (19f.1: a monster's is white.)"""
    if kind_now()[0] == "monster":
        return MONSTER_SOUL
    if game.soul_here:
        return game.soul_here
    return getattr(game.character, "soul", "red") or "red"   # (a room editor's walk-around stand-in has none)


use_set_button = Button("Use a set", font, (0, 0), lambda: open_set_pick())   # (18c)
save_set_button = Button("Save as a set", font, (0, 0), lambda: save_faces_as_set())
into_look_button = Button("Put in the look", font, (0, 0), lambda: faces_into_look())   # (19f.1.5)
portrait_tabs = Tabs(small_font, 900, [   # (19.5)
    ("These faces", "Keep them as a set, for other characters or to draw on, or give them to the look",
     [save_set_button, into_look_button]),
    ("New", "Take the faces of a set (Create > Portraits)", [use_set_button]),
    ("Files", "Where this character's faces are kept", [
        portraits_folder_button,
        Button("Refresh", font, (0, 0), lambda: open_portraits(note=("Portraits reloaded.", OK_COLOR)))])])
portrait_menu.add(portrait_tabs)
portrait_menu.add(Button("Done", font, (0, 0), go_back))

# Replace / Keep both / Cancel, when importing a character you already have
clash_text = TextBlock(small_font, 760, lines=7, align="center")
clash_menu.add(Label("Import a character", font))
clash_menu.add(clash_text)
clash_menu.add(Row([Button("Replace", font, (0, 0), lambda: finish_character_import(game.importing, False)),
                    Button("Keep Both", font, (0, 0), lambda: finish_character_import(game.importing, True)),
                    Button("Cancel", font, (0, 0), cancel_character_import)], spacing=40))

# --- Host and Join (see server.py, netclient.py and online.py) ---


def open_host_menu(note=None):
    unpin_worlds()
    entries = [e for e in list_worlds() if e.info is not None]
    ids = [e.info.id for e in entries] or ["sandbox"]
    names = {e.info.id: e.info.name for e in entries}
    for entry in list_downloads():   # (17a) downloaded copies can be hosted too
        ids.append(f"dl:{entry.hash[:16]}:{entry.info.id}")
        names[ids[-1]] = f"{entry.info.name} (from {entry.server})"
    current = host_world.value if host_world.value in ids else ("sandbox" if "sandbox" in ids else ids[0])
    host_world.set_options(ids, current, names)
    host_name_field.set_text(settings["host_name"] or "My server")
    host_port_field.set_text(str(settings["host_port"]))
    host_lan.set_value(settings["show_on_lan"])
    host_router.set_value(settings["open_router_port"])
    refresh_master()
    show_host_master(note)
    open_menu(host_menu)


def show_host_master(note=None):
    """The Host screen's switch and line about the master server (again once it's found)."""
    has_master = bool(master_text())
    host_public.enabled = has_master
    host_public.set_value(settings["list_publicly"] and has_master)
    if note:
        host_error.set_lines([note])
    elif has_master:
        host_error.set_lines([("Starting gives a join code to pass on to friends.", GREY)])
    elif master_finder.looking and settings["master_mode"] != "off":
        host_error.set_lines([("Finding the master server...", GREY)])
    else:
        host_error.set_lines([(f"{no_master()} Only people on the same network, or with the address, can join.", GREY)])


def toggle_router(value):
    """Opening a port on the router needs a yes to a warning first."""
    if not value:
        set_setting(settings, "open_router_port", False)
        return
    host_router.set_value(False)

    def agreed():
        host_router.set_value(True)
        set_setting(settings, "open_router_port", True)
    ask("Open a port on the router? Anyone online who finds it can try to connect. "
        "It closes when hosting stops.", on_yes=agreed, back_to=host_menu)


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
    if wait_for_master(start_hosting, lambda: host_menu.visible):   # (19e fix 2)
        host_error.set_lines([("Finding the master server, then the server starts...", GREY)])
        return
    try:
        master = master_now()
    except ValueError as err:
        host_error.set_lines([(f"The master server setting isn't an address ({err}).", ERROR_COLOR)])
        return
    set_setting(settings, "host_name", name)
    set_setting(settings, "host_port", port)
    set_setting(settings, "show_on_lan", host_lan.value)
    if master is not None:
        set_setting(settings, "list_publicly", host_public.value)
    world_id = host_choice()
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
            note = note or (f"Can't look for games on this network ({err}).", ERROR_COLOR)
    join_address_field.set_text(settings["join_address"])
    game.lan_shown = None
    game.online_games, game.master_problem, game.listed_at = [], None, -100.0
    game.master_list = None
    refresh_master()
    update_lan_list()
    hint = ("Pick a game, or type an address or join code." if master_text() or master_finder.looking
            else "Pick a game, or type an address.")
    join_status.set_lines([note] if note else [(hint, GREY)])
    open_menu(join_menu)


def update_online_list():
    """Ask the master for its public list now and then while the Join screen is open."""
    refresh_master()   # (19e fix 2: still not found, or found a good while ago)
    try:
        master = master_now()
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
    old: Any = ((game.lan_servers[selected]["address"], game.lan_servers[selected].get("code"))
                if selected is not None and selected < len(game.lan_servers) else None)
    game.lan_servers = servers
    rows = []
    for server in servers:
        world = server.get("world") if isinstance(server.get("world"), dict) else {}
        ok = server.get("protocol") == PROTOCOL
        where = (f"{server['address'][0]}:{server['address'][1]}" if server["address"]
                 else f"online, code {server.get('code')}")
        other = version_differs(server.get("game"))   # (16b.5: yellow; grey if it turns you away)
        turned_away = other and server.get("other_versions") == "turn_away"
        detail = (f"{world.get('name', '?')}  -  {server.get('players', '?')}/{server.get('max', '?')}"
                  f" players  -  {where}") if ok else "A different version that can't connect to this one"
        rows.append((f"{str(server.get('name', '?'))[:40]}  ({shown_version(server.get('game'))})", detail,
                     GREY if not ok or turned_away else YELLOW if other else WHITE))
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
        join_by_code(code)
        return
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
    if wait_for_master(lambda: join_by_code(code), lambda: join_menu.visible):   # (19e fix 2)
        join_status.set_lines([("Finding the master server...", GREY)])
        return
    try:
        master = master_now()
    except ValueError:
        master = None
    if master is None:
        join_status.set_lines([(f"Join codes need a master server. {no_master()}", ERROR_COLOR)])
        return
    set_setting(settings, "join_address", code)
    game.code_master = master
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
    theirs = info.get("game")
    turn_away = info.get("other_versions") or (rules.get("other_versions") if isinstance(rules, dict) else None)
    found = None   # (17a) the copy of its world you have
    if info.get("protocol") != PROTOCOL:
        problem = (f"{name} runs a different version of Linked Reality that can't connect to this one "
                   f"({shown_version(theirs)}; this is {shown_version(GAME_VERSION)}).")
    elif turn_away == "turn_away" and version_differs(theirs):
        problem = (f"{name} only lets in players on {shown_version(theirs)}. "
                   f"This is {shown_version(GAME_VERSION)}.")
    elif info.get("players", 0) >= info.get("max", 1):
        problem = f"{name} is full."
    else:
        problem = None
        unpin_worlds()
        found = find_copy(str(world.get("id")), world.get("hash"))   # (17a: your own, built-in or downloaded)
        if found is not None:
            pin_world(str(world.get("id")), found[0], found[1])
            touch_download(found[0])
        else:
            try:
                open_world(str(world.get("id")))
                what = (f"{name} runs {world.get('name', 'a world')}, but the copy here is different "
                        "from theirs.")
            except WorldError:
                what = f"{name} runs {world.get('name', 'a world')} ({world.get('id')}), which isn't on this PC."
            if not versions_has(theirs, "world_download"):
                problem = (what + " Import it from the Worlds menu: downloading worlds needs "
                           f"{shown_version(FEATURES['world_download'])} or newer on the server.")
            elif info.get("share") is False:
                problem = (what + " The server doesn't share its world: get it from whoever runs it "
                           "and import it from the Worlds menu.")
    if problem:
        join_status.set_lines([(problem, ERROR_COLOR)])
        return

    def go_in():
        if game.finder is not None:
            game.finder.close()
            game.finder = None
        open_picker(world["id"], online={"host": host, "port": port, "code": code, "info": info,
                                         "rules": rules, "hosting": False})
    if found is None:   # (17a: download the server's world first)

        def then():
            start_world_download(info, world, host, port, code, go_in)
    else:
        then = go_in
    if version_differs(theirs):   # (16b.5) asked every time
        join_status.set_lines([])
        ask(f"This server runs {shown_version(theirs)} and this game is {shown_version(GAME_VERSION)}. "
            "Some things may be missing or work differently. Join anyway?",
            on_yes=then, back_to=join_menu, yes="Join anyway", no="Back")
    else:
        then()


def start_world_download(info, world, host, port, code, then):
    """(17a) Fetch the server's world on a connection of its own (downloads.py), asking
    first; then(): go on joining."""
    if game.identity is None:
        game.identity = load_identity()
    hello = {"game": GAME_VERSION, "player": game.identity.public_hex,
             "world": {"id": str(world.get("id")), "hash": world.get("hash")}}
    if code:
        master = game.code_master
        client = NetClient(master[0], master[1], "download", hello, game.identity,
                           dialer=InternetDialer(master, code))
    else:
        client = NetClient(host, port, "download", hello, game.identity)
    server = str(info.get("name", "the server"))[:40]
    game.download = WorldDownload(client, str(world.get("id")), world.get("hash"), server,
                                  str(world.get("name") or world.get("id"))[:60])
    game.download_then = then
    game.download_asked = False
    download_title.set_text(f"{game.download.world_name}")
    open_menu(download_menu)
    show_download()


def show_download():
    """(17a) The download screen, as things stand."""
    fetch = game.download
    server, world = fetch.server_name, fetch.world_name
    state = fetch.state
    lines, buttons = [], [download_back]
    if state == "connecting":
        lines.append((fetch.client.stage or f"Asking {server} about {world}...", GREY))
    elif state == "asking":
        problem = fetch.room_problem()
        if problem:
            lines.append((problem, ERROR_COLOR))
        else:
            lines.append((f"{server} runs {world}, and that copy isn't on this PC. Download it "
                          f"({size_text(fetch.need)}, {download_about(fetch.need, fetch.relayed, fetch.relay_kb)}) and join?", WHITE))
            if fetch.reused:
                lines.append((f"({size_text(fetch.reused)} of it is already on this computer.)", GREY))
            lines.append(("It's kept apart from your own worlds and checked before it's used.", GREY))
            buttons = [download_yes, download_back]
    elif state == "waiting":
        lines.append((f"Waiting to download: {_ordinal(fetch.place)} in line..." if fetch.place
                      else "Starting...", GREY))
        buttons = [download_cancel]
    elif state == "downloading":
        filled = round(fetch.progress * 30)
        lines.append(("[" + "#" * filled + "." * (30 - filled) + f"]  {round(fetch.progress * 100)}%", WHITE))
        lines.append((f"{size_text(fetch.done_bytes)} of {size_text(fetch.need)}"
                      + (f"   ({fetch.time_left()})" if fetch.time_left() else ""), GREY))
        buttons = [download_cancel]
    elif state == "failed":
        lines.append((fetch.error or "The download didn't work.", ERROR_COLOR))
    download_text.set_lines(lines)
    if download_buttons.widgets != buttons:
        download_buttons.widgets = buttons
        download_menu.layout()


def update_download():
    """(17a) Called every frame while a world downloads."""
    fetch = game.download
    before = (fetch.state, fetch.place, round(fetch.progress * 100))
    fetch.poll()
    if fetch.state == "asking" and fetch.need == 0 and not game.download_asked:
        game.download_asked = True   # (everything was already here: put together, nothing to fetch)
        fetch.start()
    if fetch.state == "done":
        then = game.download_then
        game.download = game.download_then = None
        pin_world(fetch.world_id, fetch.root, fetch.server_name)
        print(f"[world] downloaded {fetch.world_name} from {fetch.server_name} to {fetch.root}")
        then()
        return
    if (fetch.state, fetch.place, round(fetch.progress * 100)) != before or fetch.state == "downloading":
        show_download()


def download_yes_pressed():
    game.download_asked = True
    game.download.start()
    show_download()


def leave_download(note=None):
    """(17a) Back or Cancel: what's finished stays, so a later try picks up from there."""
    if game.download is not None:
        game.download.cancel()
    game.download = game.download_then = None
    open_join_menu(note=note)


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


download_title = Label("Downloading a world", font)
download_text = TextBlock(small_font, 740, lines=5, align="center")
download_yes = Button("Download", font, (0, 0), download_yes_pressed)
download_back = Button("Back", font, (0, 0), lambda: leave_download())
download_cancel = Button("Cancel", font, (0, 0), lambda: leave_download(("Download cancelled. What "
                                                                         "arrived is kept for next time.", GREY)))
download_buttons = Row([download_yes, download_back], spacing=60)
download_menu.add(Label("Downloading the server's world", small_font, color=GREY))
download_menu.add(download_title)
download_menu.add(download_text, space_before=6)
download_menu.add(download_buttons, space_before=6)

host_world = Cycle("World", font, ["sandbox"], "sandbox")
host_name_field = TextField(font, 420, 40, placeholder="Server name")
host_port_field = TextField(font, 150, 5, placeholder="7777")
host_lan = Toggle("On my network", font, True, lambda value: None)
host_public = Toggle("List publicly", font, False, lambda value: None)
host_router = Toggle("Open router port", font, False, toggle_router)
SECURITY_NOTE = "Not encrypted yet: don't share passwords or personal info in-game."
host_error = TextBlock(small_font, 640, lines=2, align="center")
host_menu.add(Label("Host a game", font, padding=4))
host_menu.add(Label(SECURITY_NOTE, small_font, color=GREY, padding=4))
host_menu.add(host_world, space_before=4)
host_menu.add(Row([Column([Label("Server name", small_font, color=GREY, padding=4), host_name_field], spacing=2),
                   Column([Label("Port", small_font, color=GREY, padding=4), host_port_field], spacing=2)],
                  spacing=24))
host_menu.add(Label("Who can find it", small_font, color=YELLOW, padding=4), space_before=8)   # (19.5)
host_menu.add(Lines([(host_lan, "Shows it to people on the same network"),
                     (host_public, "Shows it to everyone, in Join a game"),
                     (host_router, "Lets people in by address, from anywhere")], small_font, 760))
host_menu.add(host_error)
host_menu.add(Row([Button("Start", font, (0, 0), start_hosting),
                   Button("Rules", font, (0, 0), edit_host_rules),
                   Button("Back", font, (0, 0), go_back)], spacing=60))

lan_list = ListBox(font, small_font, 760, rows=3, on_select=pick_lan_server,
                   empty_text="Looking for games...")
join_address_field = TextField(font, 560, 120, placeholder="192.168.1.20:7777 or K7Q-2MX",
                               on_enter=join_typed_address)
join_status = TextBlock(small_font, 760, lines=2, align="center")
join_menu.add(Label("Join a game", font, padding=4))
join_menu.add(Label(SECURITY_NOTE, small_font, color=GREY, padding=4))
join_menu.add(Label("Open games", small_font, color=YELLOW, padding=4), space_before=8)   # (19.5)
join_menu.add(lan_list)
join_menu.add(Label("Or a friend's join code or address", small_font, color=YELLOW, padding=4), space_before=8)
join_menu.add(join_address_field)
join_menu.add(join_status)
lan_list.button = Button("Join", font, (0, 0), join_typed_address)
join_menu.add(Row([lan_list.button,
                   Button("Back", font, (0, 0), go_back)], spacing=60))

# Settings menu
# (19e fix 2) The master server: Automatic (its address is looked up online: masterfind.py), an
# address of your own, or off. Automatic's address is never shown: there's nothing to do with it.
master_finder = MasterFinder()
WHY_NOT_FOUND = {"internet": "is the internet on?",   # (19e fix 3)
                 "certificate": "couldn't check GitHub: is this PC's date right?",
                 "file": "GitHub didn't have its address: try again in a bit"}


# (19f.3) A newer version: asked for once, when the game starts (updatenotice.py). Only for
# downloaded copies: one run from the code is updated with Git
update_notice = UpdateNotice()
if getattr(sys, "frozen", False):
    update_notice.start()


def open_update_page():
    if not desktop.open_page(update_notice.url):
        toast.show(f"Couldn't open the browser. The page is {update_notice.url}", ERROR_COLOR)


def update_update_notice():
    """Every frame: the title screen's line and button, once there's a newer version."""
    if update_notice.poll():
        button = Button(f"Version {shown_version(update_notice.version)} is out! Get it", small_font, (0, 0),
                        open_update_page, text_color=(255, 190, 90))
        button.set_center((WINDOW_SIZE[0] - 14 - button.rect.width // 2, WINDOW_SIZE[1] - 60))
        update_notice.button = button   # (20.5a fix 1: on a dark plate, readable over any room)
        main_buttons.append(button)


def own_master():
    """Is it an address you typed? (My own with nothing typed counts as Automatic.)"""
    return settings["master_mode"] == "own" and bool(settings["master_server"].strip())


def master_text():
    """The address in use now, "" for none (or none found yet)."""
    if settings["master_mode"] == "off":
        return ""
    if own_master():
        return settings["master_server"].strip()
    return settings["master_found"].strip() or MASTER_SERVER


def master_now():
    """The same as (host, port), or None. Raises ValueError."""
    return master_address(master_text())


def no_master():
    """Why there's no master server to use, as a sentence."""
    if settings["master_mode"] == "off":
        return "It's switched off in Settings."
    if master_finder.state == "none":
        return "There isn't one at the moment."
    return f"It couldn't be found ({WHY_NOT_FOUND.get(master_finder.why, WHY_NOT_FOUND['internet'])})."


def refresh_master():
    """Look its address up, if it's Automatic and time to."""
    if settings["master_mode"] != "off" and not own_master():
        master_finder.refresh()


def wait_for_master(then, still):
    """For something that needs the master server: True if its address is being looked up and
    none is known yet. then() runs once that's done, if still() says it's still wanted."""
    if settings["master_mode"] == "off" or master_text():
        return False
    refresh_master()
    if not master_finder.looking:
        return False   # (it was just tried: say so)
    game.master_then = (then, still)
    return True


def update_master():
    """Every frame: take in an address that was found, and go on with what waited for it."""
    if not master_finder.poll():
        return
    if master_finder.state == "failed":
        print(f"[master] Couldn't look up the master server's address ({master_finder.problem}).")
    else:
        if master_finder.address != settings["master_found"]:
            game.listed_at = -100.0   # (the Join screen's online games: ask the new one)
        set_setting(settings, "master_found", master_finder.address)
    show_master_setting(field=False)
    waiting, game.master_then = game.master_then, None
    if waiting is not None and waiting[1]():
        waiting[0]()
    elif host_menu.visible and not (host_public.enabled and master_text()):
        show_host_master()   # (it can be used now, or not: say so. Otherwise what's picked there stays)


def show_master_setting(field=True):
    """Settings' box and line for it. field=False: leave what's being typed."""
    mode = settings["master_mode"]
    if field:
        master_field.set_text(settings["master_server"] if mode == "own" else "")
    master_field.placeholder = "OFF" if mode == "off" else "AUTO"
    if mode == "off":
        text = "Off: no join codes, online games or library"
    elif own_master():
        text = "Join codes, online games and the library: the server typed here"
    elif mode == "own":
        text = "Type its address and press Enter. Left empty, it's automatic"
    elif master_finder.looking:
        text = "Join codes, online games and the library: finding the server..."
    elif master_finder.state == "none":
        text = "There's no server for join codes, online games and the library right now"
    elif master_text():
        text = "Join codes, online games and the library: ready"
    else:
        text = f"Couldn't find the server: {WHY_NOT_FOUND.get(master_finder.why, WHY_NOT_FOUND['internet'])}"
    master_note.set_text(text, GREY)


def on_master_mode(mode):
    """The Automatic / My own / Off switch."""
    typed = master_field.text.strip()
    set_setting(settings, "master_mode", mode)
    game.master_then = None
    refresh_master()
    show_master_setting()
    if mode == "own":
        if typed:
            master_field.set_text(typed)   # (typed before switching: it's kept once you press Enter or leave)
        master_field.focus()
    else:
        master_field.blur()


def keep_master_setting():
    """Save the Master server box (on Enter and when leaving Settings): an address in it is
    your own server's; My own with an empty box goes back to Automatic."""
    text, mode = master_field.text.strip(), settings["master_mode"]
    if (text == settings["master_server"] and mode == "own" and text) or (not text and mode != "own"):
        return True
    if text:
        try:
            master_address(text)
        except ValueError as err:
            toast.show(f"Master server: {err}", ERROR_COLOR)
            show_master_setting()
            return False
    set_setting(settings, "master_server", text)
    set_setting(settings, "master_mode", "own" if text else "auto")
    master_mode_pick.set_value(settings["master_mode"])
    refresh_master()
    show_master_setting()
    toast.show(f"Master server set to {text}." if text else "Master server: automatic.")
    return True


fullscreen_toggle = watch(Toggle("Fullscreen", font, settings["fullscreen"], on_fullscreen_toggled), "fullscreen")


def on_colour_numbers_toggled(on):
    """(19d) Damage numbers in the attacker's SOUL colour (white when off)."""
    battlescreen.COLOUR_NUMBERS = on
    set_setting(settings, "colour_numbers", on)


battlescreen.COLOUR_NUMBERS = settings["colour_numbers"]


def on_soul_hints_toggled(on):
    """(19a) The line above the bullet box saying what a SOUL state does."""
    soulstates.SHOW_HINTS = on
    set_setting(settings, "soul_hints", on)


soulstates.SHOW_HINTS = settings["soul_hints"]


def on_animations_toggled(on):
    """(19d fix 1) Menus sliding and fading, the gliding heart, messages, screen fades, text
    boxes growing, a battle's boxes sliding: off, they all just appear (for anyone sensitive
    to motion). A battle's hit flashes, shakes and numbers stay."""
    ui.ANIMATIONS = on
    set_setting(settings, "animations", on)


ui.ANIMATIONS = settings["animations"]
master_field = TextField(font, 400, 120, placeholder="AUTO", on_enter=keep_master_setting)
master_mode_pick = watch(Cycle("Master server", font, ["auto", "own", "off"], settings["master_mode"], on_master_mode,
                               {"auto": "Automatic", "own": "My own", "off": "Off"}), "master_mode")   # (19e fix 2)
master_note = TextBlock(small_font, 760, lines=1, align="center")
data_where = TextBlock(small_font, 760, lines=2, align="center")   # (18a fix 1) where it's kept, and an older version's
data_words = TextBlock(small_font, 760, lines=2, align="center")
data_note = TextBlock(small_font, 760, lines=3, align="center")
data_bring_button = Button("Bring in an older version's data", font, (0, 0), lambda: bring_data_with_dialog())
SETTINGS_WIDTH = 860   # the rows inside the box
settings_tabs = Tabs(small_font, 920, [   # (19.5)
    ("Sound", None, Column([
        volume_slider("Master", "master", release_sound="click", width=560),
        volume_slider("Music", "music", width=560),
        volume_slider("Sound FX", "sfx", release_sound="click", width=560),
        watch(Toggle("Mute", font, settings["muted"], on_mute_toggled), "muted")], spacing=14)),
    ("Screen", None, Lines([
        (fullscreen_toggle, "The whole screen, or a window"),
        (watch(Toggle("Animations", font, settings["animations"], on_animations_toggled), "animations"),   # (19d fix 1)
         "Menus sliding in, screens fading, the gliding heart")], small_font, SETTINGS_WIDTH, spacing=6)),
    ("Game", None, Lines([
        (watch(Toggle("SOUL hints", font, settings["soul_hints"], on_soul_hints_toggled), "soul_hints"),
         "In battles, a line saying what the SOUL's state does"),
        (watch(Toggle("Coloured numbers", font, settings["colour_numbers"], on_colour_numbers_toggled), "colour_numbers"),
         "Damage in the SOUL colour of whoever hit")], small_font, SETTINGS_WIDTH, spacing=6)),
    ("Chat", None, Lines([
        (watch(Toggle("IC as boxes", font, settings["chat_boxes"], lambda on: set_setting(settings, "chat_boxes", on)),
               "chat_boxes"), "Every IC line as a Deltarune box, not a bubble"),
        (watch(Toggle("Save chat logs", font, settings["chat_logs"], on_chat_logs_toggled), "chat_logs"),
         "A copy of chat in UserData/chatlogs"),
        (watch(Toggle("Word filter", font, settings["word_filter"], on_word_filter_toggled), "word_filter"),
         "Words on the list show as **** (only on this PC)"),
        (Button("Edit list", font, (0, 0), edit_word_list), "The words it hides"),
        (watch(Cycle("Trade requests", font, ["everyone", "nobody"], settings["trade_requests"],
                     lambda value: set_setting(settings, "trade_requests", value),
                     {"everyone": "Everyone", "nobody": "Nobody"}), "trade_requests"),   # (16e)
         "Who may send trade requests"),
        (watch(Cycle("Party invites", font, ["everyone", "nobody"], settings["party_invites"],
                     lambda value: set_setting(settings, "party_invites", value),
                     {"everyone": "Everyone", "nobody": "Nobody"}), "party_invites"),   # (20a)
         "Who may invite to a party"),
        (watch(Cycle("Serious fights", font, ["everyone", "nobody"], settings["fight_requests"],
                     lambda value: set_setting(settings, "fight_requests", value),
                     {"everyone": "Everyone", "nobody": "Nobody"}), "fight_requests"),   # (20.5a)
         "Who may ask for a serious fight"),
        (watch(Toggle("Companions help", font, settings["fight_crew"], lambda on: set_setting(settings, "fight_crew", on)),
               "fight_crew"), "When somebody attacks, in a marked room")], small_font, SETTINGS_WIDTH, spacing=6)),
    ("Online", None, Column([Row([master_mode_pick, master_field], spacing=24), master_note,   # (19e fix 2)
                             Button("Copy my player ID", font, (0, 0), copy_player_id),
                             Label("Server owners need it to make someone staff", small_font, color=GREY, padding=0)], spacing=8)),
    ("Your data", "Characters, saves, worlds, settings and the player ID", Column([
        data_where, data_words, Button("Open the folder", font, (0, 0), lambda: desktop.open_folder(paths.USER_DIR)),
        data_bring_button, data_note], spacing=4))])
settings_menu.add(Label("Settings", font))
settings_menu.add(settings_tabs)
refresh_master()   # (looks the address up in the background, if it's Automatic)
show_master_setting()
settings_menu.add(Button("Back", font, center=(0, 0), callback=go_back))


def data_tab_open():
    """(19.5) Settings > Your data shows."""
    return settings_menu.visible and settings_tabs.name == "Your data"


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
pause_code_button = Button("Copy join code", font, center=(0, 0), callback=lambda: copy_join_code())   # (19e fix 2; there while there's a code)
pause_edit_button = Button("Edit this room", font, center=(0, 0), callback=lambda: ask_to_edit_room())   # (16c.5)
pause_menu.add(pause_edit_button)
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
    if evt.type == pygame.DROPFILE and enemy_screen.visible:   # an enemy's .zip or .json
        enemy_screen.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and battle_list.visible:   # a battle's .zip or .json
        battle_list.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and transition_list.visible:   # (19c) a transition's .zip or .json
        transition_list.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and room_list.visible:   # (18a: a room template's .zip)
        room_list.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and map_list.visible:   # (18a: anything, as the one Import takes it)
        import_anything(evt.file)
        return
    if evt.type == pygame.DROPFILE and (item_list.visible or shop_list.visible):   # (items aren't; 17b: shops are)
        (item_list if item_list.visible else shop_list).drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and companion_list.visible:   # (20c)
        companion_list.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and souls_screen.visible:   # (19f.2) a SOUL's .json or .zip
        souls_screen.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and parts_screen.visible:   # (19g.2) a pack's .zip, or a sheet
        parts_screen.drop(evt.file)
        return
    if evt.type == pygame.DROPFILE and portrait_sets_menu.visible:   # (18c) faces: a new set
        new_set_from(evt.file)
        return
    if evt.type == pygame.DROPFILE and voice_menu.visible and Path(evt.file).suffix.lower() in (".wav", ".ogg"):
        import_voice_file(evt.file)
        return
    if evt.type == pygame.DROPFILE and pick_menu.visible:   # a character's .zip
        import_character_from(evt.file)
        return
    if evt.type == pygame.DROPFILE and data_tab_open():   # (18a fix 1) an older version's folder
        ask_bring_data(evt.file)
        return
    if evt.type == pygame.DROPFILE:  # (17b) anything dragged onto the window: the one Import
        if confirm_menu.visible or clash_menu.visible or import_where.visible or world_name_menu.visible:
            toast.show("Answer the question first, then drop the file again.")
            return
        import_anything(evt.file)
        return

    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        if (evt.type == pygame.MOUSEBUTTONDOWN and evt.button == 1
                and DEV_TRIGGER.collidepoint(evt.pos)):
            count_dev_click()
            return
        if title_cursor.key(evt):   # (19.5)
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
    if game.enemy_flow:   # (16a: from the enemy editor's Edit or New pattern: back there)
        added = game.enemy_flow == "new"
        game.enemy_flow = None
        back_to_enemy_editor(pattern_id, added)
        return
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


# --- Create (16a): the hub, the enemy list (enemymenu.py) and the enemy editor (enemyeditor.py) ---

def open_create():
    unpin_worlds()   # (17a)
    close_menu()
    game.manage = None
    create_hub.open()


# --- (18c) Create > Looks, Voices and Portraits; the library ---

def open_create_looks():
    game.editing, game.manage = None, "looks"
    open_look_gallery()


def open_create_voices():
    game.editing, game.manage = None, "voices"
    open_voice_list()


def handle_screen_event(evt, view):
    """The library or the sprite maker on a face: a question over it gets the events."""
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        elif hasattr(view, "drop"):
            view.drop(evt.file)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        view.handle_event(evt)


def screen_ask(question, choices):
    """A question over the library or the sprite maker: two answers (the first, then the last)."""
    (yes, on_yes), (no, on_no) = choices[0], choices[-1]
    ask(question, on_yes, on_no, back_to=False, yes=yes, no=no)


def open_library(tab="look", only=None, place=None, back=None):
    here = _screen_key(), [m for m in submenus if m.visible]
    if wait_for_master(lambda: open_library(tab, only, place, back),   # (19e fix 2)
                       lambda: here == (_screen_key(), [m for m in submenus if m.visible])):
        toast.show("Finding the master server, then the library opens...")
        return
    try:
        master = master_now()
    except ValueError as err:
        toast.show(f"Master server: {err}", ERROR_COLOR)
        return
    if master is None:
        toast.show(f"The library is on a master server. {no_master()}", ERROR_COLOR)
        return
    if game.identity is None:
        game.identity = load_identity()
    game.library_from = (game.state, back, place)
    close_menu()
    library_screen.open(master, game.identity, settings["library_name"], on_get=library_got, on_close=leave_library,
                        ask=screen_ask, tab=tab, only=only,
                        server_name=settings["master_server"].strip() if own_master() else "the main server",
                        filter_text=live_text, play=lambda path: setattr(game, "sample", [path, 6, 0.0]),
                        set_name=lambda name: set_setting(settings, "library_name", name))
    game.state = "library"


def leave_library():
    state, back, _place = game.library_from or ("menu", None, None)
    game.state = state
    if back is not None:
        back()
    elif state == "menu":
        open_create()


def library_got(path, item, server):
    """Something got from the library: brought in the way Import does."""
    kind, name = item["kind"], item["name"]
    place: Any
    try:
        if kind == "look":
            pending = prepare_look_import(path)

            def go(replace):
                look_id = install_look(pending, replace)
                got_done("look", USER_SPRITES_DIR / f"{look_id}.json", item, server,
                         f"the look {name}: it's in your looks (the Look gallery).")
            if pending.taken:
                ask(f"You already have a look called {pending.look_id}. Replace it, or keep both?",
                    lambda: go(True), lambda: go(False), back_to=False, yes="Replace", no="Keep both",
                    third=("Cancel", None))
                return
            go(False)
        elif kind == "voice":
            got_done("voice", libitems.install_voice(path), item, server, f"the voice {name}: it's in your voices.")
        elif kind == "portraits":
            one = portraitsets.install_set(path)
            got_done("portraits", one.folder, item, server, f"the portrait set {name}: it's in Create > Portraits.")
        elif kind == "soul":   # (19f.2) your own copy; who made it first stays with it
            author = item["author"]
            whose = item.get("made_by") or f"{author['name']} #{author['code']}"   # (19f.3: whoever made it)
            one = soullib.install_soul(path, credit="" if item.get("mine") and not item.get("made_by") else whose)
            got_done("soul", one.id, item, server, f"the SOUL {one.name}: it's in Create > SOULs, and any character's "
                     "SOUL page can use it.")
        elif kind == "parts":   # (19g.2) in place of an older version of the same pack
            author = item["author"]
            pending = vesselpacks.prepare_import(path, theirs=not item.get("mine") or bool(item.get("made_by")),
                                                 credit=item.get("made_by") or author["name"])

            def got(each):
                got_done("parts", each.folder, item, server, f"the vessel parts {each.name}: they're in the vessel maker, and in "
                         "Create > Vessel parts.")
            parts_screen.bring_in(pending, got)
        elif kind == "stamp":
            stamp = stamplib.import_stamp(path)
            got_done("stamp", stamp.folder, item, server, f"the stamp {name}: it's on the Stamps tab of any room's Tiles.")
            if game.library_from and game.library_from[0] == "rooms":
                room_editor.load_stamps()
        elif kind == "companion":   # (20c) yours, or a world's
            place = game.library_from[2] if game.library_from else None
            if place is not None and not place.read_only and place in companionlib.writable_places():
                library_into(kind, path, item, server, place)
                return

            def picked_home(chosen):
                close_menu()
                library_into(kind, path, item, server, chosen)
            import_where.ask(importer_found(kind, name), companionlib.writable_places(), settings["last_import_world"],
                             on_pick=picked_home, on_cancel=close_menu)
        elif kind in ("tileset", "room", "pattern", "transition"):
            place = game.library_from[2] if game.library_from else None
            if place is not None and not place.read_only and kind != "pattern":
                library_into(kind, path, item, server, place)
                return
            places = [p for p in patternlib.places() if not p.read_only and (p.is_world or kind == "pattern")]
            if not places:
                library_screen.tell("Make a world of your own first (Worlds > Duplicate makes one).", ERROR_COLOR)
                return

            def picked_place(chosen):
                close_menu()
                library_into(kind, path, item, server, chosen)
            import_where.ask(importer_found(kind, name), places, settings["last_import_world"], on_pick=picked_place,
                             on_cancel=close_menu)
    except (LookShareError, maplib.MapError, shared_library.LibraryError, portraitsets.PortraitError, soullib.SoulError,
            vesselpacks.PackError, OSError, zipfile.BadZipFile) as err:
        library_screen.tell(f"Couldn't bring it in: {err}", ERROR_COLOR)


def importer_found(kind, name):
    from importer import Found
    return Found(kind, name)


def library_into(kind, path, item, server, place):
    set_setting(settings, "last_import_world", place.key)
    try:
        if kind == "pattern":   # (19a) a pattern: yours, or one of your worlds'
            pattern_id = patternlib.prepare_pattern_import(path, place).commit(keep_both=True)
            got_done("pattern", (place.key, pattern_id), item, server,
                     f"the pattern {item['name']} into {place.name if place.is_world else 'your patterns'}"
                     f" ({pattern_id}): Create > Patterns has it.")
            return
        if kind == "companion":   # (20c)
            companion_id = companionlib.prepare_companion_import(path, place).commit(keep_both=True)
            got_done("companion", (place.key, companion_id), item, server, f"the companion {item['name']}" + (
                ": it's in Create > Companions (Yours), and C > PARTY brings it along." if companionlib.is_yours(place) else
                f" into {place.name} ({companion_id}): Create > Companions has it."))
            return
        if kind == "transition":   # (19c) into one of your worlds
            target = transitionlib.find_place(place.key)
            if target is None or target.read_only:
                raise OSError("that world can't be changed")
            transition_id = transitionlib.prepare_transition_import(path, target).commit(keep_both=True)
            got_done("transition", (place.key, transition_id), item, server,
                     f"the transition {item['name']} into {place.name} ({transition_id}): Create > Transitions has it.")
            return
        if kind == "tileset":
            key = maplib.import_tileset(place.world_root, path)
            got_done("tileset", (place.key, key), item, server, f"the tileset {item['name']} into {place.name}.")
            if game.library_from and game.library_from[0] == "rooms":
                room_editor.tileset_added(key, "Got")
        else:
            room_id, note = maplib.import_room(place, path)
            got_done("room", (place.key, room_id), item, server,
                     f"the room {item['name']} into {place.name} as {room_id}." + (f" {note}" if note else ""))
    except (maplib.MapError, patternlib.PatternImportError, transitionlib.TransitionImportError, companionlib.CompanionImportError,
            OSError) as err:
        library_screen.tell(f"Couldn't bring it in: {err}", ERROR_COLOR)


def got_done(kind, ref, item, server, words):
    libitems.remember(libitems.thing_for(kind, ref), item, server)
    library_screen.tell(f"Got {words}", OK_COLOR)
    print(f"[library] Got {item['kind']} {item['name']} ({item['id']}) from {server}")


# Renaming a look, a voice, a portrait set or a face (18c)

rename_title = Label("Rename", font)
rename_field = TextField(font, 600, 40, placeholder="Its name", on_enter=lambda: finish_rename())
rename_note = TextBlock(small_font, 680, lines=2, align="center")
rename_menu.add(rename_title)
rename_menu.add(rename_field)
rename_menu.add(rename_note)
rename_button = Button("Rename", font, (0, 0), lambda: finish_rename())
rename_menu.add(Row([rename_button,
                     Button("Cancel", font, (0, 0), lambda: leave_rename())], spacing=40))


def start_rename(kind, thing, current, title, yes="Rename", hint=""):
    game.renaming = (kind, thing)
    rename_title.set_text(title)
    rename_button.set_text(yes)
    rename_field.set_text(current)
    rename_note.set_lines([(hint, GREY)] if hint else [])
    open_menu(rename_menu)
    rename_field.focus()


def leave_rename():
    kind = game.renaming[0] if game.renaming else None
    game.renaming = None
    if kind == "look":
        open_look_gallery()
    elif kind == "voice":
        open_voice_list()
    else:
        open_portrait_sets()


def finish_rename():
    kind, thing = game.renaming
    text = " ".join(rename_field.text.split())
    if not text:
        rename_note.set_lines([("Give it a name.", ERROR_COLOR)])
        return
    try:
        if kind == "look":   # (its title: the look's name for characters stays the same)
            data = json.loads(thing.path.read_bytes())
            data["name"] = text[:30]
            temp = thing.path.with_name(thing.path.name + ".tmp")
            temp.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
            temp.replace(thing.path)
            game.renaming = None
            open_look_gallery(note=(f"Renamed it {text[:30]}.", OK_COLOR), select=thing.name)
            return
        if kind == "voice":
            new = libitems.safe_stem(text)
            target = thing.path.with_name(new + thing.path.suffix)
            if target.exists() and target != thing.path:
                rename_note.set_lines([(f"You have a voice called {new} already.", ERROR_COLOR)])
                return
            thing.path.rename(target)
            moved = 0
            for character in list_characters()[0]:   # (characters using it follow it)
                if character.voice == thing.name:
                    character.voice = new
                    save_character(character)
                    moved += 1
            game.renaming = None
            open_voice_list(note=(f"Renamed it {new}." + (f" {moved} character(s) using it use it by its new name."
                                                          if moved else ""), OK_COLOR), select=new)
            return
        if kind == "new face":   # (20.5a fix 3)
            if text.endswith("-"):   # (only the form's part)
                rename_note.set_lines([("Give it a name.", ERROR_COLOR)])
                return
            draw_new_face(thing, portraitsets.face_name(text))
            return
        if kind == "set":
            portraitsets.rename_set(thing, text)
        elif kind == "face":
            one, face = thing
            game.face_pick = portraitsets.rename_face(one, face, text)
    except (OSError, ValueError, portraitsets.PortraitError) as err:
        rename_note.set_lines([(str(err), ERROR_COLOR)])
        return
    game.renaming = None
    open_portrait_sets()


def rename_selected(kind):
    if kind == "look":
        asset = selected_own_look()
        if asset is not None:
            start_rename("look", asset, asset.title, "Rename the look")
    else:
        voice = selected_voice()
        if voice is not None and voice.source == "yours":
            start_rename("voice", voice, voice.name, "Rename the voice")


def characters_using(kind, name):
    field = "sprite" if kind == "look" else "voice"
    return [c for c in list_characters()[0] if getattr(c, field) == name]


def delete_selected(kind: Any):
    """(18c) Delete one of your looks or voices, asking first (and saying who uses it)."""
    thing: Any = selected_own_look() if kind == "look" else selected_voice()
    if thing is None or thing.source != "yours":
        return
    users = characters_using(kind, thing.name)
    noun = "look" if kind == "look" else "voice"
    words = f"Delete the {noun} {thing.title}?"
    if users:
        names = ", ".join(c.name for c in users[:3]) + (" and others" if len(users) > 3 else "")
        words += (f" {len(users)} character(s) use it ({names}): they'll go back to the Default {noun}. "
                  "Characters that made it their own keep their copy.")
    back = gallery_menu if kind == "look" else voice_menu

    def go():
        try:
            if kind == "look":
                image = thing.path.with_suffix(".png")
                thing.path.unlink()
                image.unlink(missing_ok=True)
            else:
                thing.path.unlink()
            for character in users:
                if kind == "look":
                    character.sprite = DEFAULT_SPRITE
                else:
                    character.voice = DEFAULT_VOICE
                save_character(character)
        except OSError as err:
            toast.show(f"Couldn't delete it: {err}", ERROR_COLOR)
        if kind == "look":
            open_look_gallery(note=(f"Deleted {thing.title}.", OK_COLOR))
        else:
            open_voice_list(note=(f"Deleted {thing.title}.", OK_COLOR))
    ask(words, go, back_to=back, yes="Delete", no="Cancel")


def import_voice_with_dialog():
    if not desktop.dialogs_available():
        show_voice(note=("Drag a .wav or .ogg onto this window to import it.", GREY))
        return
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:
        pygame.display.toggle_fullscreen()
    try:
        path = desktop.pick_file("Choose a voice (.wav or .ogg)", [("Sounds", "*.wav *.ogg"), ("All files", "*.*")])
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if path is not None:
        import_voice_file(path)


def import_voice_file(path):
    path = Path(path)
    try:
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("it's over 2 MB")
        USER_VOICES_DIR.mkdir(parents=True, exist_ok=True)
        stem = libitems.safe_stem(path.stem)
        final, n = stem, 2
        while any((USER_VOICES_DIR / f"{final}{s}").exists() for s in (".wav", ".ogg")):
            final, n = f"{stem}_{n}", n + 1
        shutil.copyfile(path, USER_VOICES_DIR / f"{final}{path.suffix.lower()}")
    except (OSError, ValueError) as err:
        show_voice(note=(f"Couldn't import it: {err}", ERROR_COLOR))
        return
    open_voice_list(note=(f"Imported the voice {final}.", OK_COLOR), select=final)


def export_selected_voice():
    voice = selected_voice()
    if voice is None or voice.source != "yours":
        return
    try:
        data = libitems.export_bytes(libitems.Thing("voice", voice.path, voice.name))
        target = USER_DIR / "exports" / f"{voice.name} voice.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except (OSError, shared_library.LibraryError) as err:
        show_voice(note=(f"Couldn't export it: {err}", ERROR_COLOR))
        return
    desktop.open_folder(target.parent)
    show_voice(note=(f"Exported to {target.name} (in UserData/exports): send that file to share the voice.", OK_COLOR))


# Create > Portraits: portrait sets of your own (18c)

sets_list = ListBox(font, small_font, 900, rows=2, on_select=lambda i: show_portrait_set(),
                    empty_text="No portrait sets yet. New > Make one takes pictures, or drop a folder of faces here.")
sets_strip = PortraitStrip(small_font, width=900, on_pick=lambda name: pick_set_face(name), keys=False)
sets_details = TextBlock(small_font, 900, lines=2, align="center")
set_buttons = {name: Button(name, font, (0, 0), action) for name, action in (
    ("Make one", lambda: new_set_with_dialog()), ("Rename", lambda: rename_portrait_set()),
    ("Delete", lambda: delete_portrait_set()), ("Export", lambda: export_portrait_set()),
    ("New face", lambda: name_new_face()),   # (20.5a fix 3)
    ("Draw on it", lambda: draw_face()), ("Rename face", lambda: rename_set_face()),
    ("Earlier", lambda: move_set_face(-1)), ("Later", lambda: move_set_face(1)),
    ("Remove face", lambda: remove_set_face()))}
portrait_sets_menu.add(Label("Portraits", font))
portrait_sets_menu.add(Label("Sets of faces (one picture per expression) for any character", small_font, color=GREY))
portrait_sets_menu.add(sets_list, space_before=4)
portrait_sets_menu.add(sets_strip)
portrait_sets_menu.add(sets_details)
sets_tabs = list_tabs(small_font, "set", [set_buttons["Rename"], set_buttons["Delete"]],   # (19.5)
                      [set_buttons["Make one"], set_buttons["New face"]],
                      [set_buttons["Export"], Button("Library", font, (0, 0), lambda: open_library("portraits", back=open_portrait_sets))],
                      extra=[("This face", "What to do with the picked face",
                              [set_buttons[n] for n in ("Draw on it", "Rename face", "Earlier", "Later", "Remove face")])],
                      words={"This": "Rename or remove the picked one",
                             "New": "A set from pictures, or one more face for this set"})
portrait_sets_menu.add(sets_tabs)
portrait_sets_menu.add(Button("Back", font, (0, 0), go_back))
game.portrait_sets = []
game.face_pick = None


def open_portrait_sets(note=None, select=None):
    game.portrait_sets = portraitsets.list_sets()
    rows = [(one.name, f"{one.count} face{'s' if one.count != 1 else ''}", WHITE) for one in game.portrait_sets]
    ids = [one.id for one in game.portrait_sets]
    keep = select or (selected_set().id if selected_set() is not None else None)
    sets_list.set_items(rows, ids.index(keep) if keep in ids else (0 if ids else None))
    show_portrait_set(note)
    if not portrait_sets_menu.visible:   # (19.5)
        start_tab(sets_tabs, bool(rows))
    open_menu(portrait_sets_menu)


def selected_set() -> Any:
    i = sets_list.selected
    return game.portrait_sets[i] if i is not None and i < len(game.portrait_sets) else None


def show_portrait_set(note=None):
    one = selected_set()
    faces: Any = load_portraits(one.folder) if one is not None else None
    if faces is not None and game.face_pick not in faces.names:
        game.face_pick = faces.names[0]
    sets_strip.set_faces(faces, game.face_pick)
    lines = [note] if note else []
    if one is None:
        lines.append(("Make one takes pictures (one .png per expression: neutral.png, happy.png...), or drop "
                      "them here. A character picks a set in the character editor's Portraits.", GREY))
    else:
        picked = f" Picked: {game.face_pick}." if game.face_pick else ""
        lines.append((f"{one.name}: {one.count} faces.{picked} Pick a face to draw on it, rename it or move it.", GREY))
    sets_details.set_lines(lines)
    has_face = faces is not None and game.face_pick is not None
    for name in ("Rename", "Delete", "Export", "New face"):
        set_buttons[name].enabled = one is not None
    for name in ("Draw on it", "Rename face", "Earlier", "Later", "Remove face"):
        set_buttons[name].enabled = has_face


def pick_set_face(name):
    game.face_pick = name
    show_portrait_set()


def new_set_with_dialog():
    if not desktop.dialogs_available():
        show_portrait_set(("Drag a folder of faces (or a .zip, or one .png) onto this window.", GREY))
        return
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:
        pygame.display.toggle_fullscreen()
    try:
        path = desktop.pick_folder("Choose a folder of faces (one .png per expression)")
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if path is not None:
        new_set_from(path)


def new_set_from(path):
    path = Path(path)
    try:
        if path.suffix.lower() == ".zip" and zipfile.is_zipfile(path):
            try:
                found: Any = recognise(path)
            except ImportKindError:
                found = None
            if found is not None and found.kind == "portraits":
                one = portraitsets.install_set(path)
                open_portrait_sets((f"Imported {one.name}.", OK_COLOR), select=one.id)
                return
        one = portraitsets.new_set(path.stem.replace("_", " ").title(), portraitsets.read_pictures(path))
    except (portraitsets.PortraitError, OSError, zipfile.BadZipFile) as err:
        show_portrait_set((str(err), ERROR_COLOR))
        return
    open_portrait_sets((f"Made the set {one.name} ({one.count} faces).", OK_COLOR), select=one.id)


def rename_portrait_set():
    one = selected_set()
    if one is not None:
        start_rename("set", one, one.name, "Rename the set")


def delete_portrait_set():
    one = selected_set()
    if one is None:
        return

    def go():
        portraitsets.delete_set(one)
        open_portrait_sets((f"Deleted {one.name}. Characters that use it keep their own copy.", OK_COLOR))
    ask(f"Delete the portrait set {one.name}? Characters that picked it keep their own copy of the faces.", go,
        back_to=portrait_sets_menu, yes="Delete", no="Cancel")


def export_portrait_set():
    one = selected_set()
    if one is None:
        return
    try:
        target = portraitsets.export_set(one)
    except OSError as err:
        show_portrait_set((f"Couldn't export it: {err}", ERROR_COLOR))
        return
    desktop.open_folder(target.parent)
    show_portrait_set((f"Exported to {target.name} (in UserData/exports).", OK_COLOR))


def rename_set_face():
    one = selected_set()
    if one is not None and game.face_pick:
        start_rename("face", (one, game.face_pick), game.face_pick, "Rename the face (its expression)")


def move_set_face(step):
    one = selected_set()
    if one is not None and game.face_pick in one.faces:
        portraitsets.move_face(one, game.face_pick, step)
        show_portrait_set()


def remove_set_face():
    one = selected_set()
    if one is None or game.face_pick not in one.faces:
        return
    face = game.face_pick

    def go():
        try:
            portraitsets.remove_face(one, face)
        except portraitsets.PortraitError as err:
            open_portrait_sets((str(err), ERROR_COLOR))
            return
        game.face_pick = None
        open_portrait_sets((f"Removed {face}.", OK_COLOR))
    ask(f"Remove the face {face} from {one.name}?", go, back_to=portrait_sets_menu, yes="Remove", no="Cancel")


def back_to_set(one, note=None):
    game.state = "menu"
    open_portrait_sets(note, select=one.id)


def name_new_face():
    """(20.5a fix 3) New face: what it shows first, then the sprite maker with a copy of the picked face. One of a
    look's form (no_hat-happy) offers that form's beginning, so the new one is that form's too."""
    one = selected_set()
    if one is not None:
        picked = str(game.face_pick or "")
        start_rename("new face", one, picked[:picked.rfind("-") + 1], "New face: what does it show? (angry, surprised...)",
                     yes="Draw it", hint=f"It starts as a copy of {picked}." if picked else "")


def draw_new_face(one, name):
    """The name is given: draw it. Raises PortraitError."""
    if name in one.faces:
        raise portraitsets.PortraitError(f"The set has a face called {name} already.")
    if len(one.faces) >= MAX_FACES:
        raise portraitsets.PortraitError(f"A set can have up to {MAX_FACES} faces.")
    game.renaming = None
    open_face_editor(one, game.face_pick if game.face_pick in one.faces else None, name)


def draw_face():
    """Draw on it: the picked face (up to 128 x 128), saved in its place."""
    one = selected_set()
    if one is not None and game.face_pick in one.faces:
        open_face_editor(one, game.face_pick)


def open_face_editor(one, face, new=None):
    """The sprite maker on a set's face. new: the name of a new one that starts as a copy of it (without a face,
    or with one that's too big to draw on: an empty picture)."""
    import pixellib
    from pixeleditor import Frame, Track
    canvas, note = pixellib.Canvas(64, 64), ""
    if face is not None:
        image = pygame.image.load(str(one.folder / f"{face}.png"))
        w, h = image.get_size()
        if max(w, h) <= pixellib.MAX_SIDE:
            canvas = pixellib.Canvas(w, h, (getattr(pygame.image, "tobytes", None) or pygame.image.tostring)(image, "RGBA"))
        else:
            note = (f"{face} is {w}x{h}: faces up to {pixellib.MAX_SIDE}x{pixellib.MAX_SIDE} can be drawn on "
                    "here (bigger ones still work).")
            if new is None:
                back_to_set(one, (note, ERROR_COLOR))
                return
    name: Any = new or face
    game.face_job = one, name
    close_menu()
    error = face_editor.open(f"Drawing a {'new ' if new else ''}face: {name} ({one.name})",
                             [Track("face", name, [Frame.of(canvas, name)])], on_done=face_drawn, ask=screen_ask,
                             kind="face", can_add=False, can_delete=False,
                             pick_png=pick_png if desktop.dialogs_available() else None, on_cancel=lambda: back_to_set(one))
    if error:
        back_to_set(one, (error, ERROR_COLOR))
        return
    game.state = "drawface"
    if note:
        toast.show(note + " This one starts empty.")


def face_drawn(editor):
    import io as _io
    canvas = editor.tracks[0].frames[0].canvas
    image = pygame.image.frombytes(bytes(canvas.data), (canvas.w, canvas.h), "RGBA")
    out = _io.BytesIO()
    pygame.image.save(image, out, "face.png")
    one, name = game.face_job
    try:
        name = portraitsets.save_face(one, name, out.getvalue())
    except (portraitsets.PortraitError, OSError) as err:
        return str(err)
    game.face_pick = name
    back_to_set(one, (f"Saved the face {name}.", OK_COLOR))
    return None


# A character picks a set, or saves their faces as one (18c)

set_pick_list = ListBox(font, small_font, 820, rows=4, on_select=lambda i: None, empty_text="No portrait sets yet.")
set_pick_menu.add(Label("Use a portrait set", font))
set_pick_menu.add(Label("Its faces are copied into the character (replacing theirs)", small_font, color=GREY))
set_pick_menu.add(set_pick_list, space_before=4)
set_pick_list.button = Button("Use it", font, (0, 0), lambda: use_picked_set())
set_pick_menu.add(Row([set_pick_list.button, Button("Cancel", font, (0, 0), go_back)],
                      spacing=40))


def look_face_count():
    """(19f.1.5) How many faces the look being chosen brings."""
    look = edit_look_asset()
    return count_in(look.path) if look is not None and look.usable else 0


def open_set_pick():
    game.portrait_sets = portraitsets.list_sets()
    rows = [(one.name, f"{one.count} faces", WHITE) for one in game.portrait_sets]
    if look_face_count() and load_portraits(game.editing.portraits_dir) is not None:   # (19f.1.5: back to those)
        game.portrait_sets.insert(0, None)
        rows.insert(0, ("The look's own", f"{look_face_count()} faces, the ones that come with the look", WHITE))
    set_pick_list.set_items(rows, 0 if rows else None)
    open_menu(set_pick_menu)


def faces_into_look():
    """(19f.1.5) Portraits > Put in the look: the character's own faces become the look's, so whoever
    wears it has them."""
    character: Any
    character, look = game.editing, edit_look_asset()
    faces: Any = load_portraits(character.portraits_dir) if character else None
    if faces is None or look is None or not look.usable:
        return
    if look.source not in ("yours", "character") or game.edit_own_from is not None:
        open_portraits(note=(f"{look.title} isn't one of your looks. Make it {character.name}'s own first "
                             "(Look > Make own), then put the faces in.", NOTE_COLOR))
        return

    def go():
        try:
            forms = [key for key, _name in load_look_file(look.path)[0].form_names()]
            as_made = vessels.vessel_of(look.path) is not None and not vessels.drawn_on(look.path)
            count = write_faces(look.path, by_form(faces, forms))
            if as_made:   # (20.5a fix 3: only its faces changed, so its parts still can)
                vessels.picture_is_ours(look.path)
            portraitsets.clear_character(character)
        except (OSError, ValueError, pygame.error) as err:
            open_portraits(note=(f"Couldn't put them in: {err}", ERROR_COLOR))
            return
        game.look_cache.clear()
        open_portraits(note=(f"{count} faces are in the look now: they come with it wherever it goes.", OK_COLOR))
    had = count_in(look.path)
    ask(f"Put {character.name}'s {len(faces.names)} faces in the look {look.title}?"
        + (f" They replace the {had} it has." if had else ""), go, back_to=portrait_menu, yes="Put them in", no="Cancel")


def use_picked_set():
    i = set_pick_list.selected
    character = game.editing
    if i is None or character is None or i >= len(game.portrait_sets):
        return
    one = game.portrait_sets[i]

    def go():
        if one is None:   # (19f.1.5: their own faces go, so the look's show)
            try:
                portraitsets.clear_character(character)
            except OSError as err:
                open_portraits(note=(f"Couldn't do that: {err}", ERROR_COLOR))
                return
            open_portraits(note=(f"{character.name} has the look's faces.", OK_COLOR))
            return
        try:
            portraitsets.copy_to_character(one, character)
        except OSError as err:
            open_portraits(note=(f"Couldn't copy it: {err}", ERROR_COLOR))
            return
        game.edit_portrait = one.faces[0] if one.faces else ""
        open_portraits(note=(f"{character.name} now has the faces of {one.name}.", OK_COLOR))
    if load_portraits(character.portraits_dir) is not None:
        ask(f"Replace {character.name}'s faces with {one.name + chr(39) + 's' if one is not None else 'the look' + chr(39) + 's own'}?", go, back_to=set_pick_menu, yes="Replace", no="Cancel")
        return
    go()


def save_faces_as_set():
    faces, look = edit_portraits(), edit_look_asset()
    if faces is None:
        return
    name = game.editing.name if game.editing is not None else look.title if look is not None else "My faces"
    try:
        one = portraitsets.from_faces(faces, name)
    except (portraitsets.PortraitError, OSError) as err:
        open_portraits(note=(str(err), ERROR_COLOR))
        return
    open_portraits(note=(f"Saved these faces as the set {one.name}. Create > Portraits can draw on them and add more.", OK_COLOR))


# --- (17b) The one Import: anything the game makes, told apart by what's inside (importer.py) ---

def import_with_picker():
    """Create > Import: a file dialog for a .zip or .json (a world folder is dragged in, or
    picked in Worlds > Import Folder)."""
    if not desktop.dialogs_available():
        toast.show("Drag the file onto this window to import it.")
        return
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:   # (the dialog can open behind a fullscreen game)
        pygame.display.toggle_fullscreen()
    try:
        path = desktop.pick_file("Choose something to import (.zip, or .json)",
                                 [("Linked Reality", "*.zip *.json"), ("All files", "*.*")])
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if path is not None:
        import_anything(path, back=open_create)


def import_anything(path, back=None):
    """A world goes to your worlds (asking before replacing one), a character to your
    characters; a pattern, enemy, battle or shop asks where first, then opens that list
    there and imports it the way its own Import does. back: where Cancel goes (default:
    the menu that was open, or the title screen)."""
    if back is None:
        was: Any = next((m for m in submenus if m.visible), None)
        back = (lambda: open_menu(was)) if was is not None else close_menu
    try:
        found = recognise(path)
    except ImportKindError as err:
        print(f"[import] {path}: {err}")
        toast.show(str(err), ERROR_COLOR)
        return
    if found.kind == "world":
        if not worlds_menu.visible:
            open_worlds_menu()
        import_world_from(path)
        return
    if found.kind == "character":
        import_character_from(path, back=back)
        return
    if found.kind == "pictures" and sheet_kind(path) is not None:   # (19g.2: vessel parts, drawn on the game's sheet)
        open_parts()
        parts_screen.import_from(path)
        return
    if found.kind == "pictures":   # (17b fix 1)
        open_look_importer(path, back=back)
        return
    if found.kind == "look":   # (17c: a finished look, shared)
        import_look_file(path, back=back)
        return
    if found.kind in ("voice", "portraits"):   # (18c: yours, for any character)
        try:
            if found.kind == "voice":
                target = libitems.install_voice(path)
                toast.show(f"Imported the voice {target.stem}: it's in Create > Voices and the character editor.", OK_COLOR)
            else:
                one = portraitsets.install_set(path)
                toast.show(f"Imported the portrait set {one.name}: it's in Create > Portraits.", OK_COLOR)
        except (shared_library.LibraryError, portraitsets.PortraitError, OSError, zipfile.BadZipFile) as err:
            toast.show(f"Import failed: {err}", ERROR_COLOR)
        return
    if found.kind == "soul":   # (19f.2: yours, for any character)
        try:
            one = soullib.install_soul(path)
        except (soullib.SoulError, OSError) as err:
            toast.show(f"Import failed: {err}", ERROR_COLOR)
            return
        toast.show(f"Imported the SOUL {one.name}: it's in Create > SOULs, and any character's SOUL page can use it.", OK_COLOR)
        return
    if found.kind == "parts":   # (19g.2: into the vessel maker)
        open_parts()
        parts_screen.import_from(path)
        return
    if found.kind == "stamp":   # (18a: stamps are yours, for any map)
        try:
            stamp = stamplib.import_stamp(path)
        except (maplib.MapError, OSError) as err:
            toast.show(f"Import failed: {err}", ERROR_COLOR)
            return
        toast.show(f"Imported the stamp {stamp.name}: it's on the Stamps tab of a room's Tiles (Create > Maps).",
                   OK_COLOR)
        return
    places = companionlib.writable_places() if found.kind == "companion" else \
        [p for p in patternlib.places() if not p.read_only and (p.is_world or found.kind == "pattern")]
    close_menu()
    import_where.ask(found, places, settings["last_import_world"],
                     on_pick=lambda place: import_into(found.kind, path, place), on_cancel=back)


# (17b fix 1) A character's look from pictures: a sheet (.png), or a .zip or folder of PNGs

def import_look_with_dialog():
    """The gallery's Import: a picture or .zip from a file dialog, or a folder."""
    if not desktop.dialogs_available():
        show_gallery_look(note=("File dialogs aren't available on this computer. Drag a .png, a .zip of "
                                "pictures or a folder of them onto this window instead.", ERROR_COLOR))
        return
    ask("Make a look from a picture (a sheet, or a .zip of pictures), or from a folder of pictures?",
        lambda: pick_look_source("file"), lambda: pick_look_source("folder"), back_to=gallery_menu,
        yes="Picture or .zip", no="Folder", third=("Cancel", None))


def pick_look_source(kind):
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:   # the dialog can open behind a fullscreen game
        pygame.display.toggle_fullscreen()
    try:
        if kind == "folder":
            path = desktop.pick_folder("Choose a folder of pictures (PNGs)")
        else:
            path = desktop.pick_file("Choose a sprite sheet (.png) or a .zip of pictures",
                                     [("Pictures", "*.png *.zip"), ("All files", "*.*")])
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if path is not None:
        import_anything(path, back=lambda: open_menu(gallery_menu))


def open_look_importer(path, back=None, edit=False, editing=None):
    """Open the look importer on a .png, or on a sheet lined up from a .zip or folder of
    PNGs, or (edit: 17c) on one of your looks (path: its .json). Made from the gallery or
    the character editor, the look is then selected in the gallery; from anywhere else,
    `back` is shown again with a note."""
    path = Path(path)
    sheet = frame = preset = battle_grid = faces = None
    notes = []
    if not edit and (path.is_dir() or path.suffix.lower() == ".zip"):
        try:
            pictures, notes = read_pictures(path)
            pictures, faces = take_faces(pictures)   # (19f.1.5: face_happy.png is one of its own faces)
            composed = compose(pictures)
        except LookImportError as err:
            print(f"[looks] {path}: {err}")
            toast.show(str(err), ERROR_COLOR)
            return
        sheet, frame, battle_grid = composed.sheet, composed.frame, composed.battle_grid
        preset = preset_from_names(composed)
        notes = preset.get("notes", []) + notes   # (17c fix 1: DELTARUNE's names, what was left out)
        faces = form_faces(faces, preset.get("forms", []))
        if faces:
            count = sum(len(f) for f in faces.values())
            notes.insert(0, f"{count} face{'s' if count != 1 else ''} go in the look with it.")
        notes.insert(0, f"{len(pictures)} picture{'s' if len(pictures) != 1 else ''} lined up into one sheet"
                     + (", filled in from their names." if preset["frames"] else "."))
    pick = pick_png if desktop.dialogs_available() else None
    error = look_importer.open(path, on_done=look_import_done, ask=look_ask, sheet=sheet, frame=frame,
                               preset=preset, notes=notes, battle_grid=battle_grid, pick=pick,
                               look=path if edit else None, editing=editing, faces=faces)
    if error:
        print(f"[looks] {path}: {error}")
        toast.show(error, ERROR_COLOR)
        return
    game.look_from_gallery = gallery_menu.visible or edit_menu.visible
    game.look_back = back or close_menu
    close_menu()
    game.state = "lookimport"


def look_ask(question, choices):
    """The importer's questions (two answers: the first, then Cancel)."""
    (yes, on_yes), (no, on_no) = choices[0], choices[-1]
    ask(question, on_yes, on_no, back_to=False, yes=yes, no=no)


def import_look_file(path, back=None):
    """(17c) A finished look someone shared: checked, then into your looks (asking before
    replacing one of yours with the same name)."""
    from_gallery = gallery_menu.visible or edit_menu.visible
    try:
        pending = prepare_look_import(path)
    except (LookShareError, OSError) as err:
        print(f"[looks] {path}: {err}")
        if from_gallery and gallery_menu.visible:
            show_gallery_look(note=(str(err), ERROR_COLOR))
        else:
            toast.show(str(err), ERROR_COLOR)
        return
    back = back or close_menu

    def go(replace):
        try:
            look_id = install_look(pending, replace)
        except OSError as why:
            toast.show(f"Couldn't import it: {why}", ERROR_COLOR)
            return
        print(f"[looks] Imported the look {look_id} into {USER_SPRITES_DIR}")
        note = f"Imported the look {pending.title}." + \
            (f" ({len(pending.warnings)} small problem(s): {pending.warnings[0]})" if pending.warnings else "")
        if from_gallery:
            open_look_gallery(note=(note, OK_COLOR), select=look_id)
        else:
            back()
            toast.show(f"{note} It's in the Look gallery when you make or edit a character.", OK_COLOR)

    if pending.taken:
        gallery_back = gallery_menu if from_gallery else False
        ask(f"You already have a look called {pending.look_id}. Replace it, or keep both?",
            lambda: go(True), lambda: go(False), back_to=gallery_back, yes="Replace", no="Keep both",
            third=("Cancel", None if from_gallery else back))
        return
    go(False)


def selected_own_look() -> Any:
    """(17c) The gallery's look when it's one of yours (in UserData/sprites), else None."""
    asset = look_grid.selected_asset
    return asset if asset is not None and asset.source == "yours" else None


def edit_selected_look():
    asset = selected_own_look()
    if asset is None:
        return
    if vessels.vessel_of(asset.path) is not None:   # (19g.1: made from parts)
        ask(f"Change what {asset.title} is made of, or draw on its pictures?", lambda: edit_vessel(asset),
            lambda: draw_on_look(asset), back_to=gallery_menu, yes="Its parts", no="Draw on it", third=("Cancel", None))
        return
    draw_on_look(asset)


def draw_on_look(asset):
    found = find_look_draft(asset.path.stem, asset.path)   # (18b: a drawing not saved)
    if found is not None:
        draft, when = found

        def start_again():
            drop_look_draft(asset.path.stem)
            begin_drawing(asset)
        ask(f"You were drawing {asset.path.stem} when the game closed ({time.strftime('%d %b, %H:%M', time.localtime(when))}"
            "). Open that drawing?", lambda: open_look_importer(draft, edit=True, editing=asset.path.stem),
            start_again, back_to=gallery_menu, yes="Open it", no="Start again", third=("Cancel", None))
        return
    begin_drawing(asset)


def begin_drawing(asset):
    gone = vessels.missing(asset.path)
    if gone and not vessels.drawn_on(asset.path):   # (19g.2: its pictures are laid out again for drawing, from its parts)
        show_gallery_look(note=(f"It's made with parts you don't have: {', '.join(gone)}. Get them first to draw on it.", ERROR_COLOR))
        return
    try:
        path = vessels.for_drawing(asset.path)   # (19g.1: a vessel's pictures, laid out for drawing on)
    except OSError as err:
        show_gallery_look(note=(f"Couldn't open it for drawing: {err}", ERROR_COLOR))
        return
    open_look_importer(path, edit=True, editing=asset.path.stem if path != asset.path else None)


def draw_new_look():
    """(18b) Draw a look from nothing: a blank sheet, and the sprite maker on walking down."""
    found = find_look_draft("new")
    if found is not None:
        draft, when = found

        def start_again():
            drop_look_draft("new")
            ask_new_look_size()
        ask(f"You were drawing a look when the game closed ({time.strftime('%d %b, %H:%M', time.localtime(when))}). "
            "Open that drawing?", lambda: open_look_importer(draft, edit=True, editing="new"),
            start_again, back_to=gallery_menu, yes="Open it",
            no="Start again", third=("Cancel", None))
        return
    ask_new_look_size()


def ask_new_look_size():
    ask("Draw a new look: how big is one frame? 20 x 38 is the template's size (like DELTARUNE's Kris); "
        "32 x 48 has room for more detail.", lambda: start_new_look((20, 38)), lambda: start_new_look((32, 48)),
        back_to=gallery_menu, yes="20 x 38", no="32 x 48", third=("Cancel", None))


def start_new_look(size):
    w, h = size
    sheet = pygame.Surface((w * 4, h * 4), pygame.SRCALPHA)   # (room for walking: four frames each way)
    pick = pick_png if desktop.dialogs_available() else None
    error = look_importer.open(Path("My Look.png"), on_done=look_import_done, ask=look_ask, sheet=sheet, frame=size,
                               pick=pick, notes=["Drawn from nothing. Draw fills walking first: Down, then Left, "
                                                 "Right and Up. Then pick Standing, Battle poses or a pose of "
                                                 "your own and Draw again."])
    if error:
        toast.show(error, ERROR_COLOR)
        return
    look_importer.half = look_importer.doubled = False   # (an empty sheet only looks doubled)
    game.look_from_gallery = gallery_menu.visible or edit_menu.visible
    game.look_back = close_menu
    close_menu()
    game.state = "lookimport"
    look_importer.draw_frames()


def export_selected_look():
    asset = selected_own_look()
    if asset is None:
        return
    try:
        path = export_look(asset.path)
    except (LookShareError, OSError) as err:
        show_gallery_look(note=(f"Couldn't export it: {err}", ERROR_COLOR))
        return
    desktop.open_folder(path.parent)
    show_gallery_look(note=(f"Exported to {path.name} (in UserData/exports): send that file to share the look.",
                            OK_COLOR))


def look_import_done(made):
    game.state = "menu"
    if made is not None:
        print(f"[looks] Made the look {made} in {USER_SPRITES_DIR}")
    big = big_look_note(USER_SPRITES_DIR / f"{made}.json") if made is not None else None   # (17c fix 1)
    if game.look_from_gallery:
        if made is not None and look_importer.editing:   # (17c: Edit)
            note: Any = (f"Saved {made}. A character who has it as their own (Make own) keeps the old one until "
                         "you press Make own again.", OK_COLOR)
        elif made is not None:
            note = (f"Made the look {made}. Choose it to wear it, or Make own to keep it with this character.",
                    OK_COLOR)
        else:
            note = None
        if big and note:
            note = (f"{note[0]} {big}", NOTE_COLOR)
        open_look_gallery(note=note, select=made or (look_importer.editing if look_importer.editing else None))
        return
    game.look_back()
    if made is not None:
        toast.show(f"Made the look {made}: it's in the Look gallery when you make or edit a character."
                   + (f" {big}" if big else ""), NOTE_COLOR if big else OK_COLOR)


def handle_look_import_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()   # (a question over the importer: Escape picks its last answer)
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            look_importer.drop(evt.file)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        look_importer.handle_event(evt)


def import_into(kind, path, place):
    """Open the list for that kind at the place picked, and import the file there."""
    if place.is_world:
        set_setting(settings, "last_import_world", place.key)
    if kind == "tileset":   # (18a: into the map's tilesets; its rooms' Tiles tab has it)
        unpin_worlds()
        try:
            key = maplib.import_tileset(place.world_root, path)
        except (maplib.MapError, OSError) as err:
            open_create()
            toast.show(f"Import failed: {err}", ERROR_COLOR)
            return
        open_maps(select=place.key, note=(f"Imported the tileset into {place.name}: {key}. Its rooms' Tiles tab "
                                          "has it.", OK_COLOR))
        return
    surface = {"pattern": pattern_screen, "enemy": enemy_screen, "battle": battle_list, "shop": shop_list,
               "room": room_list, "transition": transition_list, "companion": companion_list}[kind]
    unpin_worlds()
    close_menu()
    surface.open(place_key=place.key)
    surface.import_from(path)


def open_enemies(select=None, place_key=None):
    close_menu()
    enemy_screen.open(select=select, place_key=place_key)


def pick_png():
    """A PNG from a file dialog (Look > Import a sheet), or None."""
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:   # the dialog can open behind a fullscreen game
        pygame.display.toggle_fullscreen()
    try:
        return desktop.pick_file("Choose a sprite sheet (.png)", [("Images", "*.png"), ("All files", "*.*")])
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()


def open_enemy_editor(place, enemy_id, data, saved=None):
    close_menu()
    game.state = "enemies"
    enemy_editor.pick_png = pick_png if desktop.dialogs_available() else None
    enemy_editor.open(place, enemy_id, data, ask=enemy_screen.ask, on_exit=leave_enemy_editor, saved=saved,
                      parties=test_parties(place), on_fight=fight_enemy, on_pattern=enemy_pattern,
                      play=audio.play_sfx)


def leave_enemy_editor(enemy_id):
    game.state = "menu"
    enemy_screen.open(select=enemy_id, place_key=enemy_editor.place.key)


def back_to_enemy_editor(pattern_id=None, added=False):
    close_menu()
    game.state = "enemies"
    enemy_editor.back(pattern_id, added)


def enemy_pattern(action, pattern_id):
    """The enemy editor's Edit (a world pattern) and New pattern: the pattern editor, then back."""
    place = enemylib.pattern_place(enemy_editor.place)
    game.state = "enemies"   # (the editor is away; menus show over it)
    if action == "edit":
        entry: Any = next((e for e in list_patterns(place) if e.id == pattern_id), None)
        if entry is None or entry.data is None:
            back_to_enemy_editor()
            toast.show(f"The pattern {pattern_id} isn't in this world's patterns/ folder.", ERROR_COLOR)
            return
        game.enemy_flow = "edit"
        open_pattern_editor(place, pattern_id, entry.data)
        return
    game.enemy_flow = "new"

    def cancel():
        game.enemy_flow = None
        back_to_enemy_editor()
    pattern_screen.new_attack(on_cancel=cancel, place_key=place.key)


def handle_enemies_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()   # (a question over the editor: Escape picks its last answer)
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            enemy_editor.drop(evt.file)   # (a PNG: the sheet importer)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        enemy_editor.handle_event(evt)


# Fight it now: a real battle with the enemy as it is in the editor; nothing is saved

def test_parties(place):
    """[(key, label)]: who can fight in Fight it now. A default LV 1 character, then yours
    with their stats in this world (LV 1 if they've never played it)."""
    world_id = place.key.split(":", 1)[1]
    out = [("default", "Default (LV 1)")]
    characters, _problems = list_characters()
    for character in characters:
        try:
            progress: Any = load_progress(character.id, world_id, repair=False)
        except SaveError:
            progress = None
        lv = (progress.state.get("stats") or {}).get("lv", 1) if progress is not None else None
        out.append((character.id, f"{character.name} (LV {lv} here)" if lv else f"{character.name} (LV 1: new here)"))
    return out


def test_member(world, key):
    """(GameState, Member) for Fight it now: a copy, so nothing that happens is kept."""
    characters, _problems = list_characters()
    character: Any = next((c for c in characters if c.id == key), None)
    state = world.new_state()
    name, spells, sheet = "Kris", ["heal_prayer", "rude_buster", "pacify"], load_look("player")[0]
    kind, elements, soul, built = "human", DEFAULT_ELEMENTS, "red", None   # (19f.1; built: 19f.2)
    if character is not None:
        try:
            progress: Any = load_progress(character.id, world.info.id, repair=False)
        except SaveError:
            progress = None
        if progress is not None:
            state = GameState.from_dict(progress.state, world.stat_rules())
        name, spells = character.name, list(character.spells)
        kind, elements = character.kind, character.elements
        soul = MONSTER_SOUL if kind == "monster" else character.soul
        built = character.built or builtabilities.clean(builtabilities.STARTER)
        look = character_look(character)
        if look is not None:
            sheet = load_look_file(look.path)[0]
    state.stats["hp"] = state.stats["max_hp"]
    member = Member(name, state.stats["max_hp"], state.stats["max_hp"], state.stat("at"), state.stat("df"),
                    spells=spells, sheet=sheet, player=True, lv=state.stat("lv"), kind=kind, elements=elements)
    member.soul, member.built = soul, built
    return state, member


def fight_enemy(model, party, invincible):
    place = enemy_editor.place
    try:
        world = World(read_manifest(place.world_root, place.read_only))
    except WorldError as err:
        back_to_enemy_editor()
        toast.show(f"Can't fight it: {err}", ERROR_COLOR)
        return
    book = world.battles()
    enemy_id = enemy_editor.enemy_id or enemylib.slug(model.get("name", ""))
    enemy, problems = book.enemy_from_data(enemy_id, enemylib.clean(model))
    state, member = test_member(world, party)
    fight = Fight(BattleDef("test", [enemy_id]), [enemy], [member], flee=True, items=world.items(), state=state)
    fight.old_spells = book.settings.old_spells   # (19f.1)
    fight.invincible = invincible
    battle_music(world, None, [enemy])   # (its own, else the battle music: 19e fix 1)
    start_test_fight(world, fight, back_to_enemy_editor, enemy_screen.ask, invincible)


def start_test_fight(world, fight, back, asked, invincible, game_over=False, background=None):
    """Fight it now (16a, 16b): a real battle outside a world; back(): to the editor afterwards."""
    close_menu()
    game.state = "testfight"
    game.view = battle_screen
    game.test_back, game.test_ask = back, asked
    battle_screen.soul_fill = fight.party[0].soul or soul_now()   # (19a) your SOUL's colour (19f.1: whoever fights)
    battle_screen.start(fight, world, on_end=end_test_fight, game_over=game_over, rewards=True, background=background)
    toast.show("Test battle: nothing is kept" + (", and you're invincible" if invincible else "") + ". Escape stops it.")


def end_test_fight(outcome, _choice=None):
    battle_screen.active = False
    game.music_before = None
    audio.play_music("menu")
    back, game.test_back = game.test_back, None
    back()
    words = {"won": "You won", "spared": "You spared it", "fled": "You got away", "lost": "You lost",
             "stopped": "Stopped"}.get(outcome, "Over")
    toast.show(f"{words}. Nothing from the test battle was kept.")


def handle_test_fight_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        elif battle_screen.phase not in ("shatter", "gameover"):
            game.test_ask("Stop the test battle?", [("Stop", lambda: end_test_fight("stopped")),
                                                    ("Keep fighting", None)])
        play_sound("click")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        battle_screen.handle_event(evt)


# --- Create > Battles (16b): the list (enemymenu.py) and the battle editor (battleeditor.py) ---

def open_battles(select=None, place_key=None):
    close_menu()
    battle_list.open(select=select, place_key=place_key)


def open_battle_editor(place, battle_id, data, saved=None):
    close_menu()
    game.state = "battles"
    battle_editor.open(place, battle_id, data, ask=battle_list.ask, on_exit=leave_battle_editor, saved=saved,
                       parties=test_parties(place), on_fight=fight_battle,
                       pick_png=pick_png if desktop.dialogs_available() else None)


def leave_battle_editor(battle_id):
    game.state = "menu"
    battle_list.open(select=battle_id, place_key=battle_editor.place.key)


def back_to_battle_editor():
    close_menu()
    game.state = "battles"
    battle_editor.back()


def handle_battles_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            battle_editor.drop(evt.file)   # (a PNG: a background)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        battle_editor.handle_event(evt)


def fight_battle(model, party, invincible):
    """The battle editor's Fight it now: the battle as it is in the editor, with its allies,
    background, music and Game Over setting."""
    place = battle_editor.place
    try:
        world = World(read_manifest(place.world_root, place.read_only))
    except WorldError as err:
        back_to_battle_editor()
        toast.show(f"Can't fight it: {err}", ERROR_COLOR)
        return
    book = world.battles()
    battle_id = battle_editor.battle_id or battlelib.slug(model.get("name", ""))
    fight_def, _problems = book.battle_from_data(battle_id, battlelib.clean(model))
    enemies = [book.enemies[e] for e in (fight_def.enemies if fight_def else []) if e in book.enemies]
    if not enemies:
        back_to_battle_editor()
        toast.show("It has no enemies this world has: pick one first.", ERROR_COLOR)
        return
    state, member = test_member(world, party)
    party_members = [member]
    for ally in fight_def.party:
        sheet = world.sheet(ally.sprite)[0] if ally.sprite else None
        party_members.append(Member(ally.name, ally.hp, ally.hp, ally.at, ally.df, ally.spells, sheet, rogue=ally.rogue,
                                    sprite=ally.sprite))
    fight = Fight(fight_def, enemies, party_members, flee=fight_def.flee, items=world.items(), state=state)
    fight.old_spells = book.settings.old_spells   # (19f.1)
    fight.invincible = invincible
    game_over = fight_def.game_over if fight_def.game_over is not None else book.settings.game_over
    background = battle_scene(world, fight_def, enemies)
    start_test_fight(world, fight, back_to_battle_editor, battle_list.ask, invincible, game_over, background)


# --- (19c) Create > Transitions: the list (transitionmenu.py) and the maker (transitioneditor.py) ---

def open_transitions(select=None, place_key=None, note=None):
    unpin_worlds()
    close_menu()
    transition_list.open(select=select, place_key=place_key, note=note)


def open_transition_editor(place, transition_id, data, saved=None):
    """The maker, its preview showing you as your last character."""
    close_menu()
    game.state = "transitions"
    characters, _problems = list_characters()
    character: Any = next((c for c in characters if c.id == settings["last_character"]), None)
    look: Any = character_look(character) if character is not None else None
    transition_previewer.look = look.path if look is not None else None
    transition_previewer.name = character.name if character is not None else "Kris"
    transition_previewer.soul = character.soul if character is not None else "red"
    transition_previewer.kind = character.kind if character is not None else "human"   # (19f.1)
    transition_previewer.forget()
    transition_editor.open(place, transition_id, data, ask=transition_list.ask, on_exit=leave_transition_editor,
                           saved=saved, pick_png=pick_png if desktop.dialogs_available() else None)


def leave_transition_editor(transition_id):
    game.state = "menu"
    transition_list.open(select=transition_id, place_key=transition_editor.place.key)


def handle_transitions_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            transition_editor.drop(evt.file)   # (a PNG: a picture for its layers)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        transition_editor.handle_event(evt)


# --- Create > Maps (18a) > a map's rooms (16c): the lists (enemymenu.py) and the room editor (roomeditor.py) ---

def open_maps(select=None, note=None):
    unpin_worlds()
    close_menu()
    map_list.open(select=select, note=note)


def open_rooms(select=None, place_key=None, note=None):
    close_menu()
    room_list.open(select=select, place_key=place_key, note=note)


def open_room_editor(place, room_id, data, saved=None):
    close_menu()
    game.state = "rooms"
    try:
        room_editor.open(place, room_id, data, ask=room_list.ask, on_exit=leave_room_editor, saved=saved,
                         parties=test_parties(place), on_walk=walk_room,
                         pick_png=pick_png if desktop.dialogs_available() else None)
    except WorldError as err:
        game.state = "menu"
        room_list.new_room = None
        open_rooms(select=room_id, place_key=place.key, note=(f"Can't open the room: {err}", ERROR_COLOR))
        return
    if room_list.new_room == room_id:   # (18a: a room just made: its Tiles tab first, all of it in view)
        room_editor.show_tiles()
    room_list.new_room = None


def leave_room_editor(room_id):
    game.state = "menu"
    room_list.open(select=room_id, place_key=room_editor.place.key)


def back_to_room_editor():
    close_menu()
    game.state = "rooms" if room_editor.live is None else "liveedit"
    room_editor.back()


def handle_rooms_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            room_editor.drop(evt.file)   # (a PNG: into the sprite library's importer)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        room_editor.handle_event(evt)


def walk_look(key):
    """The look to walk around as: the character's (by key; its file's path), or the default one."""
    characters, _problems = list_characters()
    character = next((c for c in characters if c.id == key), None)
    look: Any = character_look(character) if character is not None else None
    return look.path if look is not None else "player"


def walk_room(layer, party, start):
    """The room editor's Walk around: the room as it is in the editor, offline, as a copy
    of one of your characters (or a new LV 1 one). Nothing is saved; Escape goes back."""
    place, room_id = room_editor.place, room_editor.room_id
    live = room_editor.live
    try:
        world = World(read_manifest(place.world_root, place.read_only))
        if live is None:
            world.placed = {room_id: layer}
            world.maps, world.tileset_data = room_editor.unsaved_map()   # (18a: the tiles as they are in the editor)
        else:   # (16c.5: on a server, the live things as they are in the editor, over the world's own)
            world.live = dict(game.session.live, **{room_id: layer})
            world.shared_look = live.shared_look
            world.text_filter = live_text
        room = world.room(room_id)
    except WorldError as err:
        back_to_room_editor()
        toast.show(f"Can't walk around: {err}", ERROR_COLOR)
        return
    if start is None:
        spawn: Any = room.spawns.get(world.info.start_spawn) or next(iter(room.spawns.values()), None)
        if spawn is None:
            back_to_room_editor()
            toast.show("This room has no spawn point to start at. Add one (or pick one) first.", ERROR_COLOR)
            return
        start = (spawn.x, spawn.y, spawn.facing)
    state, member = test_member(world, party)
    spot = SimpleNamespace(room=room_id, x=start[0], y=start[1], facing=start[2])
    said = []
    try:
        overworld = Overworld(world, audio, report=said.append, screen_size=WINDOW_SIZE, textbox=textbox,
                              state=state, start=spot, sprite=walk_look(party), name_font=small_font)
    except WorldError as err:
        back_to_room_editor()
        toast.show(f"Can't walk around: {err}", ERROR_COLOR)
        return
    if (overworld.room.id != room_id or (overworld.player.x, overworld.player.y) != (spot.x, spot.y)
            or any("saved spot" in line for line in said)):
        back_to_room_editor()
        toast.show("Can't start there: the spot is outside the room or in something solid. "
                   "Move the spawn point, or pick another.", ERROR_COLOR)
        return
    overworld.report = lambda msg: toast.show(msg, ERROR_COLOR)
    overworld.on_battle = start_battle
    overworld.on_shop = start_shop   # (16d: shops work too; nothing is kept)
    overworld.on_travel = start_travel   # (19f.3)
    overworld.on_game = lambda sign: toast.show("Signs start games in the game itself, not in Walk around.", NOTE_COLOR)
    close_menu()
    game.walk_test = True
    if live is not None:   # (16c.5: online, the real overworld and character wait; the server sees nothing)
        game.walk_back = (game.overworld, game.character)
    companion_play.attach(overworld)   # (20b)
    game.overworld = overworld
    game.character = SimpleNamespace(id=None, name=member.name, spells=list(member.spells), attacks=[],
                                     kind=member.kind, elements=member.elements, soul=member.soul,   # (19f.1)
                                     built=member.built)   # (19f.2)
    game.last_saved = None
    game.state = "overworld"
    char_menu.name = member.name
    problems = [p for p in room.problems if "placed/" in p]
    toast.show("Walk around: nothing is kept. Escape goes back to the editor."
               + (f" ({len(problems)} thing(s) to fix: {problems[0].split(': ', 1)[-1]})" if problems else
                  f" {said[0]}" if said else ""), ERROR_COLOR if problems else NOTE_COLOR)


def end_walk():
    """Walk around is over: back to the room editor, with nothing kept."""
    if game.state == "battle":
        battle_screen.active = False
    if game.state == "shop":
        shop_screen.close()
    game.battle_done = None
    game.shop_done = None
    game.walk_test = False
    close_menu()
    textbox.close()
    if game.overworld is not None:
        game.overworld.stop_scripts()
    companion_play.detach()   # (20b)
    game.overworld = None
    game.character = None
    if game.walk_back is not None:   # (16c.5: back to the world you're in on the server)
        game.overworld, game.character = game.walk_back
        game.walk_back = None
        companion_play.attach(game.overworld, game.session, party_play)   # (20b)
        music = game.overworld.world.music_for(game.overworld.room)
        if music:
            audio.play_music(music)
    else:
        audio.play_music("menu")
    back_to_room_editor()


# --- Create > Items and Shops (16d): the lists (enemymenu.py), the item editor (itemeditor.py)
#     and the shop editor (shopeditor.py) ---

def open_items(select=None, place_key=None):
    close_menu()
    item_list.open(select=select, place_key=place_key)


def open_item_editor(place, item_id, data, saved=None):
    close_menu()
    game.state = "items"
    item_editor.open(place, item_id, data, ask=item_list.ask, on_exit=leave_item_editor, saved=saved)


def leave_item_editor(item_id):
    game.state = "menu"
    item_list.open(select=item_id, place_key=item_editor.place.key)


def handle_items_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        toast.show("Items are made in Create > Items (New > Make one).")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        item_editor.handle_event(evt)


def open_companions(select=None, place_key=None):
    """(20c) Create > Companions."""
    close_menu()
    companion_list.open(select=select, place_key=place_key)


def open_companion_editor(place, companion_id, data, saved=None):
    close_menu()
    game.state = "companions"
    companion_editor.open(place, companion_id, data, ask=companion_list.ask, on_exit=leave_companion_editor, saved=saved,
                          pick=pick_for_companion if desktop.dialogs_available() else None)


def pick_for_companion(kind):
    """A file for the companion editor: a face, a voice, or a sheet for the look library. None if none was picked."""
    if kind != "voice":
        return pick_png()
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:
        pygame.display.toggle_fullscreen()
    try:
        return desktop.pick_file("Choose a voice (.wav or .ogg)", [("Sounds", "*.wav *.ogg"), ("All files", "*.*")])
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()


def leave_companion_editor(companion_id):
    game.state = "menu"
    companion_list.open(select=companion_id, place_key=companion_editor.place.key)


def open_shops(select=None, place_key=None):
    close_menu()
    shop_list.open(select=select, place_key=place_key)


def open_shop_editor(place, shop_id, data, saved=None):
    close_menu()
    game.state = "shops"
    shop_editor.open(place, shop_id, data, ask=shop_list.ask, on_exit=leave_shop_editor, saved=saved,
                     parties=test_parties(place), on_try=try_shop,
                     pick_png=pick_png if desktop.dialogs_available() else None)


def leave_shop_editor(shop_id):
    game.state = "menu"
    shop_list.open(select=shop_id, place_key=shop_editor.place.key)


def handle_shops_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE and any_submenu_open():
        go_back()
        play_sound("click")
        return
    if evt.type == pygame.DROPFILE:
        if any_submenu_open():
            toast.show("Answer the question first, then drop the file again.")
        else:
            shop_editor.drop(evt.file)   # (a PNG: a background, or into the sprite library's importer)
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        shop_editor.handle_event(evt)


def try_shop(model, party, money):
    """The shop editor's Try it: the shop as it is now, as one of your characters (a copy)
    with pretend money. Nothing is kept."""
    place = shop_editor.place
    try:
        world = World(read_manifest(place.world_root, place.read_only))
    except WorldError as err:
        back_from_try()
        toast.show(f"Can't try it: {err}", ERROR_COLOR)
        return
    state, _member = test_member(world, party)
    state.change("money", set_to=money)
    shop = shoplib.check_shop(model)[0]
    view = WorldShopView(shop_editor.item_id or "try", shop, world, state, audio)
    if shop.get("music"):
        audio.play_music(world.music(shop["music"]))
    close_menu()
    game.state = "shoptest"
    shop_screen.open(view, on_close=back_from_try)
    toast.show("Trying the shop: nothing is kept. Escape stops.")


def back_from_try():
    shop_screen.close()
    audio.play_music("menu")
    close_menu()
    game.state = "shops"
    shop_editor.back()


def handle_shoptest_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        back_from_try()
        toast.show("Nothing from trying the shop was kept.")
        play_sound("click")
        return
    shop_screen.handle_event(evt)


# --- Shops in a world (16d): a script's {"do": "shop"}, or a shopkeeper (shopscreen.py) ---

def start_shop(args, done):
    """Open one of the world's shops (or, "server": true, one of the server's own). It runs in
    your own game, like a chest; done() once you've left."""
    overworld = game.overworld
    world, state = overworld.world, overworld.state
    server = bool(args.get("server"))
    shop = world.shop(args["shop"], server)
    if shop is None:
        toast.show(f"The shop '{args['shop']}' isn't " + ("on this server." if server else "in this world."),
                   ERROR_COLOR)
        done()
        return
    rules: Any = game.session.rules if game.session is not None else None
    money_off = rules is not None and rules.stat("money").off
    view = WorldShopView(args["shop"], shop, world, state, audio, money_off=money_off, server=server)
    music = shop.get("music")
    if music == "":
        audio.stop_music()
    elif music:
        audio.play_music(world.music(music))
    close_menu()
    game.shop_done = (done, music is not None)
    game.state = "shop"
    shop_screen.open(view, on_close=end_shop)


def end_shop():
    """Out of the shop: back in the world, where the script carries on."""
    shop_screen.close()
    game.state = "overworld"
    done, music_changed = game.shop_done or (None, False)
    game.shop_done = None
    overworld = game.overworld
    if overworld is not None:
        if music_changed:
            music = overworld.world.music_for(overworld.room)
            if music == "":
                audio.stop_music()
            elif music is not None:
                audio.play_music(music)
        overworld.save_wanted = not game.walk_test   # (what you bought is saved soon)
    if done is not None:
        done()


# --- Travel doors (19f.3; areas.py, travelmenu.py) ---

def travel_entries():
    """What a travel door lists where you are now."""
    overworld = game.overworld
    world, state = overworld.world, overworld.state

    def check(condition):
        try:
            return state.check(compile_condition(condition))
        except ConditionError:
            return False
    session: Any = game.session if not game.walk_test else None
    return areas.entries(world.atlas(), state, overworld.room.id, world.info.travel,
                         [p.get("room") for p in session.roster] if session is not None else None, check)


def start_travel(done):
    """A travel door's list; done() once you've arrived somewhere, or stayed."""
    overworld = game.overworld
    if game.session is not None and not game.walk_test and not game.session.rules.travel:
        toast.show("Travel doors are off on this server.", NOTE_COLOR)
        done()
        return

    def arrived():
        p = overworld.player
        if overworld.is_stuck(p.x, p.y):   # (something was built right in front of that door)
            overworld.unstick()
        done()
    close_menu()

    def go(entry):
        def through():
            overworld.warp(entry.room, entry.spawn, arrived)
        if not serious_play.ask_before(entry.room, through, done):   # (20.5c)
            through()
    travel_menu.open(travel_entries(), go, done)


# --- Games at signs (19f.3; gamesplay.py, and the server's games.py) ---

def join_games(overworld):
    games_play.reset()
    overworld.on_game, overworld.on_seat = games_play.open_sign, games_play.use_seat
    overworld.on_spot = lambda _spot: games_play.game == "hide"


def won_game(flag):
    """You won one: its flag is set, for stories, and saved."""
    overworld = real_overworld()
    overworld.state.set(flag, True)
    overworld.save_wanted = not game.walk_test


def games_music(always=False):
    """The room's music again (musical chairs stops it). always: something has to play."""
    overworld = game.overworld
    music = overworld.world.music_for(overworld.room)
    if music is None:
        music = game.sign_music   # (19f.3 fix 3: its own name; it was music_before, the battles')
    if music:
        audio.play_music(music)
    elif always:
        audio.play_music("menu")
    else:
        audio.stop_music()


def handle_games():
    """What the server says about games (its {"t": "game"} messages)."""
    for message in game.session.take_games():
        if game.walk_test or game.state != "overworld":
            continue
        if message.get("do") == "begin":
            game.sign_music = audio.wanted
            if game.overworld.runner is not None:
                game.overworld.stop_scripts()
        games_play.message(message)


def real_overworld():
    """The world you're in on the server (not a Walk around's)."""
    return game.walk_back[0] if game.walk_back is not None else game.overworld


def handle_shop_events():
    """(16d) Player shops: your own (opened, customers, sales) and the one you're in."""
    session, keeping = game.session, game.keeping
    for message in session.take_shop():
        action = message.get("do")
        ow = real_overworld()
        state = ow.state if ow is not None else None
        if action == "menu":
            open_shop_setup(message)
        elif action == "opened":
            first = not keeping.open
            keeping.open, keeping.setup = True, message.get("setup")
            shop_setup.answer(True)
            if first:
                toast.show("Your shop is open: others press Z on you to shop.", NOTE_COLOR)
        elif action == "closed":
            keeping.open, keeping.customer = False, None
            if shop_setup.visible:
                shop_setup.answer(True)
            toast.show(str(message.get("why") or "Your shop is closed.")[:200], NOTE_COLOR)
        elif action == "refused":
            if shop_setup.visible and shop_setup.waiting:
                shop_setup.answer(False, str(message.get("why"))[:200])
            else:
                toast.show(str(message.get("why") or "You can't do that.")[:200], ERROR_COLOR)
        elif action == "customer":
            keeping.customer = str(message.get("name", "Someone"))[:20]
            toast.show(f"{keeping.customer} is looking at your shop.", NOTE_COLOR)
        elif action == "customer_left":
            keeping.customer = None
        elif action == "hold" and state is not None:
            ok, _why = keeping.hold(state, message.get("sale"), message.get("give"))
            session.send_shop("held", sale=message.get("sale"), ok=ok)
        elif action == "finish" and state is not None:
            if keeping.finish(state, message.get("sale"), message.get("get")):
                save_real()   # (straight away, so a crash can't keep both halves)
        elif action == "cancel" and state is not None:
            keeping.cancel(state, message.get("sale"))
        elif action == "sold":
            text = str(message.get("text", ""))[:200]
            money = message.get("money")
            keeping.sales.append(text)
            if isinstance(money, int) and not isinstance(money, bool):
                keeping.earned += money
            toast.show(text, NOTE_COLOR)
        elif action == "entered":
            enter_player_shop(message)
        elif action == "busy":
            toast.show(f"{str(message.get('name', 'They'))[:20]} is busy with a customer. Try again soon.")
        elif action == "setup" and game.shop_view is not None:
            game.shop_view.update_setup(message.get("setup"), message.get("left"))
        elif action == "gone" and game.shop_view is not None:
            game.shop_view.gone(str(message.get("why") or "")[:200])
        elif action == "result" and game.shop_view is not None:
            game.shop_view.result(message.get("ref"), message.get("result"), message.get("left"))


TRADE_ASK_TIME = 20.0   # (16e) seconds a trade request waits for your answer (the server's too)


def handle_trade_events():
    """(16e) Trades: being asked, the trade screen, and your side of the swap."""
    session, keeping = game.session, game.keeping
    for message in session.take_trade():
        action = message.get("do")
        ow = real_overworld()
        state = ow.state if ow is not None else None
        if action == "asked":
            sender = message.get("from") if isinstance(message.get("from"), dict) else {}
            if settings.get("trade_requests") == "nobody":
                session.send_trade("answer", request=message.get("request"), yes=False, why="nobody")
            elif game.state != "overworld" or game.walk_test or game.trade is not None or game.trade_ask is not None:
                session.send_trade("answer", request=message.get("request"), yes=False, why="busy")
            else:
                game.trade_ask = {"request": message.get("request"), "from": sender.get("id"), "at": game.time,
                                  "name": clean_text(str(sender.get("name") or "Someone"), 20)}
                game.trade_ask_shown = False
        elif action == "dropped":
            drop_trade_ask(message.get("request"))
        elif action == "sent":
            toast.show(f"Asked {clean_text(str(message.get('name') or 'them'), 20)} to trade.")
        elif action in ("refused", "gone"):
            toast.show(str(message.get("why") or "That can't happen right now.")[:200], ERROR_COLOR)
        elif action == "declined":
            name = clean_text(str(message.get("name") or "They"), 20)
            toast.show({"nobody": f"{name} isn't taking trade requests.",
                        "busy": f"{name} is busy right now."}.get(message.get("why"),
                                                                  f"{name} doesn't want to trade right now."))
        elif action == "open":
            open_trade(message)
        elif action == "update" and trade_screen.visible and message.get("trade") == game.trade:
            trade_screen.table(message)
        elif action == "note" and trade_screen.visible and message.get("trade") == game.trade:
            trade_screen.note(str(message.get("text") or "")[:200])
        elif action == "hold" and state is not None:
            ok, why = keeping.hold_bundle(state, ("trade", message.get("trade")), message.get("give"), message.get("get"))
            session.send_trade("held", trade=message.get("trade"), ok=ok, why=why)
        elif action == "finish" and state is not None:
            if keeping.finish(state, ("trade", message.get("trade")), message.get("get")):
                save_real()   # (straight away, so a crash can't keep both halves)
        elif action == "release" and state is not None:
            keeping.cancel(state, ("trade", message.get("trade")))
        elif action in ("done", "closed") and message.get("trade") == game.trade:
            trade_screen.close()
            game.trade = None
            text = str(message.get("text") or message.get("why") or "")[:200]
            if text:
                toast.show(text, NOTE_COLOR if action == "done" else ERROR_COLOR)
            if ow is not None:
                ow.save_wanted = True


def open_trade(message):
    """The other player accepted (or you did): the trade screen, over the world."""
    session = game.session
    ow = game.overworld
    if game.state != "overworld" or game.walk_test or ow is None:
        session.send_trade("cancel")
        return
    other = message.get("with") if isinstance(message.get("with"), dict) else {}
    drop_trade_ask(None)
    if confirm_menu.visible or live_menu.visible:
        close_menu()
    game.trade = message.get("trade")
    trade_screen.open(game.trade, clean_text(str(other.get("name") or "Someone"), 20), ow.world, ow.state,
                      lambda action, **fields: session.send_trade(action, **fields),
                      money_off=session.rules.stat("money").off)


def drop_trade_ask(request):
    """A trade request went away (request None: whichever was waiting)."""
    ask_ = game.trade_ask
    if ask_ is None or (request is not None and ask_["request"] != request):
        return
    if game.trade_ask_shown and confirm_menu.visible and game.state == "overworld":
        close_menu()
    game.trade_ask, game.trade_ask_shown = None, False


def offer_trade_ask():
    """(16e) Ask about a trade once you're free to answer (it's gone after TRADE_ASK_TIME)."""
    ask_ = game.trade_ask
    if ask_ is None:
        return
    if game.time - ask_["at"] > TRADE_ASK_TIME or game.state != "overworld":
        if game.state != "overworld":
            game.session.send_trade("answer", request=ask_["request"], yes=False, why="busy")
        drop_trade_ask(None)
        return
    overworld = game.overworld
    if game.trade_ask_shown or any_submenu_open() or overworld.busy or chat.typing or rules_screen.visible \
            or shop_setup.visible or table_open() or game.transition is not None:
        return
    game.trade_ask_shown = True
    session = game.session

    def answer_(yes):
        game.trade_ask, game.trade_ask_shown = None, False
        session.send_trade("answer", request=ask_["request"], yes=yes)

    ask(f"{ask_['name']} wants to trade with you.", on_yes=lambda: answer_(True), on_no=lambda: answer_(False),
        back_to=False, yes="Accept", no="Decline")


def handle_party_events():
    """(20a) Parties: being invited, and everything partyplay.py takes care of."""
    session = game.session
    for message in session.take_party():
        action = message.get("do")
        name = clean_text(str(message.get("name") or "They"), 20)
        if action == "asked":
            sender = message.get("from") if isinstance(message.get("from"), dict) else {}
            if settings.get("party_invites") == "nobody":
                session.send_party("answer", invite=message.get("invite"), yes=False, why="nobody")
            elif game.party_ask is not None or game.walk_test:
                session.send_party("answer", invite=message.get("invite"), yes=False, why="busy")
            else:
                others = [clean_text(str(n), 20) for n in message.get("party") or [] if n != sender.get("name")]
                game.party_ask = {"invite": message.get("invite"), "from": sender.get("id"), "others": others[:3],
                                  "name": clean_text(str(sender.get("name") or "Someone"), 20)}
                game.party_ask_shown = False
        elif action == "dropped":
            if game.party_ask is not None and game.party_ask["invite"] == message.get("invite"):
                if game.party_ask_shown and confirm_menu.visible:
                    close_menu()
                game.party_ask, game.party_ask_shown = None, False
        elif action == "sent":
            toast.show(f"Invited {name} to the party.")
        elif action == "declined":
            toast.show({"nobody": f"{name} isn't taking party invites.", "busy": f"{name} is busy right now.",
                        "time": f"{name} didn't answer."}.get(message.get("why"), f"{name} doesn't want to join right now."))
        else:
            party_play.handle(message)
    chat.input.party_on = party_play.party is not None
    party_play.update(dt)
    if not game.walk_test:   # (20b)
        for message in session.take_companions():
            companion_play.handle(message)


def offer_party_ask():
    """(20a) Ask about an invite once you're free to answer."""
    ask_ = game.party_ask
    if ask_ is None or game.party_ask_shown or not free_for_party() or game.overworld.busy or chat.typing:
        return
    game.party_ask_shown = True
    session = game.session

    def answer_(yes):
        game.party_ask, game.party_ask_shown = None, False
        session.send_party("answer", invite=ask_["invite"], yes=yes)
    others = f" with {' and '.join(ask_['others'])}" if ask_["others"] else ""
    ask(f"{ask_['name']} sent an invite to a party{others}.", on_yes=lambda: answer_(True), on_no=lambda: answer_(False),
        back_to=False, yes="Join", no="Decline")


def free_for_party():
    """(20a) Nothing else is on screen, so a talk can start here or a question be asked."""
    return not (game.state != "overworld" or any_submenu_open() or rules_screen.visible or shop_setup.visible
                or table_open() or game.transition is not None or games_play.contest is not None or game.walk_test)


def free_to_comment():
    """(20b) Nothing is on screen that a companion's comment would get in the way of."""
    return not (any_submenu_open() or shop_setup.visible or table_open() or game.transition is not None
                or chat.typing or game.state != "overworld")


def save_real():
    """Save the world you're in on the server now (also from a Walk around: the real one)."""
    if game.walk_back is None:
        save_progress()
        return
    walk = game.overworld, game.character, game.walk_test
    game.overworld, game.character = game.walk_back
    game.walk_test = False
    save_progress()
    game.overworld, game.character, game.walk_test = walk


def open_shop_setup(message):
    """/shop: your shop's setup screen (your last one on this server, if it's closed)."""
    session, keeping = game.session, game.keeping
    if game.state != "overworld" or game.walk_test:
        return
    key = session.key
    model = keeping.setup if keeping.open and keeping.setup else load_setup(key)
    close_menu()
    shop_setup.open(model, game.overworld.world, game.overworld.state, keeping,
                    on_open=lambda setup: (keep_setup(key, setup), session.send_shop("open", setup=setup)),
                    on_close=lambda: session.send_shop("close"),
                    allowed=message.get("allowed") is True, why=message.get("why"))


def enter_player_shop(message):
    """In someone's shop (the server paired you): the shop screen, every sale through the server."""
    session = game.session
    ow = game.overworld
    if game.state != "overworld" or game.walk_test or ow is None or ow.busy:
        session.send_shop("leave")
        return
    seller_id = message.get("seller")
    other = ow.others.get(seller_id)
    sheet = other.sheet if other is not None else None
    view = PlayerShopView(lambda action, **fields: session.send_shop(action, **fields), seller_id,
                          str(message.get("name", "?"))[:20], message.get("setup"), message.get("left"),
                          ow.world, ow.state, sheet)
    game.shop_view = view
    close_menu()
    game.state = "shop"
    game.shop_done = None
    shop_screen.open(view, on_close=leave_player_shop)


def leave_player_shop():
    shop_screen.close()
    if game.shop_view is not None and not game.shop_view.closed:
        game.session.send_shop("leave")
    game.shop_view = None
    game.state = "overworld"
    if game.overworld is not None:
        game.overworld.save_wanted = True


def handle_shop_event(evt):
    if chat.handle_event(evt, can_open=TextField.focused is None and not rules_screen.visible):
        return
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        else:
            pause()
        play_sound("click")
        return
    if any_submenu_open():
        send_to_open_menu(evt)
    else:
        shop_screen.handle_event(evt)


# --- Live placing on a server (16c.5): /place, F, /unstuck, Edit this room (liveplace.py) ---

def live_text(text):
    """What live things say, through your word filter (when it's on)."""
    return word_filter.clean(text) if settings.get("word_filter") else text


def live_on():
    """On a server whose version has live placing, where placing isn't off."""
    session = game.session
    return (session is not None and session.server_has("live_placing")
            and session.rules.live_placing != "off")


def live_can_edit():
    return live_on() and game.session.role is not None and game.state == "overworld" and not game.walk_test


def live_place():
    """The world you're playing, as the room editor wants a place (nothing is written to it)."""
    world = game.overworld.world
    return SimpleNamespace(world_root=world.root, name=world.info.name, read_only=False, key=f"live:{world.info.id}")


def own_look_name():
    """Your character's look, as a live thing can wear it: its name, or "~" and its fingerprint."""
    look: Any = character_look(game.character) if game.character is not None else None
    if look is None:
        return "player"
    if look.source == "yours" and look.fingerprint:
        game.session.share_look(look.path, look.fingerprint)
        return "~" + look.fingerprint
    return look.name


def live_link(room_id, only=None, new=False):
    """What the room editor needs to edit a room's live things (roomeditor.py, live mode)."""
    session = game.session

    def share(path):
        try:
            fingerprint = look_fingerprint(path)
        except SpriteError:
            return None
        session.share_look(path, fingerprint)
        return "~" + fingerprint
    return SimpleNamespace(
        room_id=room_id, staff=session.role is not None, restorer=session.role in ("owner", "admin"),
        only=only, new=new, own_look=own_look_name(), shared_look=session.look_shared, share=share,
        save=lambda layer: session.send_live("save", room=room_id, layer=layer),
        place=lambda thing: session.send_live("place", room=room_id, thing=thing),
        change=lambda thing_id, thing: session.send_live("change", room=room_id, id=thing_id, thing=thing),
        history=lambda: session.send_live("history", room=room_id),
        restore=lambda at: session.send_live("restore", room=room_id, at=at),
        server_shops=session.server_shops, edit_shop=edit_server_shop)   # (16d)


def edit_server_shop(shop_id, done=None):
    """(16d) The shop editor on one of the server's own shops (None: a new one). Saving sends
    it to the server; nothing is written to the world. done(shop id) afterwards."""
    session = game.session
    place = live_place()
    data = session.server_shops.get(shop_id) if shop_id else None
    if data is None:
        taken = set(session.server_shops)
        name, n = "Server shop", 2
        while shoplib.slug(name) in taken:
            name, n = f"Server shop {n}", n + 1
        data, shop_id = dict(shoplib.NEW_SHOP, name=name), None
    server = SimpleNamespace(shops=session.server_shops,
                             save=lambda sid, shop: session.send_live("saveshop", id=sid, shop=shop))
    came_from = game.state
    if room_editor.visible:
        room_editor.away, room_editor.visible = True, False

    def on_exit(saved_id):
        shop_editor.close()
        if came_from == "liveedit" and room_editor.away:
            room_editor.away, room_editor.visible = False, True
            game.state = "liveedit"
        else:
            game.state = "overworld"
        close_menu()
        if done is not None:
            done(saved_id)
    close_menu()
    game.state = "liveshop"
    shop_editor.open(place, shop_id, data, ask=room_list.ask, on_exit=on_exit, parties=test_parties(place),
                     on_try=None, server=server)


def open_live_editor(room_id, only=None, new_thing=None, select=None):
    """The room editor on a room's live things (staff: all of them; anyone: one thing)."""
    close_menu()
    layer = copy.deepcopy(game.session.live.get(room_id) or placelib.empty())
    if new_thing is not None:
        layer.setdefault("things", []).append(new_thing)
    live = live_link(room_id, only=only, new=new_thing is not None)
    try:
        room_editor.open(live_place(), room_id, layer, ask=room_list.ask, on_exit=leave_live_editor,
                         parties=test_parties(live_place()), on_walk=walk_room if only is None else None,
                         pick_png=None, live=live)
    except WorldError as err:
        if only is None:
            game.session.send_live("done", room=room_id)
        toast.show(f"Can't edit the room: {err}", ERROR_COLOR)
        return
    if select is not None:
        obj: Any = next((o for o in room_editor.tiled if o.id == select), None)
        if obj is not None:
            room_editor.pick(("tiled", obj.id))
    game.state = "liveedit"


def leave_live_editor(room_id):
    if room_editor.only is None:
        game.session.send_live("done", room=room_id)
    game.state = "overworld"
    close_menu()


def ask_to_edit_room(select=None):
    """Pause > Edit this room (staff): the server says whether someone else is editing it."""
    close_menu()
    if not live_can_edit():
        toast.show("You can't edit rooms on this server.", ERROR_COLOR)
        return
    game.edit_select = select
    game.session.send_live("edit", room=game.overworld.room.id)
    toast.show("Asking the server...", NOTE_COLOR)


def handle_live_events():
    """What the server said about live placing: answers, /place, /unstuck, taken rooms."""
    session = game.session
    for message in session.take_live():
        action = message.get("do")
        editing = game.state == "liveedit" and room_editor.visible and room_editor.live is not None
        if action == "layer":
            if editing and message.get("room") == room_editor.room_id and room_editor.only is None:
                room_editor.reload(message.get("layer"))
        elif action == "answer":
            what = message.get("for")
            if what == "saveshop":   # (16d) a server shop was saved (or not)
                words_ = "Saved on the server." if message.get("ok") else \
                    str(message.get("error") or "The server said no.")[:200]
                if shop_editor.visible and shop_editor.server is not None:
                    shop_editor.server_answer(bool(message.get("ok")), words_)
                else:
                    toast.show(words_, NOTE_COLOR if message.get("ok") else ERROR_COLOR)
            elif editing and room_editor.waiting is not None and what in ("save", "place", "change", "restore"):
                room_editor.live_answer(message)
            elif what == "edit":
                live_edit_answer(message)
            elif message.get("ok"):
                done = {"move": "Moved.", "remove": "Removed.", "report": message.get("note") or "Sent.",
                        "removeall": message.get("note") or "Done.", "place": "Placed.", "change": "Changed."}
                toast.show(done.get(what, "Done."), NOTE_COLOR)
            else:
                toast.show(str(message.get("error") or "The server said no.")[:200], ERROR_COLOR)
        elif action == "place_menu":
            open_place_menu(message)
        elif action == "unstuck":
            ow = game.overworld if not game.walk_test else None
            if ow is not None and game.state == "overworld" and not ow.busy and ow.unstuck():
                toast.show("Back at the spawn point you came in by.", NOTE_COLOR)
        elif action == "taken":
            if editing and room_editor.only is None and message.get("room") == room_editor.room_id:
                room_editor.close()
                game.state = "overworld"
                close_menu()
                toast.show(f"{message.get('by', 'Someone')} took over editing this room. Your changes there "
                           "that weren't saved weren't sent.", ERROR_COLOR)
        elif action == "history":
            if editing and message.get("room") == room_editor.room_id:
                room_editor.live_history(message.get("saves") or [])


def live_edit_answer(message):
    room_id = message.get("room")
    if message.get("ok"):
        if game.state == "overworld" and not game.walk_test and game.overworld.room.id == room_id:
            open_live_editor(room_id, select=game.edit_select)
        else:
            game.session.send_live("done", room=room_id)
        game.edit_select = None
        return
    if message.get("busy"):
        def take_over():
            game.session.send_live("edit", room=room_id, take=True)
            close_menu()
        ask(f"{message['busy']} is editing this room. Take it over? What they haven't saved won't be sent.",
            take_over, back_to=None, yes="Take it over", no="Leave it")
        return
    toast.show(str(message.get("error") or "You can't edit this room.")[:200], ERROR_COLOR)


def show_live_menu(title, note, buttons, field=None, columns=1):
    """The small menu for /place and F: a title, a line, buttons [(words, action, enabled)]
    (`columns` to a row)."""
    live_menu.items = []
    live_menu.add(Label(title, font))
    if note:
        block = TextBlock(small_font, 540, lines=3, align="center")
        block.set_text(note)
        live_menu.add(block)
    if field is not None:
        live_menu.add(field, space_before=6)
    made = []
    for words_, action, enabled in buttons:
        button = Button(words_, font if columns == 1 else small_font, (0, 0), action)
        button.enabled = enabled
        made.append(button)
    for n in range(0, len(made), columns):
        group = made[n:n + columns]
        live_menu.add(group[0] if columns == 1 else Row(group, spacing=30), space_before=8 if n == 0 else 0)
    open_menu(live_menu)


def open_place_menu(message):
    """/place: what you may place here."""
    if game.state != "overworld" or game.walk_test or game.overworld.busy:
        return
    room_id = message.get("room")
    if room_id != game.overworld.room.id:
        return
    kinds = [k for k in message.get("kinds") or [] if k in placelib.KINDS]
    buttons: list = [(placelib.KIND_NAMES[k], lambda k=k: place_new(k), True) for k in kinds]
    if message.get("staff") and "shop" not in kinds:   # (16d: a server older than 16d has no shops)
        buttons.append(("Shop (the server needs 16d)", None, False))
    buttons.append(("Back", close_menu, True))
    note = ("It goes right in front of the character, facing the same way. Set it up, then press Place it."
            + ("" if message.get("staff") else " Players' things can talk, but not give anything."))
    show_live_menu("Place something", note, buttons, columns=3)


def place_new(kind):
    """A new thing in front of you, in the room editor (one thing) until you place it."""
    ow = game.overworld
    tile = ow.room.tile_w
    size = (tile * 2, tile * 2) if kind in placelib.RECT_KINDS else (16, 16)
    x, y = ow.ahead(size)
    layer = game.session.live.get(ow.room.id) or placelib.empty()
    thing = placelib.new_thing(kind, layer, x, y, tile)
    thing["id"] = placelib.unique_id(layer)
    if kind in placelib.RECT_KINDS:   # (the rectangle in front of you, not around you)
        thing["x"], thing["y"] = round(x - size[0] / 2), round(y - size[1])
    if kind in ("person", "enemy", "spawn", "shop"):
        thing["facing"] = ow.player.facing
    open_live_editor(ow.room.id, only=thing["id"], new_thing=thing)


def live_thing(obj):
    """(room id, the live thing an object came from) or (room id, None)."""
    room_id = game.overworld.room.id
    if obj is None or obj.layer != "live":
        return room_id, None
    layer = game.session.live.get(room_id) or {}
    return room_id, next((t for t in layer.get("things", []) if t.get("id") == obj.properties.get("thing")), None)


def live_f():
    """F: what's in front of you. Live things: Edit, Move, Remove (yours, or any as staff),
    Who placed it, Report. The world's own things: Edit this room (staff)."""
    ow, session = game.overworld, game.session
    obj = ow.facing_thing()
    if obj is None:
        toast.show("There's nothing right in front of you.")
        return
    room_id, thing = live_thing(obj)
    staff = session.role is not None
    if thing is None:
        if staff and live_on():
            show_live_menu(obj.name or "Part of the world", "It's part of the world. Staff can hide or change it "
                           "on this server in Edit this room.",
                           [("Edit this room", lambda: ask_to_edit_room(select=obj.id), live_can_edit()),
                            ("Back", close_menu, True)])
        else:
            toast.show("That's part of the world.")
        return
    mine = thing.get("by") == session.client.welcome.get("player_id")
    label = thing.get("name") or placelib.KIND_NAMES[thing["kind"]]
    who = thing.get("by_name", "?")
    when = time.strftime("%d %b %H:%M", time.localtime(thing["at"])) if thing.get("at") else ""
    may = (mine or staff) and live_on()

    def edit():
        open_live_editor(room_id, only=thing["id"])
    if thing["kind"] == "shop":   # (16d) the shopkeeper, or the shop they open
        def edit():
            server = thing.get("server") and thing.get("shop") in game.session.server_shops
            show_live_menu(label, "The shopkeeper is placed here; the shop is " +
                           ("the server's own." if server else "the world's (changed in Create > Shops)."),
                           [("Edit the shopkeeper", lambda: open_live_editor(room_id, only=thing["id"]), True),
                            ("Edit the shop", lambda: edit_server_shop(thing["shop"]), bool(server and staff)),
                            ("Back", close_menu, True)])

    def who_placed():
        close_menu()
        toast.show(f"{label} was placed by {who}" + (f" on {when}." if when else "."))
    buttons = [("Edit", edit, may),
               ("Move", lambda: start_carrying(room_id, thing), may),
               ("Remove", lambda: ask_remove(room_id, thing), mine or staff),
               ("Who placed it", who_placed, True)]
    if not mine:
        buttons.append(("Report", lambda: report_thing(room_id, thing), True))
    buttons.append(("Back", close_menu, True))
    show_live_menu(label, f"Placed by {who}" + (" (you)" if mine else "") + ".", buttons)


def ask_remove(room_id, thing):
    label = thing.get("name") or placelib.KIND_NAMES[thing["kind"]]

    def remove():
        close_menu()
        game.session.send_live("remove", room=room_id, id=thing["id"])
    ask(f"Remove {label}? Everyone sees it go.", remove, back_to=None, yes="Remove", no="Keep it")


def report_thing(room_id, thing):
    field = TextField(small_font, 540, 200, placeholder="What's wrong with it?")

    def send():
        reason = " ".join(field.text.split())
        if not reason:
            field.focus()
            return
        close_menu()
        game.session.send_live("report", room=room_id, id=thing["id"], reason=reason)
    field.on_enter = send
    show_live_menu(f"Report {thing.get('name') or placelib.KIND_NAMES[thing['kind']]}", f"Placed by {thing.get('by_name', '?')}. The staff "
                   "get the report.", [("Send", send, True), ("Back", close_menu, True)], field=field)
    field.focus()


def start_carrying(room_id, thing):
    """F > Move: it follows you; Z puts it down in front of you, X or Escape doesn't."""
    close_menu()
    ow = game.overworld
    sprite = thing.get("sprite") or {"person": "player", "chest": placelib.CHEST_LOOK, "travel": placelib.TRAVEL_LOOK}.get(thing["kind"])
    sheet: Any = ow.world.sheet(sprite)[0] if sprite else None
    if thing["kind"] in placelib.RECT_KINDS:
        size = (thing["w"], thing["h"])
    else:
        size = tuple(sheet.hitbox) if sheet is not None else placelib.SIGN_BOX
    ow.carrying = (sheet, size, thing["kind"] in placelib.RECT_KINDS)
    game.carrying = (room_id, thing["id"])
    toast.show("Walk to where it goes, then press Z. X puts it back.", NOTE_COLOR)


def carry_event(evt):
    """While carrying something (F > Move). True if the event was used."""
    if game.carrying is None or evt.type != pygame.KEYDOWN:
        return False
    ow = game.overworld
    if evt.key in (pygame.K_z, pygame.K_RETURN):
        room_id, thing_id = game.carrying
        _sheet, size, rect = ow.carrying
        x, y = ow.ahead(size)
        if rect:
            x, y = round(x - size[0] / 2), round(y - size[1])
        if room_id == ow.room.id:
            game.session.send_live("move", room=room_id, id=thing_id, x=round(x), y=round(y))
        stop_carrying()
        return True
    if evt.key in (pygame.K_x, pygame.K_ESCAPE):
        stop_carrying()
        return True
    return False


def stop_carrying():
    game.carrying = None
    if game.overworld is not None:
        game.overworld.carrying = None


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
    player = game.overworld.player
    names, forms = pose_names(player.sprite, player.form), player.sprite.form_names()
    if not names and not forms:
        toast.show("This look has no poses or forms (looks can have poses like sit or wave, and forms: "
                   "make them in the look importer).")
        return
    emote_menu.open(names, forms, player.form, normal_name=player.sprite.normal_name)


def flip_poses(flip):
    """(20.5a fix 3) Your poses are mirrored from now on (or not any more): the one you're in at once, and the
    next ones too. F while you're in a pose, or Flip in the E menu."""
    player = game.overworld.player
    emote_menu.flip.set_value(flip)
    if player.action:
        player.flip = flip
    if flip and game.session is not None and not game.session.server_has("pose_flip") and game.flip_warned is not game.session:
        game.flip_warned = game.session
        toast.show(f"Others here don't see it flipped: this server's version ({shown_version(game.session.server_version)}) "
                   f"can't pass it on (that needs {shown_version(FEATURES['pose_flip'])} or newer).")


def pick_form(form):
    """(17c) Look like one of your look's forms (None: Normal), from the E menu or /form."""
    overworld = game.overworld
    if overworld is None or not overworld.set_form(form):
        return False
    close_menu()
    name = overworld.player.sprite.normal_name if form is None else overworld.player.sprite.forms[form].name
    toast.show(f"Form: {name}.")
    if form is not None and game.session is not None and not game.session.server_has("forms") \
            and game.form_warned is not game.session:
        game.form_warned = game.session
        toast.show(f"Others here see your Normal look: this server's version "
                   f"({shown_version(game.session.server_version)}) can't pass forms on (that needs "
                   f"{shown_version(FEATURES['forms'])} or newer).")
    return True


def form_command(name):
    """(17c) /form in chat: no name lists the forms; a name (or Normal) picks one."""
    overworld = game.overworld
    if overworld is None:
        return False
    forms = overworld.player.sprite.form_names()
    if not name:
        normal = overworld.player.sprite.normal_name
        toast.show("Your forms: " + ", ".join([normal] + [n for _k, n in forms]) + ". (/form name)" if forms
                   else "This look has no forms. (Make them in the look importer.)")
        return True
    wanted = name.strip().lower()
    if wanted in ("normal", overworld.player.sprite.normal_name.lower()):
        return pick_form(None)
    key = next((k for k, n in forms if wanted in (k.lower(), n.lower())), None)
    if key is None:
        toast.show(f"This look has no form called {name}.")
        return True
    return pick_form(key)


def play_pose(name):
    """Play a pose of your look (the E menu, or /sit in chat). False if it hasn't got it."""
    overworld = game.overworld
    if overworld is None or name not in pose_names(overworld.player.sprite, overworld.player.form):
        return False
    close_menu()
    if overworld.busy:
        toast.show("Not now: something is happening.")
        return True
    overworld.animate(None, name)
    overworld.player.flip = emote_menu.flip.value   # (20.5a fix 3)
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
    refresh_master()   # (19e fix 2)
    show_master_setting()
    show_data()   # (19.5: its tab may be the one that shows)
    open_menu(settings_menu)


# --- (18a fix 1) Your data: one folder for every version (paths.py, userdata.py) ---

def open_data_menu(note=None):
    """Settings, on Your data."""
    show_data(note)
    settings_tabs.show("Your data")
    open_menu(settings_menu)


def show_data(note=None):
    folder, words = userdata.where()
    data_where.set_text(str(folder), WHITE)
    data_words.set_text(words, GREY)
    on_title = game.state == "menu"
    data_bring_button.enabled = on_title
    if note is None:
        note = ("Pick the older version's game folder (or its UserData folder), or drag it onto this window. "
                "It's copied: that folder isn't changed." if on_title else
                "Bringing data in works from the title screen (not inside a world).", GREY)
    text, color = note if isinstance(note, tuple) else (note, GREY)
    data_note.set_text(text, color)


def bring_data_with_dialog():
    if not desktop.dialogs_available():
        open_data_menu(("File dialogs aren't available on this computer: drag the older version's game folder "
                        "(or its UserData folder) onto this window.", GREY))
        return
    was_fullscreen = pygame.display.is_fullscreen()
    if was_fullscreen:   # (the dialog can open behind a fullscreen game)
        pygame.display.toggle_fullscreen()
    try:
        folder = desktop.pick_folder("Choose the older version's game folder (or its UserData folder)")
    finally:
        if was_fullscreen:
            pygame.display.toggle_fullscreen()
    if folder is not None:
        ask_bring_data(folder)


def ask_bring_data(folder, fresh=False, name=None):
    """Ask, then copy an older version's data in (fresh: the first start, so all of it)."""
    if game.state != "menu":
        open_data_menu(("Go back to the title screen first, then bring the data in.", ERROR_COLOR))
        return
    source = Path(folder)
    source = source / "UserData" if (source / "UserData").is_dir() else source
    if not userdata.looks_like_data(source):
        if fresh:
            return
        open_data_menu(("That folder has no Linked Reality data in it (a UserData folder with settings.json "
                        "or characters).", ERROR_COLOR))
        return
    name = name or (source.parent.name if source.name == "UserData" else source.name)
    if fresh:
        question = (f"Linked Reality now keeps your characters, saves and worlds in one place that every version "
                    f"uses. Bring them in from {name}? (That folder isn't changed.)")
        ask(question, lambda: bring_data(source, True), back_to=False, yes="Bring them in", no="Start fresh")
    else:
        question = (f"Bring the characters, saves and worlds from {name} into your data? Nothing you have now is "
                    "replaced, and that folder isn't changed.")
        ask(question, lambda: bring_data(source, False), back_to=settings_menu, yes="Bring them in", no="Cancel")


def bring_data(source, fresh):
    try:
        brought = userdata.bring_in(source, fresh)
    except (ValueError, OSError) as err:
        toast.show(f"Couldn't bring it in: {err}", ERROR_COLOR)
        return
    if fresh:
        reload_settings()
        game.identity = None   # (your player ID: the one that came in, when next needed)
    note = (f"Brought in {brought.copied} file{'s' if brought.copied != 1 else ''}"
            f" ({brought.characters} character{'s' if brought.characters != 1 else ''}).")
    if brought.kept:
        note += f" {brought.kept} already here {'were' if brought.kept != 1 else 'was'} kept as they were."
    if brought.kept_key:
        note += " The player ID here stays (the older version's is different)."
    toast.show(note, OK_COLOR)
    if data_tab_open():
        open_data_menu((note, OK_COLOR))


def reload_settings():
    """Settings that came in from an older version: in use now, and shown."""
    loaded = load_settings()
    settings.clear()
    settings.update(loaded)
    for widget, key in settings_widgets:
        if isinstance(widget, Slider):
            widget.value = widget.snap(float(settings[key]))
        elif hasattr(widget, "set_value"):
            widget.set_value(settings[key])
    refresh_master()
    show_master_setting()
    if bool(settings["fullscreen"]) != pygame.display.is_fullscreen():
        pygame.display.toggle_fullscreen()
        fullscreen_toggle.set_value(pygame.display.is_fullscreen())


def offer_older_data():
    """At start: the first time the shared folder is used, offer an older version's data;
    and say so when a newer version used this data last."""
    newer = userdata.note_version(GAME_VERSION)
    if newer:
        toast.show(newer, NOTE_COLOR)
    if not paths.DATA_FRESH:
        return
    found = userdata.old_copies()
    if found:
        ask_bring_data(found[0].folder, fresh=True, name=found[0].name)


char_menu.on_exit = leave_character_menu
char_menu.on_close = close_menu
char_menu.on_settings = lambda: open_settings(True)


class NoKeys:
    """pygame.key.get_pressed() with nothing held: what walking sees while you type in chat."""

    def __getitem__(self, key):
        return False


def handle_overworld_event(evt):
    if shop_setup.visible and not chat.typing and shop_setup.handle_event(evt):   # (16d: /shop's screen)
        return
    if trade_screen.visible and not chat.typing and not any_submenu_open() and \
            not (evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE) and trade_screen.handle_event(evt):
        return   # (16e: the trade screen; Escape still pauses, and T still opens the chat)
    if stakes_screen.visible and not chat.typing and not any_submenu_open() and \
            not (evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE) and stakes_screen.handle_event(evt):
        return   # (20.5a: likewise)
    # Chat first: while you type, every key is for it (T opens it, L the log; see chatui.py)
    if chat.handle_event(evt, can_open=TextField.focused is None and not rules_screen.visible):
        return

    if games_play.contest is not None and not any_submenu_open():   # (19f.3: the dodge contest has its own screen)
        games_play.contest_event(evt)
        return
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        if any_submenu_open():
            go_back()
        elif companion_play.acting is not None:
            companion_play.act_as(None)   # (20b)
        elif game.walk_test:
            end_walk()   # (16c: back to the room editor)
        else:
            pause()
        play_sound("click")
        return

    if not any_submenu_open() and carry_event(evt):   # (16c.5: F > Move)
        return
    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_f and not any_submenu_open()
            and not game.overworld.busy and game.overworld.player.action):
        flip_poses(not game.overworld.player.flip)   # (20.5a fix 3: the pose you're in)
        play_sound("click")
        return
    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_f and not any_submenu_open()
            and not game.overworld.busy and game.session is not None and not game.walk_test
            and game.session.server_has("live_placing")):
        live_f()   # (16c.5: what's in front of you)
        play_sound("click")
        return
    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_c
            and not any_submenu_open() and not game.overworld.busy):
        open_character_menu(False)
        play_sound("click")
        return

    if evt.type == pygame.KEYDOWN and emote_menu.visible and emote_menu.handle_key(evt.key):
        return
    if evt.type == pygame.KEYDOWN and travel_menu.visible and travel_menu.handle_key(evt.key):   # (19f.3)
        return
    if (evt.type == pygame.KEYDOWN and evt.key == pygame.K_e
            and not any_submenu_open() and not game.overworld.busy):
        open_poses()
        play_sound("click")
        return

    if evt.type == pygame.DROPFILE:
        toast.show("Escape goes back to the room editor." if game.walk_test else
                   "Go back to the title screen to import it.")
        return

    if any_submenu_open():
        send_to_open_menu(evt)
    elif not game.overworld.busy and games_play.event(evt):   # (19f.3: musical chairs, hide and seek)
        return
    else:
        game.overworld.handle_event(evt)  # talking, and the text box's keys


# A port a crashed game left open on the router is closed again
if upnp.record_file().exists():
    threading.Thread(target=upnp.cleanup_leftovers, name="upnp", daemon=True).start()

# (18a fix 1) Your data in one place: an older version's to bring in, the first time; a newer one's warning
offer_older_data()


def update_session():
    """Each frame on a server: what came from it, and whether we're still on it."""
    session: Any = game.session
    session.update(dt)   # online: the server doesn't pause (16c.5: nor while editing a room; 16d: shopping)
    handle_live_events()
    if game.session is not None:
        handle_shop_events()   # (16d)
        handle_trade_events()  # (16e)
        handle_games()         # (19f.3)
        handle_party_events()  # (20a)
    if game.session is None:
        return
    for incoming in session.take_chat():
        chat.receive(incoming)
    for incoming in session.take_coop():
        handle_coop(incoming)
    battle_screen.expire_asks()   # (16b.5: asking to join times out even while paused)
    offer_invite()
    offer_challenge()
    offer_trade_ask()   # (16e)
    offer_party_ask()   # (20a)
    serious_play.update(session)   # (20.5a)
    if session.lost:
        return_to_title(save=False)
        toast.show(f"Disconnected: {session.lost}", ERROR_COLOR)
    elif (session.needs_agree and not rules_screen.visible and not confirm_menu.visible
          and not game.overworld.busy and game.state == "overworld"
          and game.transition is None):   # new rules: once you're free
        show_changed_rules()


def form_now():
    """The form you're in, in a world, or None."""
    world: Any = game.overworld
    return world.player.form if world is not None else None


# --- Main loop ---
key_repeat = KeyRepeat()   # (17b fix 1: holding Backspace keeps deleting, wherever you type)
pad = Pad()                # (19.5: controllers)


def menu_key(evt):
    """(19.5) In a menu, X goes back as Escape does (not while you type; a controller's B stops the typing)."""
    if evt.type != pygame.KEYDOWN or evt.key != pygame.K_x or chat.typing or char_menu.visible or not any_submenu_open():
        return evt
    if TextField.focused is None:
        return pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)
    if getattr(evt, "pad", False):
        TextField.focused.blur()
    return evt


while running:
    mouse_at = pygame.mouse.get_pos()
    game.time += dt
    audio.update(dt)

    if game.sample:   # a voice sample: a few blips in a row
        sample_path, blips, wait = game.sample
        wait -= dt
        if wait <= 0:
            audio.play_sfx(sample_path)
            blips, wait = blips - 1, 0.07
        game.sample = [sample_path, blips, wait] if blips > 0 else None

    for event in with_paste(key_repeat.feed(pad.feed(pygame.event.get()), dt, any_submenu_open(), pressed())):   # (19e fix 2: Ctrl+V)
        event = menu_key(event)   # (19.5)
        if event.type == pygame.QUIT:
            running = False
            continue
        if game.transition is not None and event.type in BUSY_EVENTS:
            continue   # (19b: nothing takes keys or clicks while the screen changes)

        if game.state == "menu":
            handle_menu_event(event)
        elif game.state == "overworld":
            handle_overworld_event(event)
        elif game.state == "battle":
            handle_battle_event(event)
        elif game.state == "patterns":
            handle_patterns_event(event)
        elif game.state == "enemies":
            handle_enemies_event(event)
        elif game.state == "battles":
            handle_battles_event(event)
        elif game.state == "transitions":   # (19c)
            handle_transitions_event(event)
        elif game.state == "testfight":
            handle_test_fight_event(event)
        elif game.state in ("rooms", "liveedit"):
            handle_rooms_event(event)
        elif game.state == "items":
            handle_items_event(event)
        elif game.state == "souls":   # (19f.2)
            handle_souls_event(event)
        elif game.state in ("shops", "liveshop"):
            handle_shops_event(event)
        elif game.state == "companions":   # (20c)
            handle_screen_event(event, companion_editor)
        elif game.state == "shoptest":
            handle_shoptest_event(event)
        elif game.state == "shop":
            handle_shop_event(event)
        elif game.state in ("vessel", "vesselsteps", "parts"):   # (19g.1, 19g.2)
            handle_screen_event(event, {"vessel": vessel_maker, "vesselsteps": vessel_steps, "parts": parts_editor}[game.state])
        elif game.state == "lookimport":   # (17b fix 1)
            handle_look_import_event(event)
        elif game.state in ("library", "drawface"):   # (18c)
            handle_screen_event(event, library_screen if game.state == "library" else face_editor)

    if game.transition is not None:
        game.transition.update(dt)   # (19b: it may change what's on screen, at its swap)

    screen.fill("black")

    rules_screen.tick(dt)
    if rules_screen.visible and rules_screen.mode == "edit" and game.session is not None and game.server is None:
        rules_screen.set_players(people_choices())   # (19f.3: the staff list came, or someone joined)
    pause_rules_button.enabled = pause_players_button.enabled = game.session is not None
    show_join_code()   # (19e fix 2)
    update_master()
    update_update_notice()   # (19f.3)
    pause_edit_button.enabled = live_can_edit()
    players_screen.tick()
    if game.state in ("overworld", "battle", "liveedit", "shop", "liveshop") and game.session is not None:
        update_session()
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
        if game.download is not None:   # (17a)
            if download_menu.visible:
                update_download()
            else:   # left some other way
                game.download.cancel()
                game.download = game.download_then = None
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
    chat.form = form_now()   # (19f.1.5: its faces)
    chat.update(dt)
    watch_screen_change()   # (19d fix 1: a quick fade from the screen before)
    if game.state == "overworld" and games_play.contest is not None:   # (19f.3)
        game.play_time += dt
        game.overworld.animate_others(dt)
        games_play.contest_update(dt, NoKeys() if chat.typing or any_submenu_open() else pressed())
        if games_play.contest is not None:
            games_play.contest_draw(screen)
        draw_menus(mouse_at)
        chat.draw_ui(screen)
    elif game.state == "overworld":
        paused = any_submenu_open()
        game.play_time += dt
        games_play.update(dt)
        if not paused:
            game.overworld.update(dt, NoKeys() if chat.typing or shop_setup.visible or table_open()
                                  else pressed())   # (16d, 16e: you stand still)
            if game.overworld.save_wanted and not game.overworld.busy:
                save_progress()  # a new room, or a script's {"do": "save"}
        elif game.session is not None:
            game.overworld.animate_others(dt)   # other players keep walking
        game.overworld.draw(screen)
        party_play.draw(screen)   # (20a: who wants which choice)
        companion_play.draw(screen)   # (20b: what companions say)
        chat.draw_world(screen, game.overworld)   # speech bubbles and "*" boxes
        games_play.draw(screen)   # (19f.3)
        serious_play.draw_sign(screen, small_font)   # (20.5c)
        if shop_setup.visible:   # (16d: /shop's screen, over the world, which goes on)
            shop_setup.update(dt)
            shop_setup.draw(screen)
        if trade_screen.visible:   # (16e: a trade, likewise)
            trade_screen.update(dt)
            trade_screen.draw(screen)
        if stakes_screen.visible:   # (20.5a)
            stakes_screen.update(dt)
            stakes_screen.draw(screen)
        draw_menus(mouse_at)   # (19d fix 1: the dimming and menus, fading out too)
        chat.draw_ui(screen)   # the chat log and the box you type in, over everything

    elif game.state == "battle":
        paused = any_submenu_open()
        game.play_time += dt
        if game.transition is not None:
            pass   # (19b: the battle waits for its intro to finish)
        elif not paused:
            game.view.update(dt, NoKeys() if chat.typing else pressed())
        elif game.view.shared:
            game.view.update(dt, NoKeys())   # co-op: the others don't wait for your menu
        elif game.session is not None:
            game.overworld.animate_others(dt)
        game.view.draw(screen)
        chat.draw_battle(screen)   # bubbles, and chat boxes in place of the flavor line
        draw_menus(mouse_at)   # (19d fix 1: the dimming and menus, fading out too)
        chat.draw_ui(screen)
        if not paused and game.view is battle_screen:
            battle_screen.draw_ask(screen)   # (16b.5: someone asking to join, over the chat's hint)

    elif game.state == "shop":   # (16d: a shop in the world; the world goes on underneath)
        paused = any_submenu_open()
        game.play_time += dt
        if not paused:
            shop_screen.update(dt)
        if game.session is not None:
            game.overworld.animate_others(dt)
        shop_screen.draw(screen)
        draw_menus(mouse_at)   # (19d fix 1: the dimming and menus, fading out too)
        chat.draw_ui(screen)

    elif game.state in ("patterns", "enemies", "battles", "testfight", "rooms", "liveedit", "items", "shops",
                        "shoptest", "liveshop", "lookimport", "library", "drawface", "transitions", "souls",
                        "vessel", "vesselsteps", "parts", "companions"):
        asking = any_submenu_open()
        editor_view = {"patterns": pattern_editor, "enemies": enemy_editor, "battles": battle_editor,
                       "testfight": battle_screen, "rooms": room_editor, "liveedit": room_editor,
                       "items": item_editor, "shops": shop_editor, "shoptest": shop_screen,
                       "liveshop": shop_editor, "lookimport": look_importer, "library": library_screen,
                       "drawface": face_editor, "transitions": transition_editor, "souls": soul_editor,
                       "vessel": vessel_maker, "vesselsteps": vessel_steps, "parts": parts_editor,
                       "companions": companion_editor}[game.state]   # (20c)
        if not asking:
            editor_view.update(dt, pressed())
        if game.state == "enemies" and not (enemy_editor.visible or enemy_editor.importer.visible):
            screen.fill("black")   # (the editor is away: a pattern's "Start from" shows over nothing)
        editor_view.draw(screen)
        draw_menus(mouse_at)   # (19d fix 1: the dimming and menus, fading out too)

    elif game.state == "menu":
        if any_submenu_open():
            for one_menu in submenus:
                one_menu.update(mouse_at)
        else:  # main buttons are hidden behind a submenu, so they can't be hovered
            pointed_at = title_cursor.mouse(mouse_at)   # (19.5)
            for main_button in main_buttons:
                main_button.update(pointed_at)
            title_cursor.show()

        screen.blit(main_menu_surface, (0, 0))
        title_rooms.update(dt)   # (20.5a fix 1)
        shown_label = version_over_rooms if title_rooms.draw(screen) else version_label
        screen.blit(shown_label, shown_label.get_rect(bottomright=(WINDOW_SIZE[0] - 14, WINDOW_SIZE[1] - 10)))

        if not any_submenu_open():
            if update_notice.button is not None:
                pygame.draw.rect(screen, (20, 16, 32), update_notice.button.rect.inflate(8, 4), border_radius=8)
            for main_button in main_buttons:
                main_button.draw(screen)
            title_cursor.draw(screen, "title")

        for one_menu in submenus:
            one_menu.draw(screen)

    draw_screen_fade()   # (19d fix 1)
    if game.transition is not None:
        game.transition.draw(screen)   # (19b: over everything but the toasts)
    toast.update(dt)
    toast.lift = max(chat.bottom_space(), (game.view if game.state == "battle" else battle_screen).bottom_space())   # (20.5a fix 1: over the party's boxes, too)
    toast.draw(screen)
    pygame.display.flip()
    # Capped so a long pause (a file dialog, dragging the window) isn't one giant frame
    dt = min(clock.tick(60) / 1000, 0.1)

if game.walk_test and game.walk_back is not None:
    game.overworld, game.character = game.walk_back   # (16c.5: a Walk around online: save the real one)
    game.walk_test = False
if game.state in ("overworld", "battle", "liveedit", "shop", "liveshop") or game.walk_back is not None:
    save_progress()  # closing the window mid-game keeps your progress
if game.state == "patterns":
    pattern_editor.keep_draft()   # closing the window in the editor keeps unsaved work as a draft
if game.state in ("patterns", "enemies", "battles", "testfight"):
    enemy_editor.keep_draft()     # (16a: the enemy editor's too, also from a test battle or a pattern it opened)
    battle_editor.keep_draft()    # (16b: and the battle editor's)
if game.state == "rooms" or game.walk_test:
    room_editor.keep_draft()      # (16c: the room editor's, also from Walk around)
if game.state in ("souls", "testfight"):
    soul_editor.keep_draft()      # (19f.2: the SOUL builder's, also from Try it)
if game.state == "vessel":
    vessel_maker.keep_draft()     # (19g.1)
if game.state == "parts":
    parts_editor.keep_draft()     # (19g.2: a part in the sprite maker)
if game.state == "items":
    item_editor.keep_draft()      # (16d: the item editor's and the shop editor's, also from Try it)
if game.state == "lookimport":
    look_importer.keep_draft()    # (18b: a look being drawn)
if game.state == "transitions":
    transition_editor.keep_draft()   # (19c: a transition being made)
if library_screen.client is not None:
    library_screen.client.close()   # (18c)
if game.state == "companions":
    companion_editor.keep_draft()   # (20c)
if game.state in ("shops", "shoptest") and shop_editor.server is None:
    shop_editor.keep_draft()
leave_online()
pygame.quit()
