# Running the master server and relay

The master server gives hosts a join code, keeps the public list of games, and helps a
player and a host connect. The relay carries a game's traffic when the players' routers
block a direct connection. Both are small Python programs. They need no pygame and no
extra packages, and they can run on any Linux machine that people can reach from the
internet. A cloud VM is the usual choice.

The game works without them: players can still join on their own network or by typing an
address.

## What you need

- A Linux VM with a public IP address (or a domain name pointing at it)
- Python 3.10 or newer. Check with `python3 --version`. Ubuntu 22.04 and later already
  have it.
- Two TCP ports open to the internet: 7780 for the master and 7781 for the relay

## 1. Copy the files

On the VM, make a folder and a user for the programs:

```
sudo mkdir -p /opt/linked-reality
sudo useradd --system --home /opt/linked-reality --shell /usr/sbin/nologin linkedreality
```

Copy these files from the game folder into `/opt/linked-reality`, for example with
`scp` or WinSCP:

- `master.py`
- `relay.py`
- `netproto.py`
- `ed25519.py`
- `library.py` (the shared library, from 18c)
- `Deploy/services.json`

Then make the user their owner:

```
sudo chown -R linkedreality: /opt/linked-reality
```

## 2. Set the budget

`services.json` holds every setting. The defaults suit a VM with 1 TB of outbound
traffic a month:

| Setting | Default | What it does |
| --- | --- | --- |
| `relay.monthly_cap_gb` | 800 | Traffic the relay may send each calendar month (UTC). Leaves 200 GB of the 1 TB spare. `0` means no cap: only for a server whose traffic is unlimited or free. |
| `relay.stop_new_at_percent` | 95 | Past this share of the cap, new relay sessions are refused with a message. Sessions already open keep going. |
| `relay.session_kb_per_s` | 0 | The fastest one player's session may go, each way. `0` means no limit. Normal play needs a few KB/s; downloading a world uses up to 1 MB/s for as long as it takes. |
| `relay.host_kb_per_s` | 0 | The fastest all of one host's relayed players may go together. `0` means no limit. |
| `relay.max_sessions` | 400 | Relayed players at once, across all games. |
| `relay.sessions_per_host` | 32 | Relayed players at once in one game. |
| `master.relay_address` | (empty) | Where players find the relay. Empty means "the same address as the master". |
| `master.relay_port` | 7781 | Set it to `0` to run without a relay. |
| `master.probe` | true | The master checks whether hosts can be reached directly, so it only uses hole punching or the relay when it has to. |

At 100% of the cap the relay closes open sessions too, so it never goes far past the cap.
Hole punching and direct connections never use the VM's traffic, only the relay does.

A rough guide: a player in a busy room uses about 3–5 KB/s through the relay. 800 GB a
month allows about 300 KB/s on average, so roughly 60–100 relayed players at any moment,
all month long. A world that's downloaded through the relay counts too: 25 MB each time,
for a big one, so 800 GB is about 32,000 of those.

## 3. Make the shared secret

The master and relay share a secret, so nobody else can use your relay. Make it once:

```
cd /opt/linked-reality
sudo -u linkedreality python3 relay.py --status
```

This creates `relay_secret.txt`. Keep it private. If you ever run the relay on a
different machine from the master, copy this file there too.

## 4. Open the ports

