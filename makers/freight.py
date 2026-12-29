"""Freight Shift's one pack: the cargo, the depot and van kit, the lorry kit, and Marlow with his folding rule, gathered from their
makers. Marlow needs Blender (`bpy`), so he is imported only when built; the rest is plain Python."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import freight_cargo
import freight_depot
import freight_lorry

# Marlow and his rule, declared here so the manifest can be read without Blender; a test holds them to the maker's own.
MARLOW_FILES = ("pangolin-standing", "freight-folding-rule")


def _marlow_entries() -> list[dict[str, Any]]:
    import freight_marlow

    return freight_marlow.ENTRIES


def _named(entry: dict[str, Any]) -> dict[str, Any]:
    """Every name in a pack needs one plain model: Marlow is the only pangolin."""
    if entry["file"] == "freight-folding-rule":  # the plain `freight shift`: what is left under it is the depot's own
        return {k: v for k, v in entry.items() if k != "variant"}
    if entry["file"] == "pangolin-standing":
        return {**{k: v for k, v in entry.items() if k != "variant"}, "name": "pangolin"}
    return entry


def entries() -> list[dict[str, Any]]:
    return [
        _named(e) for e in (*_marlow_entries(), *freight_cargo.ENTRIES, *freight_depot.ENTRIES, *freight_lorry.ENTRIES)
    ]


def build_freight(file_stem: str, path: Path) -> int:
    if file_stem in MARLOW_FILES:
        import freight_marlow

        return freight_marlow.build(file_stem, path)
    if file_stem.startswith("freight-lorry-"):
        return freight_lorry.build(file_stem, path)
    maker = freight_cargo if file_stem in {e["file"] for e in freight_cargo.ENTRIES} else freight_depot
    return maker.build(file_stem, path)
