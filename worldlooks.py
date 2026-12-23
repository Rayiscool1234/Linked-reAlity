"""(19f.1.5) The looks your worlds bring with them: every installed (or downloaded) world's looks/ folder, so a
character can wear one without anything being imported first.

    assets = list_world_looks(first=world_root)     # [assets.Asset], source "world"; that world's first
    asset.world                                     # the world's name ("DELTARUNE Chapter 1")

Picking one gives the character its own copy (characters.py: "sprite": ":own"), with the look's
faces (lookfaces.py), so it goes with them to every other world and server. In the lists its
name is "@<world id>:<look>", so it never stands in for one of yours with the same name.
"""
from pathlib import Path

from assets import LOOK, world_assets
from downloads import list_downloads
from world_library import list_worlds


def list_world_looks(first=None, entries=None):
    """Every usable look in the installed worlds, and in the ones downloaded from servers (the newest
    copy of each); `first`: a world's folder to start with."""
    first = Path(first).resolve() if first is not None else None
    if entries is None:
        entries = [e for e in list_worlds() if e.info is not None]
        have = {e.info.id for e in entries}
        for entry in list_downloads():
            if entry.info.id not in have or Path(entry.root).resolve() == first:
                have.add(entry.info.id)
                entries.append(entry)
    entries = sorted((e for e in entries if e.info is not None),
                     key=lambda e: Path(e.root).resolve() != first)
    found, seen = [], set()
    for entry in entries:
        for asset in world_assets(Path(entry.root), LOOK):
            if not asset.usable or asset.fingerprint in seen:   # (the same look in two worlds: once)
                continue
            seen.add(asset.fingerprint)
            asset.world = entry.info.name
            asset.name = f"@{entry.info.id}:{asset.name}"
            found.append(asset)
    return found
