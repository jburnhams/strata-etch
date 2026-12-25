"""Writes made/pictures.json, the list `etch import icons` takes, from words.json and the drawings in pictures/.

uv run python made/manifest.py
uv run etch import icons made/pictures.json --look LOOK --for-review"""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    entries: list[dict[str, str]] = []
    for e in json.loads((HERE / "words.json").read_text(encoding="utf-8")):
        slug = re.sub(r"[^a-z0-9]+", "-", e["word"].lower()).strip("-")
        if (HERE / "pictures" / f"{slug}.svg").exists():
            entries.append(
                {"name": e["word"], "ref": f"made:{slug}", "category": e["group"], "svg": f"pictures/{slug}.svg"}
            )
    (HERE / "pictures.json").write_text(json.dumps(entries, indent=1) + "\n", encoding="utf-8")
    print(f"{len(entries)} pictures")


if __name__ == "__main__":
    main()
