"""Crash reports: an error that ends the game (or one of its threads, like a server you
host) is added to UserData/crash.log with when it happened and which version it was, so
a player can send you the file. The error still goes where it always did: the console
when run from PyCharm, the error box in a release.

    import crashlog
    crashlog.install()     # first thing in main.py

The file grows with each crash and starts over once it's larger than MAX_BYTES.
"Linked Reality.exe --crash-test" crashes on purpose straight away, to try it.
"""
import sys
import threading
import time
import traceback

from paths import USER_DIR

LOG = USER_DIR / "crash.log"
MAX_BYTES = 256 * 1024
TEST_FLAG = "--crash-test"


def write(exc_type, exc, tb, where="the game"):
    """Add one crash to the log. Never raises (a crash report mustn't cause another)."""
    try:
        import versions
    except ImportError:
        versions = None
    version = versions.VERSION if versions is not None else "?"
    # noinspection PyBroadException
    try:
        USER_DIR.mkdir(parents=True, exist_ok=True)
        if LOG.is_file() and LOG.stat().st_size > MAX_BYTES:
            LOG.write_text("", encoding="utf-8")   # (too large: starts over)
        lines = "".join(traceback.format_exception(exc_type, exc, tb))
        with open(LOG, "a", encoding="utf-8") as log:
            log.write(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')}  Linked Reality {version}  ({where}) ===\n"
                      f"{lines}\n")
    except Exception:
        pass


def install(argv=None):
    """Write every crash to the log, then hand it on as before."""
    before = sys.excepthook

    def on_crash(exc_type, exc, tb):
        if not issubclass(exc_type, KeyboardInterrupt):   # (Ctrl+C in a console isn't a crash)
            write(exc_type, exc, tb)
        before(exc_type, exc, tb)

    before_thread = threading.excepthook

    def on_thread_crash(args):
        if args.exc_type is not SystemExit:
            name = args.thread.name if args.thread is not None else "?"
            write(args.exc_type, args.exc_value, args.exc_traceback, f"thread {name}")
        before_thread(args)

    sys.excepthook = on_crash
    threading.excepthook = on_thread_crash
    if TEST_FLAG in (sys.argv if argv is None else argv):
        raise RuntimeError(f"A crash on purpose, asked for with {TEST_FLAG}.")
