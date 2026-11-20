"""Who you are online: a key made on your own computer the first time you play online.

    me = load_identity()                  # creates UserData/identity.json if needed
    signature = me.sign(b"...")
    verify(me.public_hex, b"...", signature_hex)

Servers know you by your public key (and a shorter player id made from it), so no
account or master server is needed: it works on any server, even if the master is
gone. Joining, a server sends a random challenge and you sign it with your secret key,
which never leaves your computer. Copy identity.json to keep being "you" on another
computer; if you lose it, servers see a new player (your characters' progress on those
servers stays tied to the old key).

The secret is a plain file in UserData, like a browser's saved login: anyone with your
UserData folder can play as you.
"""
import contextlib
import hashlib
import os
import re
import secrets

import ed25519
from paths import USER_DIR
from saves import read_json, write_json_atomic

IDENTITY_FILE = USER_DIR / "identity.json"
FORMAT = 1
_HEX64 = re.compile(r"[0-9a-f]{64}")


class Identity:
    def __init__(self, secret):
        self.secret = secret
        self.public = ed25519.public_key(secret)

    @property
    def public_hex(self):
        return self.public.hex()

    @property
    def player_id(self):
        return player_id(self.public_hex)

    def sign(self, message):
        return ed25519.sign(self.secret, message).hex()


def load_identity(path=IDENTITY_FILE):
    """Your identity, made (and saved) the first time. A damaged file is kept as .bak and
    a new identity is made, with a message in the console."""
    if path.exists():
        try:
            data = read_json(path, 4096)
            secret_hex = data.get("secret") if isinstance(data, dict) else None
            if not isinstance(secret_hex, str) or not _HEX64.fullmatch(secret_hex):
                raise ValueError("it has no valid secret key")
            identity = Identity(bytes.fromhex(secret_hex))
            if data.get("public") not in (None, identity.public_hex):
                raise ValueError("its public key doesn't match its secret key")
            return identity
        except (OSError, ValueError) as err:
            backup = path.with_name(path.name + ".bak")
            with contextlib.suppress(OSError):
                os.replace(path, backup)
            print(f"[identity] {path.name} couldn't be used ({err}); kept as {backup.name}, "
                  "making a new identity")
    identity = Identity(secrets.token_bytes(32))
    try:
        write_json_atomic(path, {"format": FORMAT, "public": identity.public_hex,
                                 "secret": identity.secret.hex()})
    except OSError as err:
        print(f"[identity] Couldn't save your identity ({err}); it lasts until you quit")
    return identity


def verify(public_hex, message, signature_hex):
    """True if signature_hex is `message` signed by the key public_hex. Never raises."""
    try:
        return ed25519.verify(bytes.fromhex(public_hex), message, bytes.fromhex(signature_hex))
    except (ValueError, TypeError):
        return False


def player_id(public_hex):
    """A short, stable id for a public key (used for folders and lists)."""
    return hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:24]


def valid_public(value):
    return isinstance(value, str) and bool(_HEX64.fullmatch(value))
