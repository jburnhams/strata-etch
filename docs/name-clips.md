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

A round says parts instead of one string:

    [ {"say": "The"}, {"thing": 812, "form": "one", "position": "middle"}, {"say": "is next to"}, ... ]

The fixed parts are the app's own clips; each `thing` is Etch's. If any part is missing, the browser says the whole
sentence, so a half-recorded sentence is never played. Each round template marks its own slots; nothing is guessed
from finished text.

## Size

About 10 clips a thing (5 forms, 2 positions): 1,000 things is about 10,000 short clips, shared by every app.

## Order of work

1. **Listen first.** Make the parts for a dozen sentences with 1-3 slots and compare them with whole sentences. If
   `middle` cannot be made to sound right, slot fewer places. Nothing else starts until this passes.
2. Voice profile in strata-python; plural and article fields in strata-taxonomy.
3. Etch: table, generation, review, API, bundle.
4. Flashtap: slots in templates, players join parts, then drop the sentences that are no longer said.

## Open questions

- Is `middle` really needed, or does one clip do for both places? Step 1 answers it.
- Does Flashtap's word list (231 words) map onto taxonomy concepts in full? Words without a concept keep their clips
  in Flashtap until they have one.
