"""Finding the master server by itself (19e fix 2), so nobody has to type its address.

The address is kept online, in a small text file in the game's repository: master.txt.
A copy of the game set to Automatic (Settings > Master server) reads it when it starts, in
the background, and remembers the last address it found for when the file can't be read.
To move the server, change that one file: every game finds the new address by itself.

    finder = MasterFinder()
    finder.start()            looks it up on a thread of its own; the game never waits
    finder.poll()             each frame: True once, when a look-up has just ended
    finder.looking            it's still looking
    finder.state              "new", "found", "none" (the file says there's no server now) or "failed"
    finder.why                when it failed: "internet", "certificate" or "file" (see reason)
    finder.address            what it found: "example.com" or "example.com:7780" ("" for none)
    finder.refresh()          looks again if the last answer is old or it failed a while ago
    find_now()                waits for the answer instead (server.py --master auto)

Whoever can change that file decides which server every game talks to, so it's read over
https only (never with the checks turned off), only the first 4 KB of it, and only
something that is an address is used: anything else counts as not found.

(19e fix 3) The game brings the list of certificate authorities that sites are checked with
(Assets/certificates.pem) and uses it beside the computer's own. A new Windows PC knows only a
few, and fetches one when a program that uses Windows' own https needs it; Python doesn't, so
there GitHub couldn't be checked and Automatic never found the server.
"""
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request

from netproto import MASTER_PORT, parse_address
from paths import ASSETS_DIR
from versions import MASTER_FILE_URL

TIMEOUT = 6.0          # seconds to answer
MAX_SIZE = 4096
TRY_AGAIN = 20.0       # after it failed: seconds before the next try
FRESH_FOR = 600.0      # how long an answer counts as new
CERTIFICATES = ASSETS_DIR / "certificates.pem"   # (19e fix 3) the game's own list
# Where Macs and Linux keep theirs. Python knows its own place for them, but a copy of the
# game made into a program may not find it there
SYSTEM_CERTIFICATES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                       "/etc/ssl/ca-bundle.pem")
_HOST = re.compile(r"[0-9A-Za-z._:-]{1,253}")


def _checks():
    """What to check the site with, in turn: every list there is together (the computer's own
    may have one that a company or an antivirus program added), then only the game's, in case
    something in the others gets in the way."""
    everything = ssl.create_default_context()
    for path in (CERTIFICATES,) + SYSTEM_CERTIFICATES:
        if os.path.isfile(path):
            try:
                everything.load_verify_locations(cafile=str(path))
            except (ssl.SSLError, OSError) as err:
                print(f"[master] Couldn't read the certificates in {path}: {err}")
    yield everything
    if os.path.isfile(CERTIFICATES):
        yield ssl.create_default_context(cafile=str(CERTIFICATES))


def fetch(url, timeout=TIMEOUT):
    """The file's bytes. Raises OSError (urllib's errors are kinds of it)."""
    if not url.lower().startswith("https://"):
        raise OSError("the address file must be on https")
    request = urllib.request.Request(url, headers={"User-Agent": "LinkedReality", "Cache-Control": "no-cache"})
    problem = None
    for context in _checks():
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=context) as answer:
                if not answer.geturl().lower().startswith("https://"):
                    raise OSError("the address file moved off https")
                return answer.read(MAX_SIZE + 1)
        except urllib.error.URLError as err:
            if not isinstance(err.reason, ssl.SSLCertVerificationError):
                raise
            problem = problem or err
    raise problem


def reason(err):
    """What went wrong, for the player: "certificate" (the site couldn't be checked: most often
    the computer's date is wrong, or something on the network stands in between), "file" (GitHub
    answered, but not with an address) or "internet" (it wasn't reached)."""
    cause = getattr(err, "reason", None)
    if isinstance(err, ssl.SSLCertVerificationError) or isinstance(cause, ssl.SSLCertVerificationError):
        return "certificate"
    if isinstance(err, (urllib.error.HTTPError, ValueError)):
        return "file"
    return "internet"


def read_address(data):
    """What the file says: its first line that isn't empty or a # note, checked ("" when
    there's none, so there's no server now). Raises ValueError when it isn't an address."""
    if len(data) > MAX_SIZE:
        raise ValueError("the address file is too big")
    for line in data.decode("utf-8-sig").splitlines():   # (UnicodeDecodeError is a ValueError)
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        host, _port = parse_address(line, default_port=MASTER_PORT)
        if not _HOST.fullmatch(host):
            raise ValueError(f"'{line[:60]}' isn't an address")
        return line
    return ""


class MasterFinder:
    def __init__(self, url=MASTER_FILE_URL):
        self.url = url
        self.state = "new"
        self.address = ""
        self.problem = None      # why it failed, for the console
        self.why = None          # (19e fix 3) ...and in one word, for the player (reason)
        self.ended = 0.0         # when the last look-up ended (time.monotonic)
        self._thread = None
        self._answer = None      # (state, address, problem, why) from the thread

    @property
    def looking(self):
        return self._thread is not None

    def start(self):
        """Look it up now, unless it already is."""
        if self._thread is None:
            self._answer = None
            self._thread = threading.Thread(target=self._look, name="master address", daemon=True)
            self._thread.start()

    def refresh(self):
        """Look again if it's time to: nothing asked yet, it failed a while ago, or the
        answer is old (the server may have moved while the game was open)."""
        waited = time.monotonic() - self.ended
        if self.state == "new" or waited >= (TRY_AGAIN if self.state == "failed" else FRESH_FOR):
            self.start()

    def poll(self):
        """Take in a finished look-up. True when one just ended."""
        if self._thread is None or self._answer is None:
            return False
        self.state, self.address, self.problem, self.why = self._answer
        self._thread, self._answer = None, None
        self.ended = time.monotonic()
        return True

    def _look(self):
        try:
            address = read_address(fetch(self.url))
            self._answer = ("found" if address else "none", address, None, None)
        except Exception as err:   # (whatever went wrong out there, the game goes on without it)
            self._answer = ("failed", "", f"{type(err).__name__}: {err}", reason(err))


def find_now(url=MASTER_FILE_URL):
    """The address, waiting for it ("" when there's no server now). Raises OSError or ValueError."""
    return read_address(fetch(url))
