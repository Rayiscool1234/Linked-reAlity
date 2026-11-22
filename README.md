<h1 align="center">♥ Linked Reality ♥</h1>

<p align="center">
  <b>A multiplayer roleplaying game in the style of DELTARUNE.</b><br>
  Build worlds, make your own characters, and fight (or spare) your way through them together.
</p>

<p align="center">
  <img alt="Python 3.13" src="https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="pygame 2.6" src="https://img.shields.io/badge/pygame-2.6-2E8B57">
  <img alt="Progress: 15 of 17 steps" src="https://img.shields.io/badge/progress-15%20of%2017%20steps-FFD700">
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
| 🗺️ **Worlds** | Rooms made in [Tiled](https://www.mapeditor.org/), warps, NPCs, triggers, music, and scripts with dialogue, choices, flags, items and stats |
| 🧍 **Characters** | Your own characters with looks, voices, portraits and a bio; progress is saved per character and per world; export a character as a `.zip` to share it |
| ⚔️ **Battles** | FIGHT, ACT, MAGIC, ITEM, SPARE and DEFEND with a timing bar, TP, spells and mercy; bullet patterns as files, including blue and orange bullets |
| 🤝 **Together** | Co-op battles (others nearby can join yours) and friendly one-on-one battles between players |
| 🎨 **Pattern editor** | Make bullet patterns in the game: a timeline, a live preview, test them with your own heart, fairness warnings; use them as your own attacks |
| 🌐 **Multiplayer** | Host or join on your network or online: join codes, a public game list, a relay when routers get in the way |
| 💬 **Chat** | In-character speech bubbles and text boxes, OOC, `/me`, whispers, private messages and dice rolls |
| 🛡️ **Servers** | Rules players agree to, limits on looks, items, stats and battles, staff roles, reports, mutes, kicks and bans |

## ✦ Getting started

You need **Python 3.13** or newer.

```bash
pip install pygame          # or: uv sync
python main.py              # or: uv run main.py
```

The first time it starts, the game makes a `UserData/` folder for your settings,
characters and saves.

## ✦ Controls

| Key | In the world | In a battle |
|---|---|---|
| **Arrow keys** / **WASD** | Walk | Pick a command; move your heart |
| **Z** / **Enter** | Talk, confirm | Confirm, hit the timing bar |
| **X** / **Shift** | Hold to run, skip text | Go back |
| **T** | Chat (**/** starts a command) | Chat |
| **L** | Chat log | Chat log |
| **C** | Character menu | |
| **E** | Poses | |
| **Esc** | Pause | Pause |

<details>
<summary><b>Pattern editor keys</b></summary>

| Key | Does |
|---|---|
| **Space** | Test the pattern with your own heart |
| **Ctrl+Z** / **Ctrl+Y** | Undo / redo |
| **Ctrl+C** / **Ctrl+V** / **Ctrl+D** | Copy, paste, duplicate a spawner |
| **Delete** | Remove a spawner |
| **Ctrl+S** | Save |
| **Arrow keys** | Nudge the picked spawner |

</details>

## ✦ Playing together

**Host** from the title screen: friends on the same network see your game in their list.
With a master server set in **Settings**, you also get a join code to share, and can
choose to be on the public list.

**Join** from the title screen: pick a game on your network, type a join code, or type an
address like `192.168.1.20:7777`.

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
| `--master <address>` | A master server, to get a join code |
| `--listed` | Appear on the master's public list |
| `--upnp` | Ask the router to open the port |
| `--owner <player id>` | Who owns it (**Settings > Copy my player ID**) |
| `--no-lan` | Don't show up on the local network |

The master server and relay (join codes, the public list, and connections through
strict routers) are set up as described in [`Deploy/SETUP.md`](Deploy/SETUP.md).

</details>

## ✦ Making your own

A world is a folder in `Worlds/` (or `UserData/worlds/` for ones you add):

```
my_world/
├── manifest.json        name, author, version, where you start
├── rooms/               one Tiled map (.tmj) per room
├── tilesets/            what the maps are drawn with
├── sprites/             NPC and enemy looks (.png + .json)
├── dialogue/            scripts: what happens when you talk or step somewhere
├── enemies/             one .json per enemy
├── battles/             which enemies fight together
├── patterns/            bullet patterns (or make them with the pattern editor)
├── bullets/             pictures for bullets
├── items.json           what can be carried
├── stats.json           extra stats
└── music/  sounds/  faces/  voices/  backgrounds/
```

Every format is explained at the top of the file that reads it:

| To learn about | Read |
|---|---|
| Worlds and how to build rooms in Tiled | [`worlds.py`](worlds.py) |
| Scripts, conditions and actions | [`events.py`](events.py), [`gamestate.py`](gamestate.py) |
| Dialogue, faces and voices | [`dialogue.py`](dialogue.py), [`textmarkup.py`](textmarkup.py) |
| Items and stats | [`items.py`](items.py), [`stats.py`](stats.py) |
| Enemies and battles | [`battle.py`](battle.py) |
| Bullet patterns | [`patterns.py`](patterns.py) |
| Sprites and animations | [`sprites.py`](sprites.py) |
| Server rules | [`serverrules.py`](serverrules.py) |

The `sandbox` world in `Worlds/` is a small working example of all of it.

## ✦ Roadmap

- [x] Worlds, rooms and scripting
- [x] Characters with saves, looks, voices and portraits
- [x] Multiplayer at home and across the internet
- [x] Server rules, chat, and staff tools with moderation
- [x] DELTARUNE-style battles, bullet patterns as files
- [x] Co-op battles and friendly battles between players
- [x] An in-game pattern editor, with your own patterns as attacks
- [ ] NPCs, shops and trades made by players, and an enemy editor
- [ ] Content sharing: worlds, patterns, characters and shops sent between players

## ✦ Credits

Made by **.rayiscool**. Assisted by AI.

Linked Reality is a fan project inspired by DELTARUNE and UNDERTALE. It is not affiliated
with or endorsed by Toby Fox or the DELTARUNE team.

Text uses the **8bitoperator JVE** font.
