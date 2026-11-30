"""Make a release of Linked Reality: one folder people unzip and run, with no Python,
pip or terminal needed and no .py files in it.

    python release/build_release.py           shows what it will make, asks, then builds
    python release/build_release.py --check   only shows what would go in (builds nothing)
    python release/build_release.py --yes     builds without asking

It runs only when you run it. Answering anything but y stops it with nothing changed;
Ctrl+C (or PyCharm's red square) stops it part way, leaving half-made files only in
release/build and release/dist, which the next build replaces. The zip is written under a
temporary name and renamed at the very end, so a stopped build never leaves a zip that
looks finished.

What it makes (release/Linked Reality <version>.zip, holding one folder):
    Linked Reality.exe and _internal/   made by PyInstaller: Python, pygame and the game's code
    Assets/, Fonts/, Worlds/            copied from the game folder
    Read me.txt, licences/              from release/ (with the version filled in), plus the
                                        licence files of Python and pygame from this Python
UserData/ is never in it: each player's game makes its own (identity.json is a private key).

Needs PyInstaller in the Python that runs this (the game's .venv):
    python -m pip install pyinstaller        (or, if you use uv: uv add --dev pyinstaller)
A build is for the system it's made on: build on Windows for Windows players.
"""
import argparse
import importlib.metadata
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePath

RELEASE = Path(__file__).resolve().parent
ROOT = RELEASE.parent
NAME = "Linked Reality"
SHIP = ("Assets", "Fonts", "Worlds")               # copied in beside the .exe
JUNK = {".ds_store", "thumbs.db", "desktop.ini", "__pycache__", "__macosx"}
PROGRAMS = {".py", ".pyc", ".pyw", ".exe", ".bat", ".cmd", ".ps1", ".vbs", ".sh", ".dll", ".so", ".dylib"}
NEVER = {"identity.json", "userdata", ".git", ".venv", ".idea", "deploy", "tests.md", "this_is_a_test_copy"}


class BuildError(Exception):
    """Why the build stopped."""


def version():
    """VERSION from versions.py (read, not imported, so nothing of the game runs)."""
    found = re.search(r'^VERSION\s*=\s*"([^"]+)"', (ROOT / "versions.py").read_text(encoding="utf-8"), re.M)
    if not found:
        raise BuildError("Couldn't find VERSION in versions.py.")
    return found.group(1)


def own_modules():
    """The names of the game's own .py files (none may end up beside the .exe)."""
    return {p.name.lower() for p in ROOT.glob("*.py")}


def _skipped(path):
    return path.name.lower() in JUNK or path.name.startswith(".")


def shipped_files():
    """{folder: [files]} of what's copied in from the game folder (clutter left out)."""
    out = {}
    for folder in SHIP:
        base = ROOT / folder
        if not base.is_dir():
            raise BuildError(f"The game's {folder} folder is missing.")
        out[folder] = sorted(p for p in base.rglob("*")
                             if p.is_file() and not any(_skipped(Path(part)) for part in p.relative_to(base).parts))
    return out


def check_sources(files):
    """Anything private or runnable in what's copied in stops the build."""
    problems = []
    for folder, paths in files.items():
        for path in paths:
            rel = path.relative_to(ROOT)
            lowered = [part.lower() for part in rel.parts]
            if any(part in NEVER for part in lowered):
                problems.append(f"{rel.as_posix()} (private, or not part of the game)")
            elif path.suffix.lower() in PROGRAMS:
                problems.append(f"{rel.as_posix()} (a program or script)")
    return problems


def check_build(folder, exe_name):
    """What's wrong with a finished build folder ([] when nothing)."""
    problems = []
    if not (folder / exe_name).is_file():
        problems.append(f"{exe_name} is missing")
    if not (folder / "_internal").is_dir():
        problems.append("_internal is missing")
    own = own_modules()
    tops = {folder, folder / "_internal"}   # (where a .py of the game's would land if it were copied in)
    for path in folder.rglob("*"):
        rel = path.relative_to(folder).as_posix()
        name = path.name.lower()
        if name in NEVER:
            problems.append(f"{rel} (private, or not part of the game)")
        elif path.is_file() and ((name in own and path.parent in tops)
                                 or (name.startswith("test_") and name.endswith(".py"))):
            problems.append(f"{rel} (the game's source code)")
    for folder_name in SHIP + ("licences",):
        if not (folder / folder_name).is_dir():
            problems.append(f"{folder_name} is missing")
    if not (folder / "Read me.txt").is_file():
        problems.append("Read me.txt is missing")
    return problems


def _size(paths):
    return sum(p.stat().st_size for p in paths)


def _mb(n):
    return f"{n / 1024 / 1024:.1f} MB"


def describe(ver, files):
    exe = f"{NAME}.exe" if os.name == "nt" else NAME
    lines = [f"Release: {NAME} {ver}", "",
             f"  {exe} and _internal/   made by PyInstaller (Python, pygame and the game's code, no .py files)"]
    for folder, paths in files.items():
        lines.append(f"  {folder + '/':<20}{len(paths)} file{'' if len(paths) == 1 else 's'}, {_mb(_size(paths))}")
    lines += ["  Read me.txt, licences/",
              "", f"Into: release/{NAME} {ver}.zip (replacing one of that name)",
              "Working folders: release/build and release/dist (PyInstaller replaces what it made there before)"]
    return "\n".join(lines)


