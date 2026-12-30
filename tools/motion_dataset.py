"""The `part-motion` eval's dataset for strata-models: every moving-part set a review has already decided, as the strip
`etch.motion.strip` draws and whether it was approved.

    STRATA_DB_LIVE=1 STRATA_DB_DATABASE=omarchy uv run python tools/motion_dataset.py DATA_DIR
"""

import json
import sys
from pathlib import Path

from sqlalchemy import func, select

from etch import autoapprove, motion
from etch import db as records
from etch.models import PartTags, Picture
from etch.tags import Tags

QUESTION = {
    "type": "boolean",
    "instructions": (
        "The first panel is a drawing as made. The other two show it with some of its parts turned or slid, as an "
        "animation would. Is the thing still intact and believable in both, with every moving part still attached?"
    ),
    "criteria": {
        "true": "moving parts stay joined on; nothing important is uncovered or broken",
        "false": "a part comes away, leaves a hole or a sliver behind, or the wrong pieces move",
    },
}


PROMPT = (
    QUESTION["instructions"]
    + " Look closely at each moving part for gaps, slivers left behind, pieces floating off and wrong pieces moving."
    + ' Reply with only JSON: {"p": a number from 0 to 1, how sure you are that it is intact, "why": a few words}.'
)


def main(data: Path) -> None:
    images = data / "evals" / "images" / "part-motion"
    images.mkdir(parents=True, exist_ok=True)
    rows = []
    with records.session() as db:
        newest = select(func.max(PartTags.id)).group_by(PartTags.asset_id)
        decided = PartTags.status.in_(("approved", "rejected"))
        people = ~PartTags.note.startswith(autoapprove.PREFIX)  # the checks' own approvals are not ground truth
        query = select(PartTags).where(PartTags.id.in_(newest), decided, people).order_by(PartTags.id)
        for row in db.scalars(query):
            tags = Tags.model_validate(row.tags)
            if not motion.moving(tags):
                continue
            picture = db.get_one(Picture, row.asset_id)
            path = images / f"{row.id}.png"
            path.write_bytes(motion.strip(picture.svg, tags))
            rows.append(
                {
                    "id": f"tags-{row.id}",
                    "input": {
                        "images": [str(path)],
                        "prompt": PROMPT,
                        "state": "A drawing and its animation.",
                        "questions": {"ok": QUESTION},
                    },
                    "reference": {"ok": row.status == "approved"},
                    "tags": {"status": row.status},
                }
            )
    out = data / "evals" / "datasets" / "part-motion.jsonl"
    header = f"# {len(rows)} decided moving-part sets from Etch (tools/motion_dataset.py in strata-etch)\n"
    out.write_text(header + "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(out, len(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
