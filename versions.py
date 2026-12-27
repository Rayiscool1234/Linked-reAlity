"""Which version of Linked Reality this is, and how versions compare (step 16b.5).

Every copy of the game has a version: the step it came with ("16b.5", then "16c",
"16d"...); a fix delivered later for the same step is "16c fix 1". Every copy up to 16b
called itself "0.10", which is shown as "16b or before".

    VERSION                        this copy's version
    compare(a, b)                  -1 (a is older), 0 (the same), 1 (a is newer) or None
    shown(label)                   how a version is written on screen ("16b or before")
    note(label, base)              "older version (16a)" when label differs from base, else None
    mismatch(name, label)          "Sam is on an older version (16b), so it may not go the
                                   same for both of you." (or "" when it's the same)
    has(label, feature)            whether a copy of that version has a feature (FEATURES)

How newer and older are told apart: HISTORY lists every version so far, oldest first,
and each delivery adds its own at the end. A version this copy doesn't know came after
it (an older copy can't know a newer one), so it counts as newer.

Who sends it: a game's hello says its version ("game"), and so does a server's info.
The server keeps each player's and passes them on in the roster, so games can tell
who's on another version (the Players screen, challenges, co-op). The connection
number (netproto.PROTOCOL) is separate: it only changes when two copies can't talk at
all, and only then is a copy refused for its version (or when the host's rule turns
other versions away, serverrules.py).
"""
import re

VERSION = "20.5c"
OLD = "0.10"            # what every copy up to 16b called itself
HISTORY = (OLD, "16b.5", "16c", "16c.5", "16d", "16e", "17a", "17b", "17b fix 1", "17c",
           "17c fix 1", "18a", "18a fix 1", "18b", "18c", "19a",
           "19b", "19c", "19d", "19d fix 1", "19e", "19e fix 1", "19e fix 2",
           "19e fix 3", "19f.1", "19f.1.5", "19f.1.6", "19f.2", "19f.3", "19f.3 fix 1", "19f.3 fix 2", "19f.3 fix 3", "19g.1", "19g.2", "19.5", "20a", "20b", "20c", "20.5a",
           "20.5a fix 1", "20.5a fix 2", "20.5a fix 3", "20.5b", "20.5b fix 1", "20.5b fix 2", "20.5c")   # every version so far, oldest first (each delivery adds its own)

# Things a server (or another player's game) needs for a feature, with the first version
# that has it. Screens grey out what the other side's version doesn't have, saying why.
FEATURES = {
    "versions": "16b.5",   # the roster says each player's version; the host's version rule
    "live_placing": "16c.5",   # /place, Edit this room, F on placed things, /unstuck
    "shops": "16d",            # player shops (/shop), server shops and shopkeepers placed live
    "trades": "16e",           # trades between two players (Z > Trade, /trade)
    "world_download": "17a",   # downloading the server's world when joining (worldshare.py)
    "party_fights": "20.5b",   # serious fights between two sides: parties, and companions (partyfight.py)
    "marked_rooms": "20.5c",   # rooms where players can attack each other, running, helping and watching (attacks.py)
    "pose_flip": "20.5a fix 3",   # others see your pose mirrored (F, or Flip in the E menu)
    "forms": "17c",            # others see the form of your look you're in (sprites.py, the E menu)
    "big_looks": "17c fix 1",  # looks up to 1 MB, content in parts (sharing.py)
    "soul_states": "19a",      # SOUL colours and states, platforms (patterns format 2: soulstates.py)
    "cutscenes": "19e",        # cutscene moves others see, through the server ("npc"; events.py "move")
    "abilities": "19f.1",      # the rules for SOUL abilities and monsters' magic (serverrules.py, abilities.py)
    "built_abilities": "19f.2",   # limits for abilities players build, and keeping one with its SOUL (builtabilities.py)
    "rp": "19f.3",             # travel doors' rule, the People tab, a room's battles, games at signs (areas, people, games.py)
    "chairs_timer": "19f.3 fix 2",   # musical chairs: stand still for 3 seconds and you're out (games.py)
    "companions": "20b",       # a world's companions (companions.py, companionrelay.py, companionplay.py)
    "own_companions": "20c",   # companions players made themselves (companionlib.py), and the library's
    "serious": "20.5a",        # fights with something at stake, run by the server (serious.py)
    "parties": "20a",          # players who stay together (parties.py, partyplay.py)
    "look_faces": "19f.1.5",   # up to 64 faces, a look's own among them (portraits.py, lookfaces.py)
}
MISSING = "This server's version doesn't have this."

_LABEL = re.compile(r"[0-9A-Za-z][0-9A-Za-z .]{0,11}")


def clean(label):
    """A version as another copy sent it, checked: a short label, or None."""
    if not isinstance(label, str):
        return None
    label = " ".join(label.split())
    return label if _LABEL.fullmatch(label) else None


def _place(label):
    return HISTORY.index(label) if label in HISTORY else None


def compare(a, b=VERSION):
    """-1 if a is older than b, 0 if they're the same, 1 if a is newer, None if that
    can't be told (one is missing, or neither is known here)."""
    a, b = clean(a), clean(b)
    if a is None or b is None:
        return None
    if a == b:
        return 0
    pa, pb = _place(a), _place(b)
    if pa is not None and pb is not None:
        return -1 if pa < pb else 1
    if pa is not None:      # b isn't known here: it came after this copy
        return -1
    if pb is not None:
        return 1
    return None


def differs(label, base=VERSION):
    """Known to be another version than base (a missing version doesn't count)."""
    label, base = clean(label), clean(base)
    return label is not None and base is not None and label != base


def shown(label):
    """A version as it's written on screen."""
    label = clean(label)
    if label is None:
        return "unknown"
    return "16b or before" if label == OLD else label


def note(label, base=VERSION):
    """"older version (16a)" / "newer version (16d)" / "different version (x)" when
    label differs from base; None when it's the same or isn't known."""
    if not differs(label, base):
        return None
    order = compare(label, base)
    kind = "older" if order == -1 else "newer" if order == 1 else "different"
    return f"{kind} version ({shown(label)})"


def mismatch(name, label, base=VERSION):
    """A sentence for questions (challenges, co-op) when someone is on another version."""
    what = note(label, base)
    if what is None:
        return ""
    article = "an" if what[0] in "aeiou" else "a"
    return f"{name} is on {article} {what}, so it may not go the same for both of you."


def has(label, feature):
    """Whether a copy of version `label` has `feature` (FEATURES). An unknown or missing
    version: newer ones are assumed to have it, missing ones not."""
    first = FEATURES.get(feature)
    if first is None:
        return True
    order = compare(label, first)
    return order is not None and order >= 0


# (19e fix 2) Settings > Master server > Automatic: the file that says where the master server
# is (masterfind.py), so players find join codes, the game list and the library without
# typing anything. It's master.txt in the game's repository; its address here is the one that
# serves the file itself, not GitHub's page about it.
MASTER_FILE_URL = "https://raw.githubusercontent.com/Rayiscool1234/Linked-reAlity/master/master.txt"
# (19f.3) The page of the newest published release, in the same repository (updatenotice.py)
RELEASES_URL = "https://github.com/{}/{}/releases/latest".format(*MASTER_FILE_URL.split("/")[3:5])
# (18c; 19e fix 2) What Automatic uses while that file has never been read ("" = nothing)
MASTER_SERVER = ""
