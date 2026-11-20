"""Talking to the operating system: file pickers, opening a folder and the clipboard.

File pickers use tkinter, which comes with standard Python. If it's missing,
dialogs_available() is False and players can drag files onto the window instead.
The pickers block the game until the player chooses, which is fine in a menu.
"""
import importlib.util
import os
import subprocess
import sys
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


def copy_text(text):
    """Put text on the clipboard. Returns False if that isn't possible here."""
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
