"""(19f.3) Is there a newer version of the game? Asked once, when the game starts, on a thread
of its own; the title screen says so, with a button that opens the download page.

    notice = UpdateNotice()
    notice.start()
    notice.poll()        each frame: True once, when there turned out to be a newer version
    notice.version       "19g" ("" while there's none to tell about)
    notice.url           its page

It looks at GitHub's Releases page of the game's repository: the newest release's address ends
in its name ("v19g", "v19e-fix-2" for "19e fix 2"). Only a published release counts, not a
push. Nothing is downloaded, and nothing is sent but the question. When it can't be reached,
or the answer isn't a version, it stays quiet.
"""
import re
import threading
from typing import Any
import urllib.request
from urllib.parse import unquote, urlsplit

from masterfind import _checks
from versions import RELEASES_URL, VERSION, clean, compare

TIMEOUT = 8.0
_LABEL = re.compile(r"\d{1,3}[a-z]?(\.\d{1,3}){0,3}( fix \d{1,2})?")


def newest_page(url=RELEASES_URL, timeout=TIMEOUT):
    """The address of the newest release's page (GitHub sends .../releases/latest there).
    Raises OSError."""
    if not url.lower().startswith("https://"):
        raise OSError("the Releases page must be on https")
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "LinkedReality"})
    problem = None
    for context in _checks():
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=context) as answer:
                return answer.geturl()
        except OSError as err:
            problem = problem or err
    raise problem or OSError("no answer")


def version_of(page, releases=RELEASES_URL):
    """The version a release's page is for, or None: only a page of this repository, whose
    name is a version."""
    base = releases.rsplit("/", 1)[0] + "/tag/"
    if not page.lower().startswith(base.lower()):
        return None
    tag = unquote(urlsplit(page).path.rsplit("/", 1)[-1])
    label = re.sub(r"[-_ ]+", " ", tag[1:] if tag[:1] in "vV" else tag).strip().lower()
    return clean(label) if _LABEL.fullmatch(label) else None


def newer(page):
    """(version, page) if that release is newer than this copy, else None."""
    version = version_of(page)
    return (version, page) if version is not None and compare(version, VERSION) == 1 else None


class UpdateNotice:
    def __init__(self, ask=newest_page):
        self.ask = ask
        self.version, self.url = "", ""
        self.button: Any = None   # (20.5a fix 1) the title screen's button for it (main.py)
        self._found = None
        self._thread = None

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._look, daemon=True, name="update-notice")
            self._thread.start()

    def _look(self):
        try:
            self._found = newer(self.ask())
        except Exception as err:   # (whatever goes wrong here, the game doesn't mind)
            print(f"[update] Couldn't ask for the newest version ({type(err).__name__}).")

    def poll(self):
        if self._found is None:
            return False
        (self.version, self.url), self._found = self._found, None
        return True
