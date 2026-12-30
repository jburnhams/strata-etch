# Name clips: the spoken names of things, owned by Etch

Status: **proposed** (2026-12-30), nothing built. Asked for by the owner: Etch should own the clip of each thing's
name, with several clips per thing: at least singular and plural, and aliases too.

## Why

Flashtap records whole sentences. About 14,300 of the 53,000 clips it needs have a picture's name built in ("The apple
is between the balloon and the car" alone has 720). With names as their own clips, a new picture needs a few short clips
and no new sentences, and every app says it the same way.

## What a clip is for

A clip belongs to a **taxonomy concept**, not to a picture: all pictures of an apple share one set.

| field | meaning |
|---|---|
| `concept` | strata-taxonomy concept id |
| `tags` | variant the name stands for (empty for the thing itself), as taxonomy's names carry them |
| `name` | which of its names: the main name or an alias ("rabbit", "bunny") |
| `form` | `one` ("rabbit"), `many` ("rabbits"), `a` ("a rabbit", "an apple", "some milk"), `the` ("the rabbit"), `the-many` |
| `position` | `end` (falling, finishes a sentence) or `middle` (level, more follows) |
| `text` | the exact words spoken, e.g. "an apple" |
| `voice` | voice profile (below) |
| audio | wav, sha256, duration, model and settings hash, origin `generated` or `recorded`, review status |

Unique on (`concept`, `tags`, `name`, `form`, `position`, `voice`). One approved clip answers each; a person's recording
beats a generated one and is never overwritten. The audio goes in a new table beside `sounds` (same review and audit
library), not in `sounds` itself: those are noises things make, keyed by action.

Articles are spoken inside the clip, so there is no join between "an" and "apple".

## Which names get clips

- The main name: every form the concept allows, both positions.
- An alias: only when an app asks for it. Most aliases are for search and are never said.
- A thing with no plural (milk) has no `many` forms; `a` gives "some milk".

## Needed from strata-taxonomy

Etch stores no words of its own, so these belong there:

1. A plural per name, not only per concept ("bunny" / "bunnies").
2. The article or countability where the first letter does not decide it ("an hour", "some milk").
3. `pronunciation` per name where the voice gets it wrong (today it is per concept).

## Voice profile

Joins only sound right when names and sentences share a voice. A profile (e.g. `uk-child-friendly`: voice, model,
settings, silence at each edge, level) is defined once, in strata-python, and used by Etch and every app. Changing it
makes a new profile: the old clips stay served until the new set is complete.

## Making them

- Made through strata-models' `speak` role, never a model run directly; it does the queueing.
- When a picture is approved, Etch queues the main name's clips for its concept.
- An app asking for a missing clip gets `missing` at once and the clip is queued.
- Checking: transcribe each new clip and compare with `text`; a mismatch waits for a person. Homographs and
  alias clips are the ones to listen to.

## API

    POST /api/v1/names/clips
    { "voice": "...", "items": [ {"concept": 812, "name": "bunny", "form": "a", "position": "end"} ] }
    -> { "clips": [ {..., "text": "a bunny", "sha256": "...", "url": "/api/v1/names/clips/<sha256>.wav"} | null ] }

Answers keep the request's order. `name` and `tags` default to the thing itself. The existing bundle endpoint gets the
same items, for offline and static sites.

## What an app does

A round says parts instead of one string (from its declared lines, below):

    [ {"say": "The"}, {"thing": 812, "form": "one", "position": "middle"}, {"say": "is next to"}, ... ]

The fixed parts are the app's own clips; each `thing` is Etch's. If any part is missing, the browser says the whole
sentence, so a half-recorded sentence is never played. Each round template marks its own slots; nothing is guessed
from finished text.

## How Flashtap finds what to say: declared, not swept

Asked (the owner, 2026-12-30): Flashtap should work out the clips it needs from the templates, not by generating vast
numbers of rounds. Today the voice build makes rounds over seeds, choices and steps (about two million, one process per
core before the cap) to collect what they happen to say.

Each template instead **declares its speech** beside its levels:

    speech = [
        line("Which letter does {thing:one} start with?", thing=pool("first_sounds")),
        line("The {a:one} is between the {b:one} and the {c:one}.", a=pool("scene"), b=pool("scene"), c=pool("scene")),
        line("There are {n}.", n=numbers(1, 20)),
        line("Look at the pictures."),
    ]

- A round is built **from** its declared lines (it picks one and fills the slots), so it cannot say something that
  is not declared.
- The build is then a lookup: the fixed text of each line, the values of each number, time or word slot, and for
  things a request to Etch for the pool's concepts in that form. No rounds are generated; it takes seconds, and a
  new picture in a pool needs no sentence work at all.
- A slot that cannot be a separate clip (a sum, "No, 3 and 4 make 7") declares its range and is recorded whole; its
  size is known and can be refused if too large.
- Templates saved in the database carry the same declarations in their spec, checked when saved.
- A small test builds a sample of rounds from every template and checks each says only declared lines, in CI, not in
  the running app.
- Only templates learners can reach are built, as now.

This does not depend on the name clips: until Etch has them, a thing slot is recorded as whole sentences, listed
from its pool. So it can be done first and removes the sweep on its own.

## Size

About 10 clips a thing (5 forms, 2 positions): 1,000 things is about 10,000 short clips, shared by every app.

## Order of work

1. **Declared speech in Flashtap**, template family by family, the sweep covering the rest until none is left.
2. Joins: Flashtap already plays sentences joined from a head and a noun; the owner finds them a little awkward but
   fine (2026-12-30), so joins do not hold up the rest. `middle` clips and several slots in a sentence are new: listen
   to them as the first ones are made.
3. Voice profile in strata-python; plural and article fields in strata-taxonomy.
4. Etch: table, generation, review, API, bundle.
5. Flashtap: thing slots play Etch's clips; drop the whole sentences no longer said.

## Open questions

- Is `middle` really needed, or does one clip do for both places?
- Does Flashtap's word list (231 words) map onto taxonomy concepts in full? Words without a concept keep their clips
  in Flashtap until they have one.
