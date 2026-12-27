<h1 align="center">♥ Linked Reality ♥</h1>

<p align="center">
  <b>A multiplayer roleplaying game in the style of DELTARUNE.</b><br>
  Build worlds, make your own characters, and fight (or spare) your way through them together.
</p>

<p align="center">
  <img alt="Python 3.13" src="https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="pygame 2.6" src="https://img.shields.io/badge/pygame-2.6-2E8B57">
  <img alt="Progress: step 20.5a of 20.5" src="https://img.shields.io/badge/progress-step%2020.5a%20of%2020.5-FFD700">
  <img alt="Status: in development" src="https://img.shields.io/badge/status-in%20development-orange">
</p>

<!-- A screenshot goes here once there's a good one, e.g.:
<p align="center"><img src="docs/screenshot.png" width="720" alt="Linked Reality"></p>
-->

```
* You feel a link to another reality.
* It fills you with determination.
```

---

## ✦ What it is

Linked Reality is a 2D roleplaying game you can play alone or with friends: on your own
network, or across the internet with a join code. Worlds are just folders of maps and
JSON files, so anyone can make one, and the game checks everything it loads, so worlds
from other people are safe to play.

## ✦ Features

| | What you get |
|---|---|
| 🗺️ **Worlds** | Rooms made in the game or in [Tiled](https://www.mapeditor.org/), warps, NPCs, triggers, music, and scripts with dialogue, choices, flags, items and stats |
| 🖌️ **Map maker** | Make rooms without Tiled (**Create > Maps**): open a map (one of your worlds), **New room** with a name and a size (empty, or a copy of any room), then paint it on the room editor's **Tiles** tab: layers (one can block the way or be drawn over the player), a tileset palette, Pencil, Rectangle, Fill, Eraser and Pick up (right-click), **Solid** for invisible walls (shown in red), always-solid tiles like water, and dragging an edge to change the room's size. Add tilesets from a picture or another map, keep areas of tiles as **stamps** for any map, and share stamps, tilesets and rooms as `.zip` files. Rooms stay Tiled files, so they open in both |
| 🧩 **Vessel maker** | A character put together from parts: seven races, hair, clothes, tails and extras, any colour for each, with walking and nine poses. The first one is made step by step, in the dark, with a voice that asks; after that it's one screen. A vessel can have a Light World and a Dark World outfit, and rooms change it as you walk in (19g.1) |
| ✂️ **Vessel parts** | Make hair, clothes, tails, hats and whole races of your own for the vessel maker, or a set with a body of its own. Draw a part three times, from the front, the side and the back, and the game puts it in every pose. In the game, or on a sheet in any art program; packs are shared as a file or in the library (19g.2) |
| ✏️ **Sprite maker** | Draw looks and tiles pixel by pixel in the game: **Draw** in the Look gallery (a look from nothing) or in the look importer (every facing of what's picked, battle poses too), and **Draw** by a tile in the map maker (or **Add tileset > Draw one**). Pencil, eraser, fill, line, rectangle, colour picker, select and move, mirror drawing, the last frame shown faintly, a picture to trace, frames to copy, zoom, undo, and the animation playing as you draw; pens of any size, square or round, with up to 8 saved; a palette saved with each look or tileset |
| 🧍 **Characters** | Your own characters with looks, voices, portraits and a bio; progress is saved per character and per world; export a character as a `.zip` to share it. Your looks, voices and portrait sets have a place of their own in **Create** too (18c) |
| 📚 **Library** | Share looks, tilesets, stamps, room templates, voices, portrait sets, bullet patterns, transitions and SOULs with everyone on your master server, and get what others shared (**Create > Library**, or **Library** in the Look gallery, the voice list and a room's Tiles tab): search, newest or most downloaded, previews, Update when there's a newer version, credit to whoever made it, reports, and tools for the server's owner (18c) |
| ⚔️ **Battles** | FIGHT, ACT or MAGIC, ITEM, SPARE and DEFEND with a timing bar, TP and mercy; bullet patterns as files, including blue and orange bullets. Hits flash and shake, damage pops out in the attacker's SOUL colour, HP and TP bars slide, and big hits shake the screen (19d) |
| ❤️ **The SOUL** | Your SOUL in one of seven colours or your own (**SOUL** in the character editor). Attacks can put it in a state: blue (gravity and jumping), green (a shield), yellow (shooting), magenta (lines), orange (can't stop) or cyan (hops), shown by its outline, with platforms and switches in the box (19a) |
| ✨ **Humans and monsters** | Every character is one or the other. Humans have **Unleash** and the ability of their SOUL's colour, one for each of the seven; monsters pick two elements out of nine for their **MAGIC**, and their SOUL is white and upside down. Enemies can be weak to elements or resist them, and get **TIRED** (19f.1) |
| 💜 **SOUL builder** | Pick a colour of your own for your SOUL and build the ability that goes with it: healing, damage, attack and defence, TIRED and mercy, a faster, smaller or shielded SOUL, for one or for everyone, with drawbacks that make it cheaper. The game works out what it costs. Keep SOULs in **Create > SOULs**, try them on two dummies, and share them (19f.2) |
| 🎥 **Cutscenes** | Scripts and the room editor's pages walk people about (online, everyone in the room sees them), move the camera, fade, flash and shake the screen, play transitions and effects, and each door or warp can pick its own transition (19e) |
| 🎬 **Transitions** | The screen changes with style: battles start the DELTARUNE way (the party jumps to its spots, the enemy you walked into slides in) or the UNDERTALE way (the heart blinks on you and flies to FIGHT), and end by jumping back. Fades, a closing circle, blinds, diamonds and pixelating for warps. Each world picks its own, a battle can pick another (19b), and you can make your own in the game (**Create > Transitions**): layers on a timeline, keys you drag, curves, pictures and sounds, played between the world's own rooms and battles as you work (19c) |
| ✨ **Effects** | Sparkles, dust and smoke: placed in rooms (going on for everyone there), played in transitions, and set in bullet patterns along with screen shakes and flashes (19d). Menus slide in and fade out with a heart gliding to the button you point at, messages and speech bubbles pop in, screens fade into each other, and a bobbing Z shows what you can talk to (19d fix 1). **Settings > Animations** turns the motion off |
| 🤝 **Together** | Co-op battles (others nearby can ask to join yours) and friendly one-on-one battles between players |
| 🩸 **Serious fights** | On a server, two players who both say yes fight over something: an item from each side, and money both put in. Lost HP stays lost. The winner spares the other, or finishes them and gets it all, and everyone's record shows. The server runs the fight and decides what hits (20.5a). Party against party too, up to three a side, with companions in the places left (20.5b). In rooms a world marks, players can attack each other without asking (20.5c) |
| 🎨 **Pattern editor** | Make bullet patterns in the game: a timeline, a live preview, test them with your own heart, fairness warnings; use them as your own attacks |
| 👾 **Enemy and battle editors** | Make a world's enemies (**Create > Enemies**): stats, looks (import a sprite sheet), attacks, words, ACTs with effects, item drops, sounds and music, balance warnings. Put them in battles (**Create > Battles**) with allies, a background, music and their own rules. Fight either straight away. A battle with no music of its own (nor its enemies) plays the game's battle music, or the world's own `music/battle` (19e fix 1) |
| 🏠 **Room editor** | Fill a world's rooms in the game (**Create > Maps**, then a map's rooms): people with pages, choices and effects, signs, chests, doors (locked ones too), spawn points, triggers, enemies to bump into, walls and decorations. Drag them into place, pick looks from a sprite library, change what was made in Tiled without touching the map, and walk around the room to try it |
| 🚪 **Travel doors** | A door that lists the world's areas, with how many players are in each, and takes you to that area's own door. An area is a group of rooms; doors can be locked, and a world picks whether areas you haven't been to are named or "???" (19f.3) |
| 🎯 **Games at signs** | On a server, press **Z** at a game's sign to start one or join: a **dodge contest** (everyone's heart in one box, the same bullets, faster and faster), **musical chairs**, and **hide and seek** in a whole area, hiding in bushes or looking like a pot. Winners go on the sign's scoreboard (19f.3) |
| 📍 **Live placing** | On a server, place things while you play: **/place** puts one in front of you, and staff can **Pause > Edit this room**. Everyone sees changes at once. **F** on a placed thing to edit, move, remove or report it, **/unstuck** if you're stuck, and each room's last 20 saves can be put back. The rules say who may place: off, staff, or everyone |
| 🎒 **Items** | Make a world's items in the game (**Create > Items**): healing, weapons, armor and key items, what they're worth, and what using one does |
| 🛒 **Shops** | DELTARUNE-style shops (**Create > Shops**): what they sell and for how much, stock that refills, what they buy back, talk topics and the shopkeeper's lines, a background and music. Put the shopkeeper in a room with the room editor, and try a shop as any character with pretend money |
| 🏪 **Player shops** | On a server, **/shop** opens your own shop: sell from your bag and buy from others at your prices. Others press **Z** on you to shop; every sale is checked by the server and both games. The rules say who may open one: off, staff, or everyone |
| 🤝 **Trades** | On a server, press **Z** on someone and pick **Trade** (or type **/trade** and their name): both put items and money on the table, both confirm, and the server swaps them, checked by both games. **Settings > Chat** says who may ask you; the rules say who may trade |
| 👥 **Parties** | On a server, press **Z** on someone and pick **Invite to party** (or type **/party** and their name): up to three players walk in a line, go through doors together and start battles together. Talks and cutscenes can be for the whole party, with choices the party votes on or its leader picks. **C > PARTY** is the party screen (20a) |
| 🤖 **Companions** | Characters a world's story sends along: they walk behind their player, are in every battle, level up, wear equipment, comment on rooms, and can be talked to with **Z**. Up to two at a time, the rest wait in reserve. On a server others see them too, and a player can act as one: walk as them, talk as them, or let a friend do it (20b). **Create > Companions** makes them for a world, and companions of your own, with a look and words you choose, to bring into any world that takes them (20c) |
| 🌐 **Multiplayer** | Host or join on your network or online: join codes, a public game list, a relay when routers get in the way; a warning before you join a server on another version of the game |
| 📥 **World downloads** | Join a server whose world you don't have and the game offers to download it (after a small change, only what changed). Downloaded worlds are kept apart from your own, checked before they're used, and listed in **Worlds**; hosts can turn sharing off in the rules |
| 📦 **Sharing by hand** | One **Import** for everything (**Create > Library > Import**, or drop the file on the window): worlds, characters, patterns, enemies, battles, shops and transitions are told apart by what's inside, and you're asked which of your worlds it goes into. Export a whole world as one `.zip`, or a shop with its items. **Worlds > Duplicate** makes any world (built-in or downloaded too) into one of your own to change |
| 💬 **Chat** | In-character speech bubbles and text boxes, OOC, `/me`, whispers, private messages and dice rolls |
| 🛡️ **Servers** | Rules players agree to, limits on looks, items, stats and battles, staff roles, reports, mutes, kicks and bans. When players act as the world's own characters, those can hide, or step aside while their player is online (19f.3) |

## ✦ Getting started

You need **Python 3.13** or newer.

```bash
pip install pygame          # or: uv sync
python main.py              # or: uv run main.py
```

### Where your data is kept

Your settings, characters, saves, worlds and player ID are kept in **one folder that
every version of the game uses** (18a fix 1), so a new version finds them with nothing
to copy:

| System  | Folder                                              |
|---------|-----------------------------------------------------|
| Windows | `%APPDATA%\Linked Reality`                           |
| Mac     | `~/Library/Application Support/Linked Reality`      |
| Linux   | `~/.local/share/linked-reality`                     |

**Settings > Your data** shows the folder, opens it, and brings in an older version's
data (pick its game folder or drag it onto the window: nothing you have is replaced).
The first time a version uses the shared folder, it offers to bring in the newest
older version it finds beside it. If the game ever crashes, what happened is written to
`crash.log` in that folder.

To keep a copy's data to itself (two copies on one PC, or a USB stick), make an empty
`UserData` folder beside it: a copy with one uses that, as before 18a fix 1. Test
copies always use their own. Never share or commit `identity.json`: it's your private
key (`UserData/` is in `.gitignore`).

### Playing on a Mac

Download the Mac zip from the repo's **Releases** page: **Apple chip** for M1 and newer,
**Intel** for older Macs. Unzip it and drag `Linked Reality.app` into Applications.
The game isn't signed by Apple (that costs money every year), so the first time it
says it couldn't be checked: click **Done**, then **System Settings > Privacy &
Security > Open Anyway**, once. After that it opens like any other app. The
`Read me.txt` in the zip says the same, step by step.

Or, from Terminal (this way the Mac doesn't ask; it works while the repo is public):

```bash
cd ~/Downloads && curl -LO https://github.com/Rayiscool1234/Linked-reAlity/releases/latest/download/Linked-Reality-Mac-Apple-chip.zip && ditto -x -k Linked-Reality-Mac-Apple-chip.zip . && open .
```

(For an Intel Mac, change both `Apple-chip` to `Intel`.) Wherever the game says Ctrl,
Cmd works too.

### Playing on Windows or Linux without Python

The **Releases** page has ready-made zips too: `Linked-Reality-Windows.zip` (unzip it and
double-click `Linked Reality.exe`; if Windows says it protected your PC, click **More
info**, then **Run anyway**) and `Linked-Reality-Linux.zip`, for 64-bit PCs with a Linux
from 2024 or newer (Ubuntu 24.04, Debian 13, Fedora 40...). On Linux, unzip it, open a
terminal in the folder and run `./"Linked Reality"`. Each zip's `Read me.txt` says more.

### Making a release

A release is one folder people unzip and run: no Python, no install, no `.py` files.
Build it on the system it's for (on Windows for Windows players):

```bash
uv add --dev pyinstaller                 # once (or: python -m pip install pyinstaller)
python release/build_release.py --check  # shows what would go in; builds nothing
python release/build_release.py          # asks, then makes release/Linked Reality <version>.zip
```

It holds `Linked Reality.exe` with its `_internal` folder, `Assets/`, `Fonts/`, `Worlds/`,
a `Read me.txt` for players and a `licences/` folder. `UserData/` is never in it: each
player's game keeps its data in the shared folder above. The build stops if it finds
anything private (like `identity.json`) or any of the game's source code in what it made.
Unzip the result somewhere new and play it before sharing it. The font's licence
(CC BY-NC-SA 3.0) means a release may not be sold.

**GitHub builds every version at once** (19c), so you don't need a Mac or a Linux PC:
on the repo's page, **Actions > Build the game > Run workflow > Run workflow**. About
ten minutes later the four zips (Windows, Linux, Mac with an Apple chip, Mac with an
Intel chip) are at the bottom of that run's page, under **Artifacts**: each downloads as
the zip itself. Tick *Put them on the Releases page too* to also put them on the
Releases page as that version, once all four are built (if one fails, the others are
still there to download, and nothing goes on the Releases page). It runs the same
`release/build_release.py` on each (`.github/workflows/main.yml`), and it's free while the
repo is public. Try a new one (or have someone try it) before sharing it.

Sometimes GitHub has no computer free for one of them (mostly the Mac with an Apple chip), and
the run fails after 15 minutes. **Try the build again** (`.github/workflows/retry.yml`) sees that
and starts the missing ones again by itself, up to 8 tries in all, so there's nothing to click.
A build that fails for any other reason is left alone.

## ✦ Controls

| Key | Controller | In the world | In a battle | In menus (19.5) |
|---|---|---|---|---|
| **Arrow keys** / **WASD** | Left stick, D-pad | Walk | Pick a command; move your heart | Move the heart; pick a row; change a slider or a < choice > |
| **Z** / **Enter** | A | Talk, confirm; on a server, trade with, shop with or challenge another player | Confirm, hit the timing bar | Press what the heart is on |
| **X** / **Shift** | B / X | Hold to run, skip text | Go back | X: go back |
| **Page Up** / **Page Down** | Shoulder buttons | | | The category beside this one |
| **T** | | Chat (**/** starts a command) | Chat | |
| **L** | | Chat log | Chat log | |
| **C** | Y | Character menu | | |
| **E** | Back | Poses and forms (17c), and **Flip** to mirror the poses | | |
| **Q** | | Hide and seek: look like an object, or like yourself again (19f.3) | | |
| **F** | | In a pose: flip it, left to right. Otherwise, on a server: edit, move, remove or report the placed thing in front of you | | |
| **Esc** | Start | Pause | Pause | Go back |

**Menus** (19.5) are sorted into categories, one shown at a time. Lists all have the same ones, in the
same order: **This look** (or enemy, world...: what to do with the one you picked), **New**, **Share** and
**Files**; what you use most (**Play**, **Choose**, **Back**) is always at the bottom. The mouse works
everywhere, and so do keys and a controller: a heart shows where you are once you use them, and moving the
mouse takes over again. On a box, **Z** starts typing and **Up** or **Down** leaves it. A question starts on
the answer that does nothing. The editors and the library still need a mouse, and typing needs a keyboard.

Typing anywhere (names, bios, chat, the editors): hold **Backspace** to keep deleting.
In names, bios and chat, **Ctrl+Backspace** deletes a whole word. **Ctrl+V** pastes, **Ctrl+C**
copies what's in the box and **Ctrl+X** takes it out (19e fix 2).

<details>
<summary><b>Pattern editor keys</b></summary>

| Key | Does |
|---|---|
| **Space** | Test the pattern with your own heart |
| **Ctrl+Z** / **Ctrl+Y** | Undo / redo |
| **Ctrl+C** / **Ctrl+V** / **Ctrl+D** | Copy, paste, duplicate a spawner |
| **Delete** | Remove a spawner (or the picked effect) |
| **Ctrl+S** | Save |
| **Arrow keys** | Nudge the picked spawner |
| **Right-click** | On the Effects row: remove a shake, flash or effect (19d) |

</details>

<details>
<summary><b>Enemy and battle editor keys</b></summary>

| Key | Does |
|---|---|
| **Ctrl+Z** / **Ctrl+Y** | Undo / redo |
| **Ctrl+S** | Save |
| **Shift+Enter** | A new line, while typing a text |
| **Space** | Stop an attack's preview |
| **Esc** | Back (stop a preview, or leave the editor) |

Drag a PNG onto the window: in the enemy editor it becomes a look; in the battle editor, the background
(it covers the top of the battle, and its bottom edge's colours go on below it).

</details>

## ✦ Playing together

**Host** from the title screen: friends on the same network see your game in their list.
Through the master server you also get a join code to share (**Esc > Copy join code**), and
can choose to be on the public list.

**Join** from the title screen: pick a game on your network, type a join code, or type an
address like `192.168.1.20:7777`.

The game finds the master server by itself: **Settings > Online > Master server** is on **Automatic**,
so there's nothing to type (19e fix 2). When it starts, it reads the address from
[`master.txt`](master.txt) here on GitHub, and it remembers the last one for when it can't.
**My own** uses the address you type instead, and **Off** uses none (then nothing is looked
up either). It works while this repository is public. The game brings its own list of the
certificate authorities that https sites are checked with (`Assets/certificates.pem`), so it
also works on a new Windows PC, which knows only a few (19e fix 3).

<details>
<summary><b>An always-online server</b></summary>

A world can run on its own, without a game window:

```bash
python server.py --world sandbox --name "My server" --data server_data
```

| Option | What it does |
|---|---|
| `--port 7777` | The port to listen on |
| `--max 16` | Most players at once |
| `--master <address>` | A master server, to get a join code (`auto`: the one the game finds by itself) |
| `--listed` | Appear on the master's public list |
| `--upnp` | Ask the router to open the port |
| `--owner <player id>` | Who owns it (**Settings > Online > Copy my player ID**) |
| `--no-lan` | Don't show up on the local network |

A server keeps what was placed on it live in `live/` in its data folder, in the same
format as a world's `placed/` folder, so it can be copied into the world by hand. When you
host from the game, **Create > Maps > (your world) > New > From the server** copies it into your world.

The master server and relay (join codes, the public list, connections through strict
routers, and the library) are set up as described in [`Deploy/SETUP.md`](Deploy/SETUP.md).

</details>

## ✦ Making your own

A world is a folder in `Worlds/` (or `UserData/worlds/` for ones you add):

```
my_world/
├── manifest.json        name, author, version, where you start
├── rooms/               one Tiled map (.tmj) per room (made in Tiled or with Create > Maps)
├── placed/              what the room editor placed in each room (laid over its map)
├── tilesets/            what the maps are drawn with
├── sprites/             NPC and enemy looks (.png + .json)
├── looks/               looks for players: whoever has the world can wear them (19f.1.5)
├── dialogue/            scripts: what happens when you talk or step somewhere
├── enemies/             one .json per enemy (or make them with the enemy editor)
├── companions/          one .json per companion (or make them with the companion editor, 20c)
├── battles/             which enemies fight together (or make them with the battle editor)
├── patterns/            bullet patterns (or make them with the pattern editor)
├── bullets/             pictures for bullets
├── shops/               one .json per shop (or make them with the shop editor)
├── transitions/         (19b) the world's own transitions, and their pictures
├── items.json           what can be carried (or make them with the item editor)
├── stats.json           extra stats
└── music/  sounds/  faces/  voices/  backgrounds/
```

A track in the world's `music/` with the same name as one of the game's replaces it in that world: `music/battle.ogg` becomes the world's battle music (19e fix 1).

**Your own music (19f.1.6):** put a `menu.ogg` (the title screen) or a `battle.ogg` (every battle
without music of its own) in `UserData/music/` and it plays instead of the game's, on your computer
only. Nobody else hears it, and it never goes into Git or a release. `.wav` and `.mp3` work too;
take the file out and the game's own is back the next time you start it.

Every format is explained at the top of the file that reads it:

| To learn about | Read |
|---|---|
| Worlds and how to build rooms in Tiled | [`worlds.py`](worlds.py) |
| What the room editor places in rooms | [`placelib.py`](placelib.py) |
| Rooms, tilesets and stamps made in the game | [`maplib.py`](maplib.py), [`stamplib.py`](stamplib.py) |
| Placing things live on a server | [`liveplace.py`](liveplace.py) |
| Areas, travel doors, and which battles a room has | [`areas.py`](areas.py), [`travelmenu.py`](travelmenu.py) |
| Games at signs | [`games.py`](games.py), [`gamesplay.py`](gamesplay.py), [`contest.py`](contest.py) |
| Vessels: the parts, a vessel as a look, the maker, and the first time | [`vesselset.py`](vesselset.py), [`vessels.py`](vessels.py), [`vesselmaker.py`](vesselmaker.py), [`vesselsteps.py`](vesselsteps.py) |
| Vessel parts: packs, following the body, sheets and colours, the list, and the editor | [`vesselpacks.py`](vesselpacks.py), [`vesselrig.py`](vesselrig.py), [`vesseldraw.py`](vesseldraw.py), [`partsmenu.py`](partsmenu.py), [`partseditor.py`](partseditor.py) |
| The world's characters players act as | [`people.py`](people.py) |
| The "newer version" line on the title screen, and the rooms it shows | [`updatenotice.py`](updatenotice.py), [`titlerooms.py`](titlerooms.py) |
| Scripts, conditions and actions | [`events.py`](events.py), [`gamestate.py`](gamestate.py) |
| Dialogue, faces and voices | [`dialogue.py`](dialogue.py), [`textmarkup.py`](textmarkup.py) |
| Items and stats | [`items.py`](items.py), [`stats.py`](stats.py) |
| Shops | [`shoplib.py`](shoplib.py) |
| Players' shops on a server | [`playershops.py`](playershops.py) |
| Trades between players | [`trades.py`](trades.py) |
| Friendly battles, and their rules | [`duel.py`](duel.py), [`duelrules.py`](duelrules.py) |
| Serious fights: the server's side, the game's, the stakes, and the fight on the screen | [`serious.py`](serious.py), [`seriousplay.py`](seriousplay.py), [`stakesscreen.py`](stakesscreen.py), [`seriousscreen.py`](seriousscreen.py) |
| Rooms where players can attack each other, and who's safe there | [`attacks.py`](attacks.py) |
| ...between two sides: the rules, the server's side, and the screen | [`partyduel.py`](partyduel.py), [`partyfight.py`](partyfight.py), [`partyfightscreen.py`](partyfightscreen.py) |
| Parties | [`parties.py`](parties.py), [`partyplay.py`](partyplay.py) |
| Companions | [`companions.py`](companions.py), [`companionplay.py`](companionplay.py), [`companionrelay.py`](companionrelay.py) |
| The companion editor (Create > Companions), and where companions of your own are | [`companionlib.py`](companionlib.py), [`companioneditor.py`](companioneditor.py), [`companionmenu.py`](companionmenu.py) |
| Sharing a server's world, and downloaded worlds | [`worldshare.py`](worldshare.py), [`downloads.py`](downloads.py) |
| What the one Import recognises, and how | [`importer.py`](importer.py) |
| Making a release, and crash reports | [`release/build_release.py`](release/build_release.py), [`crashlog.py`](crashlog.py) |
| Enemies and battles | [`battle.py`](battle.py) |
| Humans, monsters and their abilities | [`abilities.py`](abilities.py) |
| Abilities you build, what they cost, and SOULs | [`builtabilities.py`](builtabilities.py), [`soullib.py`](soullib.py), [`souleditor.py`](souleditor.py), [`soulsmenu.py`](soulsmenu.py) |
| Bullet patterns | [`patterns.py`](patterns.py) |
| The SOUL's colours and states, platforms and switches | [`soulstates.py`](soulstates.py), [`bullets.py`](bullets.py) |
| Transitions, and the curves things move along | [`transitions.py`](transitions.py), [`tween.py`](tween.py) |
| Effects (sparkles, dust, smoke), shakes and bouncing numbers | [`effects.py`](effects.py) |
| The transition maker (Create > Transitions) | [`transitionlib.py`](transitionlib.py), [`transitioneditor.py`](transitioneditor.py), [`transitionmenu.py`](transitionmenu.py), [`transitionpreview.py`](transitionpreview.py) |
| Sprites and animations | [`sprites.py`](sprites.py) |
| Character looks from pictures (the look importer) | [`lookimport.py`](lookimport.py) |
| Sharing finished looks (Import, Export) | [`lookshare.py`](lookshare.py) |
| Portrait sets | [`portraitsets.py`](portraitsets.py) |
| Faces inside a look, and looks from your worlds | [`lookfaces.py`](lookfaces.py), [`worldlooks.py`](worldlooks.py) |
| Finding the master server by itself | [`masterfind.py`](masterfind.py), [`master.txt`](master.txt) |
| The library on the master server | [`library.py`](library.py), [`libraryscreen.py`](libraryscreen.py) |
| Server rules | [`serverrules.py`](serverrules.py) |

The `sandbox` world in `Worlds/` is a small working example of all of it.

### Your own look

In the character editor, press **Look > Look**, then **New > Import** (or drag a `.png`, a `.zip` of
pictures or a folder of pictures onto the window). Set the frame size, then click the
frames for walking down, left, right and up. Standing still uses the first walking
frame unless you pick others; right is optional (it's left, mirrored), and so is sitting.

- **The template:** [`Assets/look_template.png`](Assets/look_template.png) is a see-through
  sheet to draw on: 4 rows (down, left, right, up) of 4 frames, each **20 x 38** pixels.
  Its magenta guide lines (`#FF00FF`) disappear on import, and **Rows** fills in walking
  in one click.
- **Sizes:** any size works (the Default look is 16 x 28), but everyone is drawn at the
  same zoom, so a bigger frame is a bigger character. Art drawn doubled (every pixel a
  2 x 2 block) is found by itself: **Drawn at 2x** shows it at half size.
- **Separate pictures:** PNGs only, up to 1,000 (17c fix 1; it was 64), each up to
  512 x 512. Name them like `walk_down_1.png`, `walk_left_1.png`, `sit_up.png`,
  `run_right_2.png`... and they fill themselves in; `battle_fight_1.png` is a battle pose
  (`battle_fight_ready.png` its ready picture), and any other word (`wave_1.png`) is a pose
  of that name. A folder inside the `.zip` or folder makes a form with its name (`Dark
  World/walk_down_1.png`). A GIF has to be saved as one PNG per frame first.
- **DELTARUNE's own names (17c fix 1):** pictures named the way DELTARUNE names them fill
  themselves in too, for any character: `spr_krisd_dark_0.png` is walking down (`l`, `r`
  and `u` the other facings), `spr_krisb_attack_3.png` a battle pose (attack is Fight,
  defeat is Down, spell is Magic), `spr_krisb_attackready.png` Fight's ready picture, and
  other words are poses (`spr_krisb_pirouette`, `spr_krisr_kneel`). The `dark` ones are
  Normal and the rest a *Light World* form; **Make Normal** on a form swaps them.
  `spr_headkris` (the battle box's heads) is left out for now.
- **Big sheets (17c fix 1):** the sheet opens at a size you can see the frames at; the
  mouse wheel scrolls it, and **Ctrl+wheel** or **+** and **-** zoom.
- **Background:** a solid background colour (the top-left pixel) can be removed.
- **Poses (17c):** **+ Add a pose**, call it anything (wave, dance, sleep...), click its
  frames. A pose faces every way or has four facings, and plays once or repeats until you
  move. Up to 32 (17c fix 1; past 16 the **E** menu has a second page: Left and Right),
  played from the **E** menu or with `/name` in chat; others see them. **F** flips the pose you're in,
  left to right, and **Flip** in the **E** menu does it for all of them until it's off again
  (20.5a fix 3; others see it if the server is on that version too).
- **Forms (17c):** other ways your look can look (an outfit, a transformation), with
  their own walking, standing, running, sitting and battle poses on the same sheet. Add
  one with **+ Add a form**, any name, up to 8; anything left empty uses Normal's.
  **Make Normal** (17c fix 1) swaps a form with Normal. Pick one in the **E** menu (or
  `/form name`); it lasts until you pick another or leave the world. Others see it on
  servers running 17c or newer.
- **Battle poses (17c):** how you look in battles, facing right: Standing, Intro, Fight,
  ACT (also Spare), Magic, Item, Defend, Hurt, Down and Victory. Each is optional (a
  missing one is battle Standing, then plain standing). They have their own frame size:
  set it, or press **Add a picture below...** (or drop a `.png` on the importer) to put a
  sheet of them under yours. [`Assets/battle_template.png`](Assets/battle_template.png)
  has the ten in order, 48 x 48 each, and **Fill in order** fills them in one click.
- **Ready pictures (17c fix 1):** Fight, ACT, Magic and Item can each have one, held from
  choosing the action until it plays, as in DELTARUNE (holding the sword up through the
  attack bar). Each is optional: without one you just stand. Separate battle pictures
  stand at the bottom left of their frames, so ones of different widths line up.

The look is saved in `UserData/sprites/`. **Make own** copies it into the character, so it
travels with them to servers.

### The vessel maker (19g.1)

**New > Make one** in the character picker asks: make a vessel, or pick a look you have. A new character's
vessel is made step by step: a voice in the dark asks for its race, colours, hair, clothes, tail
and an extra, then its name. **Left** and **Right** (or the mouse) and **Z** pick, **X** goes back,
and **Tab** skips to the one screen with what you have. The character editor comes next, with the
name, the look, and human or monster filled in; you can change all three.

**Vessel** in the Look gallery opens the one screen for a new look, and **Edit** on a vessel asks:
**Its parts** opens it there again, **Draw on it** opens its pictures in the look importer.

- **Tabs:** Race, Hair, Top, Bottom, Tail and Extras. Click a tile to wear it. Extras go together,
  and any race can have any tail.
- **Colours:** every part has its own, from the row of colours, the three bars or a code like
  `#f07a3a`. Shading comes by itself. A race's own colours are under **Comes in**.
- **Random** makes up somebody new. **Ctrl+Z** and **Ctrl+Y** undo and redo.
- **Poses:** sit, slouch, nap, wave, cheer, laugh, sad, shrug and dance come with every vessel, and
  three faces for when it talks. Faces you draw or add yourself (**Portraits**, below) stay when its parts
  change.
- **Two outfits:** **Add a Dark World outfit** dresses it a second time. They're two forms of one
  look, *Light World* and *Dark World*.

**Light World and Dark World rooms:** the room editor's **Room** tab has **World**. Coming from the
other world, everyone whose look has a form of that name is put in it, vessels or not. A form you
pick by hand (the **E** menu, `/form`) stays until you change worlds. In Tiled it's a string property
`world` on the map: `light` or `dark`.

A vessel is an ordinary look in `UserData/sprites/`, so sharing, exporting and playing with older
versions work as always. What it's made of is kept in its `.json`. The parts are grey pictures in
[`Assets/Vessels/starter`](Assets/Vessels/starter); [`vesselset.py`](vesselset.py) says how they work.

### Vessel parts of your own (19g.2)

**Create > Vessel parts** has your packs of parts. **New > Make one** asks which kind:

- **Parts** go on the game's body: races (a face, and ears or horns), hair, tops, bottoms, tails and extras.
- **A whole set** has a body of its own, and everything in it is drawn for that body. In the vessel
  maker it's under the game's races, on the **Race** tab.

The editor is the vessel maker's screen, with the pack's parts in the tabs. **New** starts from
nothing, and **Start from the game's** copies one of the game's own to change. Everything is saved
as you go.

**Drawing a part.** **Draw** opens the sprite maker over the body: from the front, the left and the
back. That's all it needs: the game puts it in all 25 poses and directions. Sleeves go with the arms,
hair and hats with the head, trousers with the legs. For an extra, **Goes** says where it belongs (on
the head, the face, the body, the back...), and for a bottom, **Moves** makes it hang like a skirt.
**Draw this pose** draws the pose on the left by hand, starting from what the game made of it, and
**Automatic** goes back. Leave the top 6 rows empty if you can: a cheer jumps that high, and what
goes over the edge isn't shown.

**In an art program.** **Save a sheet** makes a `.png` with a place for each kind of part and the body
faintly in it. Draw over the body, pixel for pixel (the picture may be 2, 3... times bigger), save it as a
`.png`, and **Read a sheet** or drop it on the window. A sheet you read again changes the parts it
made. Dropped on the list or the title screen, it's a new pack.

**Colours.** Draw in the colours you like. The game finds up to four in a part, each with its shades,
and those can be picked in the vessel maker; dark outlines and anything else stay as they are. **Keep as
drawn** turns that off for a part, **Find its colours** does it again. In the sprite maker, the
palette starts with those four and their shades.

**A whole set** needs its body first: standing and two steps, three ways, nine pictures. Tops and
bottoms have the same nine, the rest three. The other poses are up to you (**Draw this pose** on the
body): poses a set doesn't have, its vessels go without.

**Sharing.** **Export** makes a `.zip`, **Import** or dropping one brings it in, and the library has
**Vessel parts** (the master server needs 19g.2 for that, see [`Deploy/SETUP.md`](Deploy/SETUP.md)). A pack keeps its
maker's name, and a look made with someone's parts credits them when it's shared. Everyone sees a
vessel made with a pack, also in older versions; only changing its parts needs the pack. A newer
version of a pack asks before it takes the old one's place.

Packs are folders in `UserData/vessels/`; [`vesselpacks.py`](vesselpacks.py) says what's in them, and
[`vesselrig.py`](vesselrig.py) how a part follows the body.

### Faces in a look, and looks from your worlds (19f.1.5)

- **Looks from worlds:** the Look gallery also lists the looks in the worlds you have
  (made, imported or downloaded from a server), each with its world's name. **Choose** and
  **Save** give the character its own copy, so it goes with them everywhere; nothing to
  import.
- **Faces come with the look:** a look can carry its portraits, up to 64 of them (32 for
  people on an older version), in the look's own picture. Wearing the look is enough to have
  them. Each form can have its own: chat shows the faces of the form you're in.
- **A character's own faces come first:** the ones in their portraits folder are used instead
  of the look's. In **Portraits**, **Put in the look** moves them into the look (`happy` for
  Normal; `wolf-happy` for the form `wolf`), and **Use a set > The look's own** goes back to
  the look's.
- **In the importer:** pictures called `face_happy.png` and so on become the look's faces (in
  a form's folder: that form's). **Edit** and **Export** keep a look's faces.
- **Forms with poses of their own:** a form's poses are in the **E** menu while you're in it,
  and a look can name its Normal ("Dark World").

In a look's `.json` that is `"portraits": {"happy": [x, y, width, height]}`, at the top and in a
form (or `"portraits": "wolf"` there: the same faces as that form), and `"normal_name": "Dark World"`.

### The sprite maker (18b)

Draw looks and tiles pixel by pixel, without another program.

- **A look from nothing:** **Draw** in the Look gallery asks how big a frame is
  (**20 x 38**, the template's size, or **32 x 48**), then opens on walking down. Draw down,
  then press **Left**, **Right** and **Up** for the other facings; **Done** puts the frames
  on the sheet in the template's rows, and **Save** makes the look as usual.
- **In the look importer:** pick anything (walking, standing, a pose, a battle pose) and
  press **Draw** beside Speed: you draw every facing of it, and new frames go in empty spots
  on the sheet (it grows when there are none). Battle poses get a grid of their own, twice
  the frame size, the first time. A look drawn at 2x is drawn at its own size.
- **Tiles:** in a room's **Tiles** tab, pick a tile and press **Draw** beside it. **New**
  adds tiles (the tileset's picture gets taller), and **Done** saves the tileset straight
  away, for every room of the map. **Add tileset > Draw one** makes an empty tileset to
  draw on. Built-in maps are look-only: duplicate the world in **Worlds** first.
- **Tools:** Pencil (**B**), Eraser (**E**), Fill (**G**), Line (**L**), Rectangle (**R**,
  hold Shift for a filled one), Picker (**I**; right-click picks a colour with any tool) and
  Select (**S**: drag a box, then drag it to move it). **M** draws mirrored (left and
  right, top and bottom, or both), **O** shows the last frame faintly, **H** and **V** flip,
  and **Choose...** under *Trace a picture* (or a `.png` dropped on the window) puts a
  picture faintly underneath to draw over.
- **Pens:** any size from 1 to 32 (`[` and `]`, **Ctrl+wheel**, the bar, or type it),
  square or round. **Save pen** keeps up to 8 to pick again, in every look and tile;
  right-click one to forget it.
- **Colours:** hue, saturation and brightness bars, or type one like `#ff8800`. **+ Add**
  puts it in the palette, saved with the look or tileset; right-click a colour to take it
  out.
- **Frames:** **New**, **Copy** (the same frame again, to change a little) and **Delete**;
  **Left** and **Right** arrows move between them. **Ctrl+C**, **Ctrl+X** and **Ctrl+V**
  copy, cut and paste a selection (or the whole frame), also onto another frame. The
  preview plays the animation (for tiles: the tile repeated, to check its edges).
- **Undo** (**Ctrl+Z**) and **Redo** (**Ctrl+Y**); the wheel zooms, the middle button or
  **Space**+drag moves the picture. **Done** (**Ctrl+S** or **Enter**) keeps the drawing,
  **Cancel** (**Escape**) asks first. Closing the window while drawing keeps a draft, and
  the game offers it the next time you press **Edit** or **Draw**.

**Sharing looks (17c):** **Export** in the gallery makes a `.zip` (in `UserData/exports`)
to send; anyone can drop it on the window, or press **Import**, to add it to their looks
(a `.zip` or folder with a look's `.json` and `.png` works too). **Edit** opens one of
your looks in the importer again, to add poses or forms later.

**Looks online (17c fix 1):** a look can be up to 1 MB (its `.json` and `.png` together)
to be sent to other players; it was 256 KB. Between copies of 17c fix 1 or newer it goes
in small pieces, so moving and chat keep going while it arrives. Players on an older
version see a look over 256 KB as the Default look (and are told it needs 17c fix 1), and
so does everyone on a server older than 17c fix 1 (you're told). The gallery says when a
look is over 1 MB.

### Looks, voices and portraits in Create (18c)

**Create** is in three categories (19.5): *Worlds* (Maps, Enemies, Battles, Patterns, Items,
Shops, Transitions), *Characters* (Looks, Vessel parts, Voices, Portraits, SOULs, Companions) and *Library*
(the library, and **Import** for anything made in Linked Reality).

- **Looks:** the Look gallery, without a character to dress: **Import**, **Draw**,
  **Edit**, **Export**, **Rename**, **Delete**, **Folder** and **Library**.
- **Voices:** **Play**, **Import** (a `.wav` or `.ogg`, or drop one on the window),
  **Rename**, **Delete**, **Export** and **Library**. Characters using a voice follow it
  when it's renamed.
- **Portraits:** sets of faces, one picture per expression, for any character. **New > Make
  one** takes a folder of `.png` faces (or a `.zip`, or one picture; dropping them on
  the window works too), with `neutral` first. **New > New face** adds one to the set: say what it
  shows, then draw it, starting from a copy of the picked face. **This face > Draw on it** opens the
  sprite maker on the picked face itself (up to 128 x 128). Faces can be renamed, moved earlier or
  later, and removed. In the character editor, **Look > Portraits > New > Use a set** copies a set's
  faces into the character, and **Save as a set** keeps a character's faces as a set, the ones that came
  with their look too.
- **More faces for a vessel** (or any look with faces): **Look > Portraits > Save as a set**, add
  them in **Create > Portraits**, then **Use a set** on the character. **Put in the look** gives them to
  the look itself. A face called `dark_world-angry` is the angry face of the Dark World outfit.
- **Deleting** a look or voice that characters use asks first, and those characters go
  back to the Default one. Characters that made it their own (**Make own**) keep their copy.

### The library (18c)

A master server can keep a library of what players share: looks, tilesets, stamps, room
templates, voices and portrait sets (not whole worlds or characters). Open it from
**Create > Library**, or **Library** in the Look gallery, the voice list, Create >
Portraits and a room's **Tiles** tab (which shows only tilesets and stamps, and puts what
you get straight into that map). It uses the same master server as join codes (**Settings**).

- **Finding things:** a tab for each kind, a search over names, tags and who made it, and
  **Newest** or **Most downloaded**. Previews are made by the uploader's game; voices play
  a sample.
- **Get** brings it in the way **Import** does, and keeps who made it ("by Sam #1a2b").
  When a newer version is shared, the button says **Update**. Something made with a newer
  version of the game asks first.
- **Share something** picks one of your own things, with a name, up to 5 tags and an
  optional description (up to 200 letters). Your name is shown with a code from your
  player ID, so two Sams can't be mixed up. The rules are shown before your first share,
  and again when they change. Sharing again with the same name puts up a new version.
  Built-in things can't be shared, nor someone else's thing unchanged; a changed copy says
  whose it was based on.
- **Did you make this? (19f.3)** Sharing asks. If it's someone else's, like sprites from
  another game, say who made it: the library shows "Art by ..., shared by ...", and every
  copy keeps that. It's fine to share as long as you credit it and don't call it yours.
- **Limits:** 1 MB each, 50 things each, 10 shares a day (the server's owner can change
  these).
- **Mine:** what you shared, how often it was got, **Update** and **Delete**. Something an
  owner removed shows why for a while.
- **Report** asks why. Something three players report is hidden until an owner looks.
- **Patterns (19a):** bullet patterns can be shared too (the **Patterns** tab, or **Library** in
  Create > Patterns). Get asks whether it goes into your patterns or one of your worlds.
- **SOULs (19f.2):** a colour and the ability built for it (the **SOULs** tab, or **Library** in
  Create > SOULs). Get puts a copy in Create > SOULs that says who made it.
- **Companions (20c):** with their look, faces, voice and words (the **Companions** tab, or **Library** in
  Create > Companions). Get asks whether it's for Yours or one of your worlds.
- **Owners** (player IDs listed in the server's `services.json`) get a **Reports** tab:
  **Remove** (with a reason), **Put back**, and stopping or letting someone upload.

The server keeps only your player ID, the name you give and when you shared. Deleting
something takes it out of the library; people who already got it keep their copy.

### The SOUL (19a)

**SOUL** in the character editor picks your SOUL's colour: red, orange, yellow, green, cyan,
blue or magenta, or **Custom** (hue, colour and light bars; its code, like `#3fc8e0`, can be
typed in by others). A small box lets you try it. Others see it in co-op and friendly
battles. Each of the seven has its own ability in battles (below); for a custom colour you build
one yourself (**Build its ability**, 19f.2, further down).

An attack can put the SOUL in a **state** for the whole attack. The outline shows which (red
while it's free), and a line above the box says what it does (**Settings > Game > SOUL hints** turns
that off):

| State | What it does | Keys |
|---|---|---|
| Red | Free | The arrows |
| Blue | Gravity pulls you (down, up, left or right) | Jump away from it; hold for higher |
| Green | You can't move; a shield blocks bullets | The arrows turn the shield |
| Yellow | You shoot; some bullets break | Z shoots |
| Magenta | You move only along lines that fill the box | Along them, and across to the next |
| Orange | You never stop (you bounce off walls) | The arrows change direction |
| Cyan | One short hop per key press | Each press |

In the **pattern editor**, with no spawner picked, the panel sets the pattern's **SOUL**
state and which way it **Pulls**. Drag the heart to where the SOUL starts: Test and battles
start it there (**Reset** puts it back in the middle). A spawner's **Makes** can be
**Platforms** or **Switches** instead of bullets:

- **Platforms** count only in the blue state. You land on them from above and jump up
  through them. Green carries you, red slides out from under you, blue is a jump pad,
  orange falls once you land, cyan holds you still a moment, magenta is sticky (no jumping),
  and yellow only holds you while it's on (a time in the timeline, or a switch).
- **Switches** turn the yellow platforms on and off: touch one, or shoot it while yellow.
- Bullets can be **arrows** (for green's shield) and can **break after** a number of yellow's
  shots.

When enemies attacking together would set different states, the SOUL is just red that turn,
and the battle editor warns about it. A pattern that uses states or platforms is saved as
format 2, so older games say it needs a newer version instead of playing it wrong.

**Servers:** the Rules screen's battles tab has **SOUL states between players** (off: friendly
battles stay red) and **Keep SOUL colours** (each player keeps the colour they first joined
with).

### Humans, monsters and their abilities (19f.1)

The character editor's **Human** button says what your character is, and you can change it
there any time. Everyone has five buttons in a battle: **FIGHT**, **ITEM**, **SPARE**,
**DEFEND**, and **ACT** for humans or **MAGIC** for monsters.

**Humans** find these in the ACT list, below the enemy's own ACTs:

| SOUL | Ability | TP | What it does |
|---|---|---|---|
| Any | Unleash | 80% | A huge blast, whatever the enemy's DF. DARK enemies take 1.5 times as much; nothing resists it |
| Red | Courage | 25% | Everyone on your side takes a third less damage for 3 turns |
| Orange | Charge | 25% | Hits the enemy right after its turn |
| Yellow | Draw | 25% | Only the enemy you pick attacks, and only you. If it's alone, its attack is gentler |
| Green | Boost | 25% | Raises an ally's attack or defence until the end of their next turn (alone: your attack) |
| Cyan | Parry | 25% | The first bullet that hits you this turn goes back to the enemy |
| Blue | Grace | 25% | Your SOUL moves faster in the box for 3 turns |
| Magenta | Ramble | 25% | The enemy gets 50% more TIRED (or 20% more mercy, if it never tires) |

**Monsters** pick two different elements: Elec, Dark, Star, Fire, Ice, Light (Holy), Wind, Heal
or Sleep. The first gives a **Buster** (50% TP), the second a quicker **Shock** (32%); Heal is
**Heal Prayer** (32%) and Sleep is **Pacify** (16%) in either place. MAGIC also has an Action
named after you ("N-Action"), which opens the enemy's ACTs and costs nothing. A monster's
SOUL is white and upside down.

**Enemies** can be weak to elements (1.5 times the damage, and WEAK! pops up) or resist them
(half). ACT > Check says which. When you pick an enemy, its HP and mercy are bars, and the thin
blue line that appears above its HP is how **TIRED** it is: Ramble and some ACTs fill it, and it's full at
once when a quarter of its HP is left. A TIRED enemy has a blue name, attacks with fewer and
slower bullets, and can be spared with Pacify. In the enemy editor, the Stats tab sets the
elements, **DARK enemy** and **Gets TIRED**, and each ACT can make it more TIRED.

Little signs on a character's box show what's still lasting on them, with a dot for each
turn after this one.

In **friendly battles** the abilities made for enemies do something else: Ramble and Pacify
make your opponent's next attack weaker, Draw halves the damage of the next attack on you, and
Boost raises your own attack.

**The old spells** (Rude Buster and the others, up to 4 per character) belong to a world's
allies now. Players can use theirs again where the world says so (`"battles":
{"old_spells": true}` in its `manifest.json`) or the server does.

**Servers:** the Rules screen's **Magic** tab switches players' old spells on or off, turns single
abilities and elements off, and can keep players human or monster as they first joined.

### Transitions (19b)

A transition is what the screen does while one thing becomes another: changing rooms,
a battle starting or ending, walking into a world. The game comes with these:

| Name | What it does |
|---|---|
| `fade` | Fade to black and back (warps and walking in, unless a world picks another) |
| `fade_white` | The same, in white |
| `circle` | A circle closes and opens again |
| `blinds` | Stripes close across the screen |
| `diamonds` | Diamonds grow across the screen, left to right |
| `pixelate` | The screen goes blocky as it fades |
| `deltarune_start` | DELTARUNE's battle start: a hit, the party jumping to its spots, the enemy you walked into sliding over, the others fading in (battles, unless a world picks another) |
| `deltarune_end` | The party jumps back to where you stood (the end of battles) |
| `undertale_start` | UNDERTALE's: the room goes dark, your SOUL blinks on you three times, then flies to FIGHT |
| `undertale_end` | A quick fade |

Each world picks its own in `manifest.json`, and a battle can pick another (**Create >
Battles**, Settings: **Starts with** and **Ends with**):

```json
"transitions": {"warp": "circle", "battle_start": "undertale_start", "battle_end": "undertale_end", "join": "fade"}
```

A battle waits for its intro before it begins, and nothing takes keys while the screen
changes. Transitions only show on your own screen. In a co-op battle, someone who's let in
jumps in from the left (their own game plays them the intro), and the others make room: up to
three stand on each side, opposite each other at the same heights.

A world can make its own: a `.json` file in `transitions/` (one named like the game's is
used instead of it). It's a list of layers (a colour, a shape, a hole, stripes, diamonds,
a picture, or the screen as it was), each moving over time from one key to the next along a
curve (linear, ease in, ease out, ease in-out, back, bounce, elastic or steps), sounds at set
times, and the moment the old screen becomes the new one. Battles' transitions can also move
the party, the enemies and the SOUL. The format is at the top of
[`transitions.py`](transitions.py).

#### Making your own (19c)

**Create > Transitions** lists a world's own transitions, then the game's ten (those can't
be changed: **Copy** makes one of yours). **Use for** picks which the world plays for warps,
a battle's start and end, and walking in. **Export**, **Import**, **Library** and **Folder**
work as they do for battles; an exported `.zip` carries the pictures it uses and any of the
world's own sounds it plays.

**New** or **Edit** opens the maker:

- **The preview** plays it between two of the world's rooms and battles (**From** and **To**),
  drawn the way the game draws them, with you as your last character. Between a room and a
  battle, the party, enemies and SOUL layers move just as they will in the game.
- **The timeline**: click or drag the ruler to move through it, drag the yellow marker to
  change the swap (when the old screen becomes the new one). Click a layer's row to add a key
  there (it holds what the layer shows at that moment), drag a key along its row,
  right-click it to remove it. The **Sounds** row works the same way.
- **The tabs**: **Transition** (length, swap, the layers in drawing order, sounds), **Layer**
  (what kind it is, its shape, picture, stripes, jump or target) and **Key** (its time,
  its curve, and the values it changes: leave one at **-** and it doesn't change there).
- **Pictures**: drop a `.png` on the window (or **Import picture...** on the Layer tab) and
  it goes into the world's `transitions/` and the picked picture layer. Drag in the preview
  to move a layer's spot.
- **Space** plays it, **Try it** plays it once on the whole screen, Ctrl+Z and Ctrl+Y undo
  and redo, **Ctrl+S** saves, Escape goes back (asking if anything changed). Unsaved work
  is kept as a draft if the game closes.
- **Effect** layers (19d) play sparkles, dust or smoke at the layer's spot, from its first
  key: once, or over and over for as long as its keys go on. The party leaves fading
  afterimages behind as it jumps.

### Effects (19d)

Battles move: a hit enemy flashes white and shakes, and the damage pops out of it, bouncing
once, in the attacker's SOUL colour (**Settings > Game > Coloured numbers** turns that off: white).
Hits on your side show red numbers (heals green), flash the one hit and shake their HP box;
a hit of a quarter of your HP or more shakes your screen. HP and TP bars slide, with a
lighter strip showing what was just lost, and TP you gain eases in, so its % counts up
smoothly (19e fix 1). The party's boxes and the buttons slide up once
the battle's intro is over and down before it ends. On the enemies' turn they go down until only the
boxes show, at the bottom of the screen, and come back up for yours. The bullet box grows to each attack's
size, and the buttons nudge up as you pick them. Outside battles, the pause menu slides in
and text boxes grow open.

(19d fix 1) Everywhere but Create and the editors: every menu slides in and fades out, and
a small heart glides to the button you point at (in menus, shops, trades and battles). The
messages at the bottom of the screen slide in and fade, speech bubbles pop in, and going to
another screen (the title to a list, a list to its editor) is a quick fade. In rooms, a
bobbing Z shows over a person, sign, chest, door, enemy or shopkeeper you're close to; a
chest sparkles as it opens, and dust puffs at your feet as you start running. A defeated
enemy bursts into dust and a spared one into sparkles, then what you won counts up above the
text box; in shops your money counts up or down as you buy and sell. The library's tabs
scroll sideways when they don't all fit. **Settings > Screen > Animations** (on to start) turns all
this motion off for anyone sensitive to it: menus, messages and screens just appear, and the
rooms on the title screen are a still picture. A battle's flashes, shakes and numbers stay.

To keep a secret secret, the room editor's **Z when near** switch (Off) hides the Z over a
thing: `"hint": false` in a placed file, or a `hint` property set to false in Tiled.

The game has three effects: **sparkles**, **dust** and **smoke**. They go:

- **In rooms**: the room editor's **Effect** (on the bar under the room) places one that goes
  on for as long as you're in the room, for everyone there, over the players or under them.
  Up to 16 a room. In a placed file it's `{"kind": "effect", "x": 120, "y": 96, "effect":
  "sparkles", "layer": "under"}` (`layer` left out: over).
- **In patterns**: the pattern editor's **Effects** row, above the spawners, holds the
  attack's shakes, flashes and effects. Click the row to add one where you click, drag it
  to move it, right-click it (or **Delete**) to remove it; the panel picks what it is. In a
  pattern's file:

```json
"effects": [
  {"at": 0.5, "do": "shake", "strength": 8, "time": 0.4},
  {"at": 1.0, "do": "flash", "color": "red", "time": 0.2},
  {"at": 2.0, "do": "effect", "effect": "dust", "x": 0.5, "y": 1}
]
```

  A shake moves the screen (1 to 20 pixels, for 0.1 to 2 seconds). A flash covers it with a
  colour that fades (at most half a second), and flashes at least half a second apart: a
  closer one is left out, so nothing strobes. An effect plays across (`x`) and down (`y`) the
  box, 0 to 1. Older versions of the game play the pattern without them.
- **In transitions**: an **Effect** layer (above).

### Cutscenes (19e)

Scripts (a world's `dialogue/` files, see [`events.py`](events.py)) can play scenes. Spots are
room pixels, `[x, y]`, where feet stand:

```json
[
  {"do": "camera", "follow": "pip", "wait": true},
  {"do": "move", "who": "pip", "to": [160, 96], "wait": true},
  "* Pip runs off to the door!",
  {"do": "move", "who": "pip", "path": [[200, 96], [200, 40]], "run": true},
  {"do": "fade", "color": "black"},
  "* Later that day...",
  {"do": "fade", "back": true},
  {"do": "warp", "room": "hall", "spawn": "start", "transition": "circle"}
]
```

- **move**: someone (`"who"`, a character in the room, or the player when left out) walks
  `"to"` a spot, `"by"` an amount, or along a `"path"` of up to 32 spots, at walking speed
  (`"run": true` runs) or over `"seconds"`, along a `"curve"`, facing the way they go (and
  `"facing"` at the end). `"wait": true` waits for them; several can walk at once.
- **camera**: pans `"to"` a spot, `"follow"`s someone, or comes `"back"` to you.
- **fade** to a colour (it stays so, and pages can be read over it) and `"back"`; **flash**
  (never quicker than half a second apart); **shake** (1 to 20 pixels).
- **transition**: plays one without going anywhere; the script carries on at its swap,
  while the screen is covered. **effect**: sparkles, dust or smoke on someone or at a spot.
- A **warp** can pick its transition; so can a door in the room editor, and a warp in Tiled
  (a `transition` property).

You can't walk while a script moves someone or the camera; when the script ends, the camera
comes back and a fade still covering the screen fades back. Online, everyone in the room
sees a character walk, people who come in later find it where it ended, and it goes home
once everyone has left the room (for a lasting change, set a flag and show the character
with `"if"`). The camera, fades, flashes and shakes are only for the player whose script it
is. With **Settings > Screen > Animations** off, shakes are a gentle nudge and flashes a soft fade
(in battles too).

The room editor's pages take them too (**Add an effect**, up to 12 a page): Walk, Camera,
Fade, Flash, Shake, Transition, Sparkles etc. and Wait, played in turn after the page.

### Parties (20a)

On a server, up to three players can stay together. **Z** on someone > **Invite to party**, the
**PARTY** tab (**C**), or `/party Name` asks them; whoever invites first leads.

- **Following.** Members in the leader's room walk behind them in a line and go through doors
  with them. A walk key steps out of the line (DETACHED: walking freely, and staying when the
  leader goes elsewhere). **Follow** in the PARTY tab, **Z** on the leader or `/follow` goes back in.
- **Battles.** When anyone in the party starts one, members in the same room are in it from the
  first turn, intro included. Others can still ask to join a free place.
- **The PARTY tab** shows everyone's LV, HP, room and FOLLOWING or DETACHED, with Leave, and for
  the leader Make leader, Remove, and how choices are made.
- **Party chat:** `/p text`, or Tab in the chat box. Also `/party leave`, `/party kick Name`,
  `/party lead Name` and `/follow off`.

When the leader leaves, whoever joined next leads. **Settings > Chat > Party invites** turns
invites off, and the Rules screen's **People** tab turns parties off for a server (`"parties": false`).

**Talks for the whole party.** By default a talk or cutscene is only for whoever started it. In the
room editor, **Talk > Whole party** makes it everyone's in the party who's in the room: they read along, the
flags it sets are set for all of them, and items and money go to the leader. Choices depend on
the party: **Authoritative** (the leader picks, and sees beside each choice who wants it) or
**Democratic** (most votes win; a tie goes to the leader's).

In a script it's a step, from which on the script is the party's:

```json
"arrival": [
  {"do": "party", "spots": [[180, 120], [220, 120]], "facing": "up"},
  {"do": "move", "to": [200, 100], "wait": true},
  "* You made it. All of you."
]
```

`"spots"` are where the second and third member stand (the page effect **Party stands**); a
cutscene without them shows only the leader. In Tiled, a bool `party` on something that talks, or
on a trigger, does the same as the step. Alone, or in a game older than 20a, it's an ordinary talk.

### Companions (20b)

A companion is a character of the world who goes along with a player once a script says so. Dot, in the
Sandbox's hall, is one.

- **In rooms** they walk behind their player (in a party: after the players), go through doors with them and
  now and then say something about where they are. **Z** on one talks to them, anyone's.
- **In battles** they take the places players leave, three in all, before the world's own allies do. Their
  HP stays as it is between battles. They get EXP when their player does, and level up by the world's
  stat rules or their own.
- **Who picks for them** in a battle in a party follows its mode: their own player (Democratic) or the
  party's leader (Authoritative).
- **C > SELF**: left and right switch to a companion's stats; **ITEMS** then uses and equips things for them.
- **C > PARTY** shows them too, offline as well. Two come along at most; **BRING ALONG** and **TO RESERVE** say
  who. In a party the leader decides, for everyone's.
- **Acting as one**, on a server: **ACT AS** in the PARTY tab. The arrow keys walk them, and what's typed in
  the chat is said by them, with their face and voice. **Esc** stops. **Z** on another player lets them act
  as one instead, and so does `/lend Dot Susie` (`/lend Dot off` takes it back). Staff can act as anyone's.
- **A server's rules** (the **People** tab) can turn companions off, and overrule the world on three things: whether
  the same one can be in a party twice, what one comes back with, and whether players' own may come (20c).

A world keeps each in `companions/<name>.json`. Only `"name"` and `"sprite"` are needed:

```json
{
  "name": "Dot", "sprite": "dot", "face": "dot", "voice": "dot",
  "start": {"hp": 16, "at": 8, "df": 9}, "per_level": {"hp": 3, "at": 2, "df": 1},
  "spells": ["heal_prayer"],
  "talk": ["* Yes?"],
  "comments": [{"room": "hall", "text": "I counted the tiles in here. There are tiles."}],
  "back": "kept", "twice": false
}
```

`"back"` is what they come back with after leaving: `"kept"` (their LV; what they wore went back to the
player), `"as_left"` (exactly as they were) or `"caught_up"` (at the player's LV, if that's higher). A `"kind"` and
`"elements"` give them abilities like a player's, and `"rogue": true` lets them pick their own moves. All of it is
explained at the top of [`companions.py`](companions.py).

In scripts:

```json
"hello": [
  "* Can I come with you?",
  {"do": "recruit", "who": "dot"},
  {"text": "* Here we go.", "companion": "dot"}
]
```

`{"do": "dismiss", "who": "dot"}` sends them away again. A page with `"companion"` is said by them, and passed over
when they aren't there, so they can join in anywhere. `"companion:dot"` is a condition: `"if": "!companion:dot"` on
whoever stands in for them in a room makes that one step aside while they're along. Scripts can move, turn and
animate them by name, and `"spots"` for a party are theirs when no player takes them.

In the room editor, a page has **Said by**, and **Someone joins** and **Someone leaves** among its effects, once the
world has a companion.

### Making companions (20c)

**Create > Companions** lists them: yours, then each of your worlds' (and the built-in ones, to look at or
duplicate). **New** starts from a simple one, a copy, or one of your characters: its look, voice and faces come along.

**A world's** companion has everything its file can say:

- **Who:** the look, the face, the voice. Pictures and sounds can be dropped on the window.
- **Stats:** what it starts with and wears, and what each LV adds, or the same as players. The preview says what it
  has at any LV.
- **Battle:** human or monster like a character, or up to four spells, and whether it picks its own moves.
  **Attacks** (20.5b): up to four patterns it attacks with in serious fights between players. Yours can have
  your own patterns; with none picked it's Rain and Aimed shots.
- **Talk:** what **Z** on it says, made like the pages in the room editor, effects and all. It can have eight talks with
  an **Only when** each: the first that fits is said, so its words change with the story.
- **Comments:** each with the rooms it's for, an **Only when**, and **Once**.
- **Story:** what it comes back with, and whether two players in a party can both have it.

To send one along, give a page the effect **Someone joins** (Create > Maps). Renaming a companion never breaks that,
nor players' progress: its file keeps the name it was first saved with. The file's `"talks"` are explained at the top
of [`companions.py`](companions.py).

**Yours** aren't part of a world. **C > PARTY > Your companions** brings one along or sends it home, alone or on a
server.

- It starts in each world as a new player does there, and grows there; every world remembers its own. You choose what
  it's better or worse at, and that evens out.
- It has a look, faces, a voice, abilities, words for **Z** (other ones from an LV on) and comments. `{player}` in them
  becomes the name of the player it's with. They're only words: they never change anything in the world.
- On a server its look, faces, voice and words are shared with the others like a character's, and server limits on looks
  hold for it too. Two players' companions with the same name aren't mixed up.
- Going home puts what it wore back in your bag. It doesn't heal.
- A world can say no to them: **Create > Companions**, your world in **Show**, **Players' own**. A server's rules can
  overrule that, either way.

They're kept in `UserData/companions/`. **Export** and the library work for both kinds; what belongs to a world's story
stays behind when one is imported into **Yours**. Players on a game older than 20c don't see players' own.

### Serious fights (20.5a, 20.5b, 20.5c)

Friendly battles cost nothing. A **serious fight** does. Press **Z** on someone and pick **Challenge >
Serious** (or use the Players screen, or type **/fight** and their name). It only begins when both say yes.

**The stakes.** Both see the same table: one item from each side, and an amount of money that both put
in. Any change takes back both confirms, and nothing at stake is fine too. Key items can't be staked.

**The fight** goes like a friendly battle, with what your character really has: the HP you came with, and
**ITEM** from your own bag, used up for real. When both offer a draw in the same turn, it's a draw:
everybody has their stake back, and the HP you lost stays lost.

**The winner chooses** when the other is at 0 HP or gives up:

| | The loser | The stakes |
|---|---|---|
| **SPARE** | stays there, with a little HP | go back to both |
| **FINISH** | wakes up where they last saved | all go to the winner |

**Leaving in the middle**, or losing the connection, stops the fight for a minute. Come back in that time
and it goes on; the attack that was going on starts again. After that it's a loss, and the winner chooses.
When the server closes, or even crashes, everybody has their stake back.

**Records.** The Players screen, **Z** on someone, and **/record** show how their fights went on this server:
won, lost, drawn, how many they spared or finished, and how often they gave up.

**Settings > Chat > Serious fights** says who may ask you. The server's rules (**Fights**) turn them off, or
give the winner some EXP, once a day for the same player. A room can be without them: **Battles here** on
the room editor's Room tab. The server decides what hits by playing each attack itself with the keys that
were pressed, and keeps what's at stake in `fights.json` and the records in `records.json` in its data
folder. Both players need 20.5a or newer, and so does the server.

**Party against party (20.5b).** Challenge somebody who's in a party, or while you're in one, and everyone of
both parties who's in the room is in it, up to three a side. All of them are asked, and one no is enough to
call it off. Uneven sides are fine when everyone agrees. Companions take the places players leave, also when
you're on your own; anyone can switch them off at the stakes, and so can the server's rules (**Fights**).

**Watching (20.5c).** Press **Z** on somebody who's in a serious fight and pick **Watch**. You see their side on
the left, you can chat, and **X** ends it. You can't do anything in it.

**Marked rooms (20.5c).** A world can mark rooms where players attack each other without asking. You're told as you
come in, and a sign stays in the corner. If you've turned serious fights off in your settings, you're asked before a
door leads you into one, and can turn back; once you're in, you can be attacked like anybody else.

- **Attacking:** **Z** on somebody close by > **Attack**. It begins at once, with both parties as far as they're in
  the room, up to three a side, and companions in the places left. **Settings > Chat > Companions help** says
  whether companions join when it's you who's attacked.
- **Safe:** for 10 seconds after coming in or after a fight, for a minute after losing or running away, while you're
  busy (a shop, a trade, a battle, editing, a talk), and when your LV is 5 or more below the attacker's. An open menu
  protects for 30 seconds; those come back while none is open. People in one party can't attack each other.
- **Helping:** until the first turn is over, others can join the smaller side: **Z** on somebody in it > **Help**.
  They watch until the next turn, and are in it from then on.
- **Running:** whoever was attacked finds **Run away** under **SPARE**. It works 30% of the time in the first turn,
  and 20% more often every turn after that. You keep what you have, and the HP you've lost stays lost. It isn't a
  loss; the record counts it by itself.
- **Losing** goes as in any serious fight, with nothing at stake but HP. The server's rules can put a part of
  everybody's money at stake: whoever is finished loses it.

Rooms are marked with **Attacks** on the room editor's Room tab, or a bool map property `attack` in Tiled. A
server's staff can mark others, or take a mark away, in the live editor, and the rules (**Fights**) can turn it off
everywhere, and change the money, the LVs and whether others can help. Everybody in it needs 20.5c or newer.

- **The stakes:** one item a side, whoever's it is, and one amount of money a side, shared by its players.
- **Everyone picks at the same time**, for themselves and for their companions. A side shares its TP. Healing,
  items and abilities can be for a friend, and attacks are for whoever you pick.
- **Everyone who's attacked dodges at the same time**, each in a box of their own. Several attacks on you come
  in one box, each a little gentler, with your companions' in it too. With nothing to dodge, you watch.
- **At 0 HP you're down**, and get back up slowly, with a little HP every turn. A side has lost once everyone
  in it is down at the same time.
- **Giving up** takes one player out, with their companions, and counts as a loss for them. The others go on.
  Someone whose connection goes defends in the meantime, and is out of it after a minute. When nobody of a
  side is there any more, the fight waits for them.
- **The winners choose for each player:** the party's leader does, or everyone votes, by the party's mode (a
  tie spares). Spared, they keep their stake. Finished, they lose their part of the money, and the item if it
  was theirs. The winners split the money; the item goes to whoever staked their side's, or its leader.
- What companions lose stays lost too. Everyone in it needs 20.5b, and so does the server; with an older game
  it's one on one, without companions.

### Building a SOUL's ability (19f.2)

A SOUL of your own colour has an ability you build. Until you do, it has a small one,
**Glimmer** (24% TP: heals you by a quarter of your HP and makes your SOUL a bit faster for a
turn). Only humans have one: a monster has its two elements.

- **On a character:** **SOUL > Custom > Build its ability**, then **Use it**, **Done** and
  **Save**. **My SOULs** puts one you made earlier on them, and **Save to My SOULs** keeps this one
  for others. Each character has their own copy, so changing a SOUL later doesn't change them.
- **In Create > SOULs:** New, Edit, Duplicate, Delete, Export, Import and the library.

The builder has three tabs. **Parts** says what it does: each part once, as many as you like.
Every part has three strengths; some last 1 to 3 turns; and it's for you or the enemy you pick, or
(for more TP) your whole side or every enemy.

| Group | Parts |
|---|---|
| Stats | Attack up, Defence up, Enemy attack down, Enemy defence down |
| Healing | Heal (right away), Heal over time (at the end of each turn) |
| SOUL | Faster, Smaller, Shield (the first 1 to 3 hits of the turn do nothing) |
| Enemies | Damage (plain: nothing is weak to it), TIRED, Mercy |

**Drawbacks** make it cheaper: it costs a fifth of your max HP, you take 50% more damage until
your next turn ends, or it works once per battle. **Look** sets its colour, an effect, a sound, the
line the battle says and your own words about it (battles still say what it really does first).

The game works out the price as you go, and shows how it adds up. Nothing costs less than 10% TP.
Over 100% it's too powerful to use, unless a server allows that. **Try it** is a battle with two
dummies and a full TP bar every turn; nothing from it is kept.

In **friendly battles**, TIRED and Mercy make your opponent's attacks weaker for the turn instead.

**Sharing:** Export makes a small file, Import takes it back, and the library has a **SOULs** tab.
What you get is your own copy to change; it goes on saying who made it first.

**Servers:** the Rules screen's **Magic** tab can turn built abilities off, or off between players
only; set the highest cost; turn single parts off (an ability goes on without them, and without
their price); and let ones over 100% be used at 100%. **Keep SOUL colours** keeps the ability with
the colour. In `rules.json` that's `"battles": {"built": {...}}` ([`serverrules.py`](serverrules.py)).
A server needs 19f.2 for its limits and for keeping abilities, and a master server for its SOULs tab.

### Travel doors, games and characters players act as (19f.3)

**Areas and travel doors.** In the room editor's **Room** tab, give each room an **Area**
("Field"); rooms with the same one belong together. Then put down **More > Travel door**. **Z** on
it lists every area that has one, with how many players are there, and you come out at that
area's own door. A door can need a flag before it opens. The Room tab also says, for the whole
world, whether the list names every area or only the ones you've been to (the others are "???").
Being somewhere sets the flag `been_<area>`.

**Battles here** (the Room tab too): a tick each for enemies, friendly battles, serious fights (20.5a) and
battles a story starts. All are on until you untick them, and a server's rules still come first. A room
without friendly battles has no serious fights either, unless you tick them. **Attacks** (20.5c) is off until you
tick it: then players can attack each other in the room (see Serious fights).

**Games** are for servers, started and joined with **Z** at a **More > Game sign**; after 20 seconds
(or when whoever started it says so) the game begins. No HP is lost and there's nothing to win but
a place on the sign's scoreboard and a flag for stories (the sign's own, or `won_dodge`,
`won_chairs`, `won_hide`).

| Game | How it goes | What the room needs |
|---|---|---|
| Dodge contest | Everyone's heart in one box, the same bullets, faster and faster. Three hits and you're out; the last one left wins. You can also try it alone, without a server | A sign |
| Musical chairs | Walk around while the music plays. When it stops, **Z** at a seat jumps onto it; there's one too few. Stand still for 3 seconds while the music plays and you're out: a timer over your head shows it as soon as you stop. Waiting right at a seat costs you a second | A sign and some **Seats** |
| Hide and seek | One counts for 30 seconds while the others hide: behind things, in a **Hiding spot** (**Z** gets in and out), or as an object (**Q**). The seeker presses **Z** in front of someone to find them, and whoever is found seeks too. Whoever is still hidden after 4 minutes wins; if everyone is found first, whoever counted wins, and with two or more hiding, so does the one who hid the longest. It's played in the sign's whole area, and leaving it puts you out | A sign, and hiding spots if you like |

While hide and seek runs, hiders have no name tag, and the player list doesn't say where they are.

**Characters players act as.** On a server where someone plays, say, the shop's guide, **Rules >
People** lists the world's characters: **Show**, **Hide**, or **Step aside** (gone while the player you
pick is online). The rules can also turn travel doors and games off.

**In Tiled:** a string property `area` or `no_battles` ("enemies, friendly") on the map, and
objects of class `travel_door`, `game_sign`, `game_seat` and `game_spot`; the details are at the
top of [`areas.py`](areas.py). A game older than 19f.3 leaves all of these out.

**A newer version?** A released game looks once, when it starts, whether there's a newer one on the
Releases page, and says so on the title screen with a button that opens it. Nothing is downloaded.

## ✦ Roadmap

- [x] Worlds, rooms and scripting
- [x] Characters with saves, looks, voices and portraits
- [x] Multiplayer at home and across the internet
- [x] Server rules, chat, and staff tools with moderation
- [x] DELTARUNE-style battles, bullet patterns as files
- [x] Co-op battles and friendly battles between players
- [x] An in-game pattern editor, with your own patterns as attacks
- [x] In-game enemy and battle editors (Create > Enemies and Battles)
- [x] Version checks: warnings when players and servers run different versions
- [x] An in-game room editor: people, chests, doors, enemies and more (Create > Rooms)
- [x] Live placing on servers: /place, Edit this room, and staff tools for what players place
- [x] Shops: item and shop editors, shopkeepers in rooms, and players' own shops (/shop)
- [x] Trades between players (Z > Trade, /trade)
- [x] World downloads when joining a server (17a)
- [x] One Import for everything, world and shop exports, and duplicating worlds (17b)
- [x] Releases: a folder people unzip and run, with no Python needed
- [x] Holding Backspace keeps deleting, a look importer, and two Sandbox secrets (17b fix 1)
- [x] Looks: sharing, your own poses, forms and battle poses (17c)
- [x] Looks: big picture sets, DELTARUNE's picture names, ready pictures and 1 MB looks online (17c fix 1)
- [x] A map maker: new rooms, painting tiles, layers, invisible walls, tilesets and stamps (Create > Maps, 18a)
- [x] Your data in one place for every version, Mac versions built by GitHub, and Cmd as Ctrl (18a fix 1)
- [x] A sprite maker: looks and tiles drawn pixel by pixel (Draw, 18b)
- [x] Sharing what you make: a library on the master server, and looks, voices and portrait sets in Create (18c)
- [x] The SOUL: your colour, seven states, platforms and switches, and patterns in the library (19a)
- [x] Transitions: DELTARUNE's and UNDERTALE's battle starts, warps, and a world's own (19b)
- [x] The transition maker: layers, keys and curves on a timeline, with a live preview (Create > Transitions, 19c)
- [x] Effects: battles that flash, shake and slide, sparkles, dust and smoke in rooms, patterns and transitions (19d)
- [x] Motion everywhere: menus, a gliding heart, messages, screen fades, a Z over what you can talk to, and an Animations switch (19d fix 1)
- [x] Cutscenes: people walking, the camera, fades, flashes, shakes, transitions on warps, all in scripts and pages (19e)
- [x] The master server found by itself, copy and paste wherever you type, and a Copy join code button (19e fix 2)
- [x] Humans and monsters: SOUL abilities, magic by element, weaknesses and TIRED enemies (19f.1)
- [x] Looks that carry their own faces, and looks from your worlds in the gallery (19f.1.5)
- [x] Your own SOUL ability: the SOUL builder, Create > SOULs, and SOULs in the library (19f.2)
- [x] The RP update: travel doors, games at signs, characters who step aside, battles per room, credit in the library, and a "newer version" line (19f.3)
- [x] The vessel maker: characters from parts, two outfits, and rooms that are in the Light World or the Dark World (19g.1)
- [x] Vessel parts of your own: drawn on a sheet or in the game, and shared (19g.2)
- [x] Tidier menus: categories, tabs on the character page and in Settings, and every menu by keyboard or controller (19.5)
- [x] Player parties: following, shared battles, talks the whole party is in, votes, and a party screen (20a)
- [x] Companions a world's story sends along: walking behind, battles, equipment, talks and comments, and acting as one (20b)
- [x] Making companions in the game, in the library, and players' own (20c)
- [x] Serious fights between two players: stakes, sparing or finishing, and records (20.5a)
- [x] Serious fights between parties, with companions (20.5b)
- [x] Rooms where players can attack each other, running, helping, and watching (20.5c)

## ✦ Credits

Made by **.rayiscool**. Assisted by AI.

Linked Reality is a fan project inspired by DELTARUNE and UNDERTALE. It is not affiliated
with or endorsed by Toby Fox or the DELTARUNE team.

Text uses the **8bitoperator JVE** font.
