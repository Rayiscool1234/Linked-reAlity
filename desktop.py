"""Talking to the operating system: file pickers, opening a folder and the clipboard.

File pickers use tkinter, which comes with standard Python. If it's missing,
dialogs_available() is False and players can drag files onto the window instead.
The pickers block the game until the player chooses, which is fine in a menu.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import webbrowser   # (19f.3)
from pathlib import Path


def dialogs_available():
    return importlib.util.find_spec("tkinter") is not None


def pick_folder(title="Choose a folder"):
    """Ask for a folder. Returns a Path, or None if cancelled or unavailable."""
    return _ask(lambda filedialog, root: filedialog.askdirectory(parent=root, title=title,
                                                                 mustexist=True))


def pick_zip(title="Choose a .zip file"):
    """Ask for a .zip file. Returns a Path, or None if cancelled or unavailable."""
    return _ask(lambda filedialog, root: filedialog.askopenfilename(
        parent=root, title=title, filetypes=[("Zip files", "*.zip"), ("All files", "*.*")]))


def pick_file(title="Choose a file", kinds=(("All files", "*.*"),)):
    """Ask for a file of the given kinds [(name, "*.json *.zip")]. Returns a Path, or None."""
    return _ask(lambda filedialog, root: filedialog.askopenfilename(parent=root, title=title,
                                                                    filetypes=list(kinds)))


def open_folder(path):
    """Show a folder in Explorer / Finder / the file manager. Returns False if that failed."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(path)  # Windows only
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as err:
        print(f"[desktop] Couldn't open {path}: {err}")
        return False
    return True


def open_file(path):
    """Open a file in its usual program (a .txt in Notepad, say). Returns False if that failed."""
    try:
        if sys.platform == "win32":
            os.startfile(path)  # Windows only
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as err:
        print(f"[desktop] Couldn't open {path}: {err}")
        return False
    return True


def open_page(url):
    """(19f.3) Open a web page in the browser. Returns False if that failed."""
    if not url.startswith("https://"):
        return False
    try:
        return bool(webbrowser.open(url))
    except (webbrowser.Error, OSError) as err:
        print(f"[desktop] Couldn't open the browser: {err}")
        return False


def _clipboard_tools():
    """(19e fix 2) (the program that copies, the one that pastes) where the system has them.
    A Mac's own two; on Linux whichever is installed, because there text copied with tkinter
    is gone as soon as its window is. None: tkinter does it (always so on Windows)."""
    if sys.platform == "darwin":
        return ["pbcopy"], ["pbpaste"]
    if sys.platform.startswith("linux"):
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy") and shutil.which("wl-paste"):
            return ["wl-copy"], ["wl-paste", "--no-newline"]
        if os.environ.get("DISPLAY") and shutil.which("xclip"):
            return ["xclip", "-selection", "clipboard"], ["xclip", "-selection", "clipboard", "-o"]
    return None


def _run_tool(command, text=None):
    """Run one of them: its output as text ("" when copying), or None if it didn't work."""
    env = dict(os.environ, LC_CTYPE="UTF-8") if sys.platform == "darwin" else None   # (or a Mac turns é into ?)
    try:
        done = subprocess.run(command, input=None if text is None else text.encode("utf-8"), env=env, timeout=2,
                              stdout=subprocess.PIPE if text is None else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as err:
        print(f"[desktop] {command[0]}: {err}")
        return None
    if done.returncode != 0:   # (also: nothing copied yet)
        return None
    return done.stdout.decode("utf-8", errors="replace") if text is None else ""


def paste_text():
    """(19e fix 2) The text on the clipboard, or "" when there's none (or it can't be read)."""
    tools = _clipboard_tools()
    if tools is not None:
        text = _run_tool(tools[1])
        if text is not None:
            return text
    try:
        import tkinter
    except ImportError:
        return ""
    try:
        root = tkinter.Tk()
    except tkinter.TclError as err:
        print(f"[desktop] Clipboard unavailable: {err}")
        return ""
    try:
        root.withdraw()
        root.update()   # (or what this game copied last is still there after another program copied)
        return str(root.clipboard_get())
    except tkinter.TclError:   # (it's empty, or holds a picture or files)
        return ""
    finally:
        root.destroy()


def copy_text(text):
    """Put text on the clipboard. Returns False if that isn't possible here."""
    tools = _clipboard_tools()   # (19e fix 2)
    if tools is not None and _run_tool(tools[0], text) is not None:
        return True
    try:
        import tkinter
    except ImportError:
        return False
    try:
        root = tkinter.Tk()
    except tkinter.TclError as err:
        print(f"[desktop] Clipboard unavailable: {err}")
        return False
    try:
        root.withdraw()
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()   # hand it to the system before the window goes away
    except tkinter.TclError as err:
        print(f"[desktop] Couldn't copy: {err}")
        return False
    finally:
        root.destroy()
    return True


def _ask(show):
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return None
    try:
        root = tkinter.Tk()
    except tkinter.TclError as err:
        print(f"[desktop] File dialog unavailable: {err}")
        return None
    try:
        root.withdraw()
        root.attributes("-topmost", True)  # keep the dialog above the game window
        chosen = show(filedialog, root)
    finally:
        root.destroy()
    return Path(chosen) if chosen else None