On the VM itself (Ubuntu's firewall):

```
sudo ufw allow 7780/tcp
sudo ufw allow 7781/tcp
```

Also open TCP 7780 and 7781 in your cloud provider's firewall. Providers call it a
"security group", "firewall rules" or "network rules".

## 5. Start them as services

The service files start both programs at boot and restart them if they crash:

```
sudo cp linked-reality-master.service linked-reality-relay.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now linked-reality-master linked-reality-relay
```

Check that they're running:

```
systemctl status linked-reality-master linked-reality-relay
journalctl -u linked-reality-relay -f          # live log (Ctrl+C to stop watching)
sudo -u linkedreality python3 /opt/linked-reality/relay.py --status --config /opt/linked-reality/services.json
```

## 6. Point the game at it

**For everyone at once (19e fix 2):** put the VM's address in `master.txt`, in the game's
repository on GitHub, then commit and push it. Every game with **Settings → Master server**
on Automatic (as it is to start with) reads that file when it starts, so players type
nothing. If the server moves, change that one line: games find it the next time they start,
and ones already open within about 10 minutes. The repository has to be public for this,
and the address is public too, so use a server's address, never your home's. Where the file
is read from is `MASTER_FILE_URL` in `versions.py` (change it if you rename the repository
or its branch).

**For one copy:** in the game, pick **Settings → Master server → My own** and type the
address, such as `203.0.113.7` or `master.example.com`. Add `:port` only if you changed it
from 7780. Everyone who plays together through join codes needs the same server.

## 7. The shared library (18c)

The master server can also keep a library: looks, tilesets, stamps, room templates,
voices and portrait sets that players share with each other (**Create > Library** in the
game). It's on when `services.json` has a `library` section with `"enabled": true`, as the
one in `Deploy` does. Everything it keeps is in `/opt/linked-reality/library`.

To be its owner (you can remove things, put them back, and stop someone from uploading,
from the **Reports** tab), copy your player ID in the game (**Settings > Online > Copy my player
ID**) and put it in `owners`. Helpers go in the same list:

```
"library": {
  "enabled": true,
  "owners": ["your player id", "a helper's player id"],
  "contact": "where to ask for something to be taken down, such as ray on Discord",
  ...
}
```

Then `sudo systemctl restart linked-reality-master`. The log says how many owners it has
(`journalctl -u linked-reality-master`).

| Setting | Default | What it does |
| --- | --- | --- |
| `library.enabled` | true | `false` switches the library off (what's in it is kept). |
| `library.owners` | (empty) | Player IDs of the owner and helpers. |
| `library.contact` | (empty) | Shown with the rules: where to ask for something to be taken down. |
| `library.max_total_mb` | 2048 | The most the whole library may take on the VM's disk. |
| `library.max_item_kb` | 1024 | The biggest one thing may be. |
| `library.max_items_per_player` | 50 | Things one player may have in the library. |
| `library.uploads_per_day` | 10 | Uploads one player may make in any 24 hours. |
| `library.hide_after_reports` | 3 | Something is hidden after this many different players report it, until an owner looks. |
| `library.blocked_words` | (empty) | Extra words names, tags and descriptions may not have. |
| `library.rules_version` | 2 | Change the rules (a `rules` list of sentences) and raise this, and everyone is asked to agree again. |

The server keeps each uploader's player ID, the name they gave and when they uploaded. It
doesn't keep IP addresses. Every removal is written to `library/log.txt`.

**Backups.** One command copies the whole library into a single file:

```
cd /opt/linked-reality
sudo -u linkedreality python3 library.py --backup library-backup.zip --config services.json
```

Copy `library-backup.zip` somewhere safe (WinSCP works). To restore it, stop the master,
unzip it into `/opt/linked-reality/library`, and start the master again.

## Changing settings, updating, stopping

- After editing `services.json`: `sudo systemctl restart linked-reality-master linked-reality-relay`
- To update, copy the new `.py` files over and restart the same way. If the VM has the
  game as a git copy, `update.sh` does it in one go (see **Updating with update.sh** below).
- To stop for good: `sudo systemctl disable --now linked-reality-master linked-reality-relay`

### Updating to 18c (the library)

1. Copy `master.py`, `relay.py`, `netproto.py`, `ed25519.py` and the new `library.py`
   into `/opt/linked-reality`, over the old ones.
2. Don't copy `Deploy/services.json` over yours (it has your settings). Instead, open
   yours (`sudo nano /opt/linked-reality/services.json`) and add the `library` section
   from the new one, with your player ID in `owners`. Mind the comma after the `relay`
   section's closing `}`.
3. `sudo chown -R linkedreality: /opt/linked-reality`
4. `sudo systemctl restart linked-reality-master linked-reality-relay`
5. `journalctl -u linked-reality-master -n 20` should show `Library: on, 0 item(s) ...,
   1 owner(s)`.

### Updating to 19a

Copy the new `library.py` over the old one (the library takes bullet patterns now), then
`sudo systemctl restart linked-reality-master`. Nothing else changes on the VM. If you're
coming straight from 18b, do the 18c steps above with 19a's files instead.

### Updating to 19b

Nothing changes for the master or the relay. A world server needs the new game files (the
transitions and their sounds): `bash ~/linked-reality/Deploy/update.sh` copies them and
restarts it.

### Updating to 19c

The master needs the new `library.py` (the library takes transitions now):
`bash ~/linked-reality/Deploy/update.sh` copies it and restarts the master (and a world
server, if you run one). Copying by hand instead: put the new `library.py` over the old
one, then `sudo systemctl restart linked-reality-master`. Until then, sharing a transition
says the library doesn't take that kind of thing; everything else works.

### Updating to 19f.3

The master needs the new `library.py` (new rules, and who made something that isn't the
uploader's own): `bash ~/linked-reality/Deploy/update.sh` copies it and restarts the master
(and a world server, if you run one, which needs the new game files for travel doors and
the games at signs). Your own `services.json` is never replaced, so change one line in it:
`"rules_version": 2` in the `library` section (`sudo nano /opt/linked-reality/services.json`,
then `sudo systemctl restart linked-reality-master`). Everyone is then asked to agree to the
new rules once, before their next upload. If you wrote `rules` of your own there, they stay
as they are.

### Updating to 19f.3 fix 1

Worlds of any size can be downloaded through the relay now (it stopped at 10 MB), and the
relay has no speed limit unless you set one. `update.sh` copies the new `relay.py` and
restarts the relay, but your own `services.json` still has the old limits, 32 and 256 KB a
second. This sets both to 0 (none), and `rules_version` to 2 if you haven't yet:

```
sudo sed -i -E 's/("(session|host)_kb_per_s": *)[0-9.]+/\10/; s/("rules_version": *)1\b/\12/' /opt/linked-reality/services.json
sudo systemctl restart linked-reality-master linked-reality-relay
```

Hosts need this version for worlds over 10 MB, since the host's game is what said no. Who
joins can have an older one.

### Updating to 20.5a

Nothing changes for the master or the relay. A world server needs the new game files for serious
fights: `bash ~/linked-reality/Deploy/update.sh` copies them and restarts it. What's at stake while a
fight goes on is in `fights.json` in the server's data folder, and everybody's record in `records.json`:
back them up with the rest of it.

### Updating to 20c

The master needs the new `library.py` (the library takes companions now), and a world server the new
game files for players' own companions: `bash ~/linked-reality/Deploy/update.sh` copies both and
restarts what changed. Until then, sharing a companion says the library doesn't take that kind of
thing, and players' own stay home on that server; nothing is lost.

### Updating to 20b

Nothing changes for the master or the relay. A world server needs the new game files for
companions: `bash ~/linked-reality/Deploy/update.sh` copies them and restarts it. On an older
server, companions wait until it's updated: nobody sees them, and nothing is lost.

### Updating to 20a

Nothing changes for the master or the relay. A world server needs the new game files for
parties: `bash ~/linked-reality/Deploy/update.sh` copies them and restarts it. Players on an
older version can still join; they just can't be in a party.

### Updating to 19g.2

The master needs the new `library.py` (the library takes packs of vessel parts now):
`bash ~/linked-reality/Deploy/update.sh` copies it and restarts the master. Until then,
sharing a pack says the library doesn't take that kind of thing; everything else works.

## Optional: a world that's always online

A world server can run on the VM too, with no window. It needs the whole game folder and
pygame:

```
sudo -u linkedreality python3 -m venv /opt/linked-reality/venv
sudo -u linkedreality /opt/linked-reality/venv/bin/pip install pygame
# copy the game folder to /opt/linked-reality/game, then:
sudo cp linked-reality-world.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now linked-reality-world
```

Edit the `ExecStart` line in `linked-reality-world.service` to pick the world (`--world`)
and name (`--name`). Its rules live in `rules.json` in its data folder
(`/opt/linked-reality/world-data`): the written rules players agree to, which looks and
voices are allowed, which items count and how stats behave. The format is described at
the top of `serverrules.py`. You can also make the file in the game: host the same world,
press **Rules** on the Host screen, save, and copy `UserData/servers/<world>/rules.json`
over. With `"editing": false` in it, the rules can only be changed in the file. Open its port too (7777 by default: `sudo ufw allow 7777/tcp`, plus
the provider's firewall). Players then reach it directly, so it uses no relay traffic.

To be its owner (staff with every power), copy your player ID in the game
(**Settings > Online > Copy my player ID**) and put it in `staff.json` in the data folder, which is
made empty the first time the server starts:

```
{"owner": ["your player id"], "staff": {}}
```

Then restart it (`sudo systemctl restart linked-reality-world`). Adding `--owner <id>` to
`ExecStart` works too. Owners make admins and moderators in the game (**Pause > Players**,
or `/role Name admin`). Bans, mutes, reports and the admin log are kept in the same folder
(`bans.json`, `mutes.json`, `reports.jsonl`, `adminlog.jsonl`), and the server prints each
staff action in its log (`journalctl -u linked-reality-world`).

## Updating with update.sh

If the VM has the game as a git copy (say `~/linked-reality`, made with `git clone`), one
command updates everything from GitHub:

```
bash ~/linked-reality/Deploy/update.sh
```

It pulls, checks every `.py` file for typos (so a half-finished push is never copied),
copies the master and relay files to `/opt/linked-reality` and the game to
`/opt/linked-reality/game` (if the world server is set up), and restarts only the services
whose files changed. If one doesn't come back up, it shows that service's log. Before
restarting the world server it asks, because that disconnects everyone on it.

- `--yes` restarts the world server without asking.
- `--no-pull` copies what's already there, without pulling.
- `--help` shows all of this.

It never touches `services.json`, the world's data folder or the `.service` files in
`/etc/systemd/system`, so your settings and owner ID stay put. When an update changes
something in `Deploy/`, it lists it at the end: those changes are yours to make by hand,
as that version's "Updating to" notes say. It stops without copying anything if `git
pull` can't fast-forward, which happens when the VM's copy has changes of its own (`git
status` shows them).

## Good to know

- Connections aren't encrypted yet, and the relay could in principle read the game traffic
  passing through it. Players are warned not to share passwords or personal information.
- The master only sees introductions: game names, worlds, player counts and addresses.
  It never sees the game itself.
- Usage is kept in `relay_usage.json` and resets at the start of each month (UTC).
