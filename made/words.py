"""Writes made/words.json: the key-concepts words that had no picture, with the meaning each is to be drawn for.

uv run python made/words.py WORDS.json    # [{"word", "group"}, ...]; reads strata-taxonomy"""

import json
import os
import sys
import urllib.request
from pathlib import Path

BASE = os.environ.get("STRATA_TAXONOMY_URL", "http://127.0.0.1:8378")


def get(path: str) -> dict[str, object]:
    with urllib.request.urlopen(f"{BASE}{path}", timeout=30) as r:  # noqa: S310 (our own service)
        return json.load(r)


def main() -> None:
    wanted = {e["word"] for e in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))}
    out = []
    for item in get("/api/v1/lists/key-concepts")["items"]:  # pyright: ignore
        word, group = item["fields"]["word"], item["fields"]["group"]
        if word in wanted:
            meaning = get(f"/api/v1/meanings/{item['meaning']}")["definition"] if item.get("meaning") else word
            out.append({"word": word, "group": group, "meaning": meaning})
    Path(__file__).with_name("words.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"{len(out)} words")


if __name__ == "__main__":
    main()
