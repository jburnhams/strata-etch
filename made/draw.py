"""Draws the pictures listed in made/words.json: one reply from the author model per word, saved as an SVG beside it.

Run it in strata-agent's environment, which has the model client and records each run (made/README.md):

    cd <strata-agent> && uv run python <etch>/made/draw.py [--group G ...] [--only WORD ...] [--jobs 4]

A word whose SVG exists is skipped, so an interrupted run carries on; delete the file to draw it again."""

import argparse
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from strataagent import clients, db, engine, settings
from strataagent.builtins import make_complete_tool
from strataagent.diagrams import looks, svgsource
from strataagent.diagrams.brief import DiagramBrief
from strataagent.models import AgentRun
from strataagent.tools import ToolGroup

HERE = Path(__file__).resolve().parent
LOOK = looks.resolve("child-vivid")
SYSTEM = (
    f"You draw one children's emoji picture as SVG. Style, {LOOK.summary} {' '.join(LOOK.guidelines)} "
    "It teaches a child one word, so a child seeing it small and without the word should say that word. "
    "Draw only the thing itself: no ground, scenery or background rectangle, a transparent canvas. "
    "Every part is joined to what it belongs to, nothing is cropped by the canvas edge, and no letters or numbers. "
    "Use viewBox 0 0 512 512 and fill most of it. Write every colour as a hex value."
)
GUIDANCE = {
    "body": "A body part: show enough of the body to place it, and make that part unmistakable (crop-free close view, "
    "or a soft highlight ring around it).",
    "people": "A person: head and shoulders or whole figure, with the clothes or thing that says who they are.",
    "actions": "An action: one child (or animal or thing that does it) clearly caught doing it, with small motion marks "
    "if they help.",
    "describing": "A describing word: show it on one familiar thing, or two side by side with the described one "
    "obvious (say which with a coloured arrow).",
    "places": "A place: the smallest view that reads as that place, as one compact object with a clean outline.",
    "nature": "A thing in nature, as one compact object.",
    "materials": "A material: two or three familiar pieces of it.",
}


def slug(word: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", word.lower()).strip("-")


def draw(entry: dict[str, str], client: object, model: str) -> str:
    word, group = entry["word"], entry["group"]
    task = f"Word: {word}\nMeaning: {entry['meaning']}\n" + (GUIDANCE.get(group, "") + "\n")
    if entry.get("note"):
        task += entry["note"] + "\n"
    task += (
        "\nPlan the shapes and proportions, then call Complete with status done and, as the summary, "
        "the whole SVG document and nothing else."
    )
    brief = DiagramBrief.model_validate(
        {
            "title": word,
            "width": 512,
            "height": 512,
            "overview": entry["meaning"],
            "elements": [{"id": "subject", "what": word}],
            "requirements": ["A child can name it."],
        }
    )
    with db.session() as s:
        run = engine.create_run(
            s,
            engine.RunSpec(
                template_name="etch.made",
                system_prompt=SYSTEM,
                model=model,
                initial_user_message=task,
                max_tokens=16000,
                budgets=engine.RunBudgets(max_turns=4),
                context={"experiment": "etch-made", "item": word},
            ),
        )
        s.commit()
        done = engine.drive_or_yield(s, run.id, llm_client=client, tools=ToolGroup([make_complete_tool()]))  # pyright: ignore
        row = done or s.get(AgentRun, run.id)
        text = str(json.loads((row and row.outcome_json) or "{}").get("summary") or "")
        text = text[text.find("<svg") : text.rfind("</svg>") + 6]
        if not text:
            raise ValueError(f"run {run.id} ended {row and row.status} with no SVG")
        text, _ = svgsource.normalise(text, brief)
    (HERE / "pictures" / f"{slug(word)}.svg").write_text(text, encoding="utf-8")
    return f"{word}: run {run.id}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", action="append", default=[])
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--model", default="acp-sonnet-low")
    args = ap.parse_args()
    words: list[dict[str, str]] = json.loads((HERE / "words.json").read_text(encoding="utf-8"))
    todo = [
        e
        for e in words
        if (not args.group or e["group"] in args.group)
        and (not args.only or e["word"] in args.only)
        and not (HERE / "pictures" / f"{slug(e['word'])}.svg").exists()
    ]
    client = clients.make_client(settings.models_url(), timeout=900)
    failures = 0
    stop = threading.Event()
    counting = threading.Lock()

    def one(entry: dict[str, str]) -> None:
        nonlocal failures
        if stop.is_set():
            return
        try:
            print(draw(entry, client, args.model), flush=True)
            with counting:
                failures = 0
        except Exception as e:  # one bad reply must not end a long run; a run of them (a usage limit) does
            with counting:
                failures += 1
                if failures >= 6:
                    stop.set()
            print(f"FAILED {entry['word']}: {e}", flush=True)

    with ThreadPoolExecutor(args.jobs) as ex:
        list(ex.map(one, todo))
    if stop.is_set():
        sys.exit("stopped after 6 failures in a row")


if __name__ == "__main__":
    main()
