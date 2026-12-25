"""The word filter (step 12): words you'd rather not see in chat show as ****, on your own
screen only. Others see what was sent, and nothing is stopped on the server.

    words = WordFilter()          # UserData/wordfilter.txt
    words.clean("some text")      # the text with listed words starred out

It's off until turned on in Settings > Chat. The first time, wordfilter.txt is made from
STARTER; after that it's yours to edit (one word or phrase per line, # for notes) and
changes count straight away. Each word also catches its usual endings (s, es, ed, er,
ers, ing, in, y), but only whole words, so "ass" doesn't star out "class". Catching
spellings meant to slip past it (sh1t, s h i t) is for later.
"""
import os
import re
from typing import Any

from paths import USER_DIR

FILTER_FILE = USER_DIR / "wordfilter.txt"
MAX_WORDS = 2000
STARTER = """# Your word filter: chat words on this list show as **** on your screen only.
# One word or phrase per line. Endings like s, ed, er and ing are caught too.
# Lines starting with # are notes. Delete a line to see that word again.
fuck
motherfucker
shit
bullshit
bitch
bastard
asshole
dickhead
cunt
twat
wanker
prick
slut
whore
cock
pussy
retard
fag
faggot
nigger
nigga
chink
spic
kike
tranny
"""
ENDINGS = r"(?:s|es|ed|er|ers|ing|in|y)?"


class WordFilter:
    def __init__(self, path=FILTER_FILE):
        self.path = path
        self.pattern = None
        self.stamp = None       # the file's (mtime, size) when last read

    def ensure_file(self):
        """Make the list from the starter one if there isn't one yet. Returns its path."""
        if not self.path.exists():
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(STARTER, encoding="utf-8")
            except OSError as err:
                print(f"[filter] couldn't make {self.path.name}: {err}")
        return self.path

    def clean(self, text):
        self._refresh()
        if self.pattern is None or not text:
            return text
        return self.pattern.sub(lambda m: "*" * len(m.group(0)), text)

    def _refresh(self):
        try:
            info = os.stat(self.path)
            stamp = (info.st_mtime, info.st_size)
        except OSError:
            self.pattern, self.stamp = None, None
            return
        if stamp == self.stamp:
            return
        self.stamp = stamp
        try:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            self.pattern = None
            return
        words: Any = []
        for line in lines:
            word = " ".join(line.strip().lower().split())
            if word and not word.startswith("#") and len(word) <= 60:
                words.append(word)
        words = sorted(set(words), key=len, reverse=True)[:MAX_WORDS]
        if not words:
            self.pattern = None
            return
        parts = [r"\s+".join(re.escape(w) for w in word.split(" ")) for word in words]
        whole = r"(?<![^\W_])(?:" + "|".join(parts) + ")" + ENDINGS + r"(?![^\W_])"
        self.pattern = re.compile(whole, re.IGNORECASE)