def pyinstaller_ready():
    return importlib.util.find_spec("PyInstaller") is not None


def run_pyinstaller(dist, work):
    """PyInstaller: one folder, no console window, with the icon. Raises BuildError."""
    icon = RELEASE / "icon.ico"
    args = [sys.executable, "-m", "PyInstaller", str(ROOT / "main.py"),
            "--name", NAME, "--onedir", "--windowed", "--noconfirm", "--clean",
            "--distpath", str(dist), "--workpath", str(work), "--specpath", str(work),
            "--paths", str(ROOT)]
    if icon.is_file():
        args += ["--icon", str(icon)]
    result = subprocess.run(args, cwd=str(ROOT))
    if result.returncode != 0:
        raise BuildError(f"PyInstaller stopped with an error (code {result.returncode}); its messages are above.")


def copy_in(target, files, ver):
    """Assets, Fonts and Worlds, the Read me and the licences, beside the .exe."""
    for folder, paths in files.items():
        for path in paths:
            out = target / path.relative_to(ROOT)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out)
    text = (RELEASE / "Read me.txt").read_text(encoding="utf-8").replace("{version}", ver)
    (target / "Read me.txt").write_text(text, encoding="utf-8", newline="\r\n")
    licences = target / "licences"
    licences.mkdir(exist_ok=True)
    for path in sorted((RELEASE / "licences").glob("*")):
        if path.is_file() and not _skipped(path):
            text = path.read_text(encoding="utf-8").replace("{version}", ver)
            (licences / path.name).write_text(text, encoding="utf-8", newline="\r\n")
    return gather_licences(licences)


def gather_licences(licences):
    """Python's and pygame's own licence files, from the Python running this. Returns what
    couldn't be found (named in Notices.txt anyway, with where to read it)."""
    missing = []
    python = next((Path(sys.base_prefix) / n for n in ("LICENSE.txt", "LICENSE")
                   if (Path(sys.base_prefix) / n).is_file()), None)
    if python is not None:
        shutil.copy2(python, licences / "Python LICENSE.txt")
    else:
        missing.append("Python's LICENSE.txt")
    found = 0
    try:
        dist = importlib.metadata.distribution("pygame")
        for file in dist.files or []:
            name = PurePath(str(file)).name
            if re.search(r"licen[cs]e|copying|lgpl", name, re.I):
                source = Path(dist.locate_file(file))
                if source.is_file():
                    shutil.copy2(source, licences / f"pygame {name}")
                    found += 1
    except importlib.metadata.PackageNotFoundError:
        pass
    if not found:
        missing.append("pygame's licence file")
    return missing


def make_zip(folder, zip_path, top):
    """The folder as top/ inside zip_path, written as .part first and renamed at the end."""
    temp = zip_path.with_name(zip_path.name + ".part")
    count = 0
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, f"{top}/{path.relative_to(folder).as_posix()}")
                count += 1
    os.replace(temp, zip_path)
    return count


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description="Make a release of Linked Reality.")
    parser.add_argument("--check", action="store_true", help="only show what would go in; build nothing")
    parser.add_argument("--yes", action="store_true", help="build without asking")
    options = parser.parse_args(argv)
    try:
        ver = version()
        files = shipped_files()
        print(describe(ver, files))
        problems = check_sources(files)
        if problems:
            raise BuildError("These can't go in a release:\n  " + "\n  ".join(problems[:20]))
        print("\nNothing private or runnable found in Assets, Fonts or Worlds.")
        ready = pyinstaller_ready()
        print("PyInstaller: " + ("ready" if ready else "not installed in this Python"))
        if options.check:
            print("\n(--check: nothing was built.)")
            return 0
        if not ready:
            raise BuildError("Install PyInstaller into the game's .venv first:\n"
                             "  python -m pip install pyinstaller\n"
                             "  (or, only if you use uv: uv add --dev pyinstaller)")
        if not options.yes:
            try:
                answer = ask(f"\nBuild {NAME} {ver} now? (y/N) ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in ("y", "yes"):
                print("Stopped: nothing was changed.")
                return 1
        dist, work = RELEASE / "dist", RELEASE / "build"
        run_pyinstaller(dist, work)
        target = dist / NAME
        missing = copy_in(target, files, ver)
        exe = f"{NAME}.exe" if os.name == "nt" else NAME
        problems = check_build(target, exe)
        if problems:
            raise BuildError("The build isn't right, so no zip was made:\n  " + "\n  ".join(problems[:20]))
        zip_path = RELEASE / f"{NAME} {ver}.zip"
        count = make_zip(target, zip_path, f"{NAME} {ver}")
        print(f"\nMade {zip_path.relative_to(ROOT)}: {count} files, {_mb(zip_path.stat().st_size)}.")
        for item in missing:
            print(f"Note: couldn't find {item} to put in licences/ (Notices.txt says where to read it).")
        print("Unzip it somewhere new (not inside the game folder) and play it before sharing.")
        return 0
    except BuildError as err:
        print(f"\nStopped: {err}")
        return 1
    except KeyboardInterrupt:
        print("\nStopped part way. Half-made files are only in release/build and release/dist; "
              "the next build replaces them. No zip was made.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
