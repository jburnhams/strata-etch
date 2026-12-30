"""The size of the drawn-files cache (`settings.cache_dir()`).

Everything in it is made again when it is asked for, so it is held to the `cache_gb` setting: past that, what has gone
longest unused is removed. A file's modification time says when it was last used (`used`; access times are off on most
disks). Downloaded scans and material swatches are small, fixed sets and are neither counted nor removed."""

import os
import time

from etch import settings

KEPT_FOLDERS = ("scans", "swatches")  # downloads and pictures made ahead: they do not grow with use
AHEAD = os.path.join("looks", "ahead")
TRIM_TO = 0.9  # past the cap, remove down to this share of it, so that not every sweep removes something
FILL_TO = 0.8  # below this share of the cap there is room to make things nobody has asked for yet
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


def trim() -> int:
    """Hold the cache to its cap. How many bytes it then takes."""
    entries = sorted(_entries().values())
    total = sum(n for _, n, _ in entries)
    most = cap()
    if total <= most:
        return total
    old = time.time() - RECENT_S
    for last, n, paths in entries:
        if total <= most * TRIM_TO or last > old:
            break
        for path in paths:
            try:
                os.remove(path)
            except OSError:  # gone already, or being sent to somebody (Windows): the next trim has it
                continue
        total -= n
    return total


def has_room(total: int) -> bool:
    return total < cap() * FILL_TO
