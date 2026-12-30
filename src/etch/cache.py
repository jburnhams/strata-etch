"""The size of the drawn-files cache (`settings.cache_dir()`).

Everything in it is made again when it is asked for. What can never be used again (a file made by an older version of
its maker) or has gone unused for a month is removed. Room is kept for new things: past `ROOM` of the `cache_gb` setting,
files go until it is under again, replaced prepared copies first and then whatever has gone longest unused, so that how
long anything stays depends on how much else there is. A file's modification time says when it was last used (`used`; access times are off on most
disks). Downloaded scans and material swatches are small, fixed sets and are neither counted nor removed."""

import os
import re
import time

from strata_python.model3d import detail, still

from etch import settings

KEPT_FOLDERS = ("scans", "swatches")  # downloads and pictures made ahead: they do not grow with use
AHEAD = os.path.join("looks", "ahead")
ROOM = 0.8  # the share of the cap that is used at most after a trim; the rest is free for new things
STALE_S = 30 * 86400.0  # unused this long, a file made on request goes; `ahead.tidy` looks after the prepared ones
TOUCH_S = 3600.0  # a use this soon after the last one is not noted: the time is also the file's ETag
RECENT_S = 900.0  # never removed this soon after being made or used: something may be about to send it


def cap() -> int:
    return int(float(settings.SETTINGS.get("cache_gb")) * 1e9)


def used(path: str) -> str:
    """Note that the cached file at `path` was asked for; any other file is left alone. Returns `path`."""
    if path.startswith(settings.cache_dir() + os.sep):
        try:
            if time.time() - os.stat(path).st_mtime > TOUCH_S:
                os.utime(path)
        except OSError:  # removed meanwhile: whoever opens it finds out
            pass
    return path


def _entries() -> dict[str, tuple[float, int, list[str]]]:
    """What can be removed, each as (last used, bytes, files). The files of one prepared scene (`<name>-scene.*`), and the
    two maps of one canopy, are one entry, as half a pair is no use."""
    root = settings.cache_dir()
    found: dict[str, tuple[float, int, list[str]]] = {}
    for folder, folders, files in os.walk(root):
        here = os.path.relpath(folder, root)
        if here == ".":
            folders[:] = [f for f in folders if f not in KEPT_FOLDERS and not f.startswith("tmp")]
        elif here == AHEAD:
            folders[:] = []  # the pointers: `ahead.tidy` drops those whose files have gone
        for file in files:
            if file.endswith((".lock", ".tmp")):  # held by whoever is writing
                continue
            path = os.path.join(folder, file)
            try:
                stat = os.stat(path)
            except FileNotFoundError:
                continue
            key = path
            if here == AHEAD:
                key = os.path.join(folder, file.split("-", 1)[0])
            elif file.startswith("canopy-"):
                key = os.path.join(folder, file.rsplit("-", 1)[0])
            last, size, paths = found.get(key, (0.0, 0, []))
            found[key] = (max(last, stat.st_mtime), size + stat.st_size, [*paths, path])
    return found


def _outdated(path: str) -> bool:
    """Whether the file's name says an older version of its maker made it, so that nothing asks for it any more."""
    found = re.match(r"[0-9a-f]{64}-(baked|detail|v)(\d+)", os.path.basename(path))
    if not found:
        return False
    # Imported here, as textures.py itself uses this module.
    from etch import textures

    versions = {"baked": textures.VERSION, "detail": detail.VERSION, "v": still.VERSION}
    return int(found[2]) != versions[found[1]]


def _remove(paths: list[str]) -> None:
    for path in paths:
        try:
            os.remove(path)
        except OSError:  # gone already, or being sent to somebody (Windows): the next trim has it
            continue


def trim() -> int:
    """Remove what is stale, then make room. How many bytes the cache then takes."""
    now = time.time()
    prepared = os.path.join(settings.cache_dir(), AHEAD) + os.sep
    kept: list[tuple[float, int, list[str]]] = []
    for key, entry in _entries().items():
        last, _, paths = entry
        if _outdated(key) or (last < now - STALE_S and not key.startswith(prepared)):
            _remove(paths)
        else:
            kept.append(entry)
    total = sum(n for _, n, _ in kept)
    most = cap() * ROOM
    if total <= most:
        return total
    used = _pointed_to()

    def order(entry: tuple[float, int, list[str]]) -> tuple[bool, float]:
        last, _, paths = entry
        replaced = paths[0].startswith(prepared) and os.path.basename(paths[0]).split("-", 1)[0] not in used
        return (not replaced, last)

    for last, n, paths in sorted(kept, key=order):
        if total <= most:
            break
        if last <= now - RECENT_S:
            _remove(paths)
            total -= n
    return total


def _pointed_to() -> set[str]:
    """The names of the prepared files that serve something now (`solid/ahead.py`'s pointers)."""
    names: set[str] = set()
    folder = os.path.join(settings.cache_dir(), AHEAD, "current")
    for one in os.scandir(folder) if os.path.isdir(folder) else ():
        try:
            with open(one.path, encoding="ascii") as f:
                names.add(f.read().strip())
        except FileNotFoundError:  # replaced or dropped meanwhile: the others still count
            continue
    return names
