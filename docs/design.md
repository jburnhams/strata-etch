# Etch: design

Since 2026-12-24 the concepts, names and variants live in strata-taxonomy and Etch keeps only a reference; where sections below say Etch owns or copies them, they are history. Status: original proposal written 2026-12-20, with implementation status clarified here on 2026-12-21. Sections 1–8 keep the original reasoning, not a claim that drawing is built. [../README.md](../README.md) and [implementation-plan.md](implementation-plan.md) are authoritative for the current API. #5 delivered taxonomy aliases, kinds, specs, regions, manifests and icon imports; the v1 name route captures `{name:path}` so an encoded slash resolves. Section 9 records confirmed decisions for the next work; section 10 is the proposal's historical evidence.

## Picture review contract (implemented alongside E4)

Pictures move through `candidate`, `approved`, `rejected` and `superseded`; their SVG, hash, source, spec and region bodies are immutable. One `decisions` table preserves actual review events with bounded notes, an explicit operator role (not a guessed identity) and timestamps. Initial imports do not imply a fabricated human review.

On SQLite, `db.writes.lock_row` still makes the candidate's primary-key no-op write the very first SQL, serializing the database writer before any review SELECT and preserving approval/rejection/reopening idempotency; its concept lookup follows that admitted write. On PostgreSQL, a join finds the immutable Concept through the picture FK but uses `FOR UPDATE OF concepts` only, then locks the target Picture and rereads its current review state. **Every PostgreSQL review therefore takes Concept before Picture**, so candidate approval/replacement cannot deadlock with current-winner unapproval holding a different target picture first. The two engines choose different SQL for different reasons; neither adds a preliminary SELECT to SQLite or reverses PostgreSQL locks. Selection, supersession and audit rows commit in the same caller transaction, and no metadata value is changed to obtain a lock. A rejected or failed replacement leaves the existing approved picture untouched. Reopening rejected work and restoring an older accepted master are explicit decisions, so neither can erase earlier audit evidence. Idempotent approval does not fabricate another timestamp.

The review endpoint and UI retain the attached immutable structured spec, normalized geometry, look/provenance and dated decisions. Candidate rejection has an optional quick reason (strata-agent's list, so it can count them), a bounded optional note and a cancel path only before submission; pending review disables the note, cancel and every other review control. Accepted writes stay visible through independent read failures: the ordinary `useLoad` stale-data notice owns later GET errors instead of relabelling a successful mutation as failed, and a successful read retry does not replay it. Reopening and restoring are explicit. Labels preserve the initiating action across pending and completion. The ordinary imported-icon/no-spec state is quiet rather than a page of empty fields. A decision on a picture strata-agent drew is sent back to it from an outbox (`drawing_verdicts`, `verdicts.py`), so a decision never waits for strata-agent. Generated checks and scores will belong to the typed drawing-job contract, not to guessed placeholders.

The rest of this proposal retains useful rationale, not evidence of a chosen close-match threshold or a generated look. Measurement, the bounded free-model trial, one use-case-led look and a justified render cache remain future evidence-driven work. Old pinned assets keep their recorded bytes as approval changes live answers.

## 1. What Etch is

Etch owns the illustrations every strata app shows, and serves them. A picture is **stored as SVG with the spec it was made from** and **served as a bitmap on demand** (PNG at a requested size, cached). An app asks for a picture by name and audience; Etch answers with a picture it has, a close match it is allowed to use, or a queued job that draws a new one. Etch owns the **look**: one visual system (line weight, palette, corner rounding, level of detail) in a few **audience variants**, so every app's pictures read as one family.

Not Etch's job: drawing (strata-agent), embeddings and LLM calls (strata-models), the vocabulary (taxonomies), deciding which picture a lesson or round needs (the calling app).

## 2. What exists today

| Repo | What it gives Etch | What it does not |
|---|---|---|
| **flashtap** | A checked-in catalogue, `src/flashtap/pictures/catalogue.json`: 902 pictures (863 `noto:<name>`, 39 `lucide:<icon>`) each with an id, English name, singular and plural title, `plural_checked`, category and tags (built by `tools/build_pictures.py` from emojibase-data (MIT) and `@iconify-json/noto`, Noto Colour Emoji, Apache-2.0; and `tools/add_lucide_pictures.py`, Lucide line icons, ISC, from `@iconify-json/lucide`). The icons are SVG data in those iconify packages, which strata-react depends on; its `Picture` (`src/components/picture.tsx`) draws a name as an `<img>` of one SVG file per icon from a `pictures/` folder the app serves from `node_modules/strata-react/dist/pictures`, so the whole set already exists as separate SVG files (`web/play/fit.ts` validates the `noto:`/`lucide:` form). Rounds carry the id. Measures, maps, charts and grids are data drawn by strata-react, not pictures. (An earlier version of this doc said Twemoji; that came from stale notes in flashtap's `docs/progress.md` and `NOTICE`, which still say so.) | The catalogue has a category and tags but no definitions, no aliases beyond the plural, and no picture files of its own: the SVGs live in strata-react's dist and a name is resolved to an icon only in the browser. |
| **strata-agent** | `diagram` task (`docs/diagrams.md`): a `DiagramBrief` (title, size, background, `palette`, `elements` with ids, `labels`, `relations`, `requirements`, and `look`) in, a checked SVG out, judged by a second model with no reference picture, scored by code (`diagrams/universal.py`) and by a vision model (`fidelity.py`). Named **looks** (`diagrams/looks.py`: `child-vivid`, `educational`, `soft-pastel`, `clean-technical`, each with aliases such as "textbook", "storybook", "technical"; OKLCH palettes with every ink checked at WCAG 4.5:1 and drawing guidelines). Also `redraw` (picture to shapes) and `vectorise`. Started by `strata-agent diagram BRIEF.json` or the Python function `diagrams.harness.run_diagram`; **no HTTP route takes a `DiagramBrief`** (`POST /api/runs` queues a generic run from a template and a message, and the `/api/authoring` routes only read runs), so Etch needs a new route there (§9 Q9). Free model groups only unless paid is allowed; it has run on real models (its doc reports a first ladder, and the judge-review eval of 2026-12-19, 0 of 47 judgements unverified), but its "evals proper" with a success rate per brief are listed as not built; `diagram_model` defaults to a free-group model (`free:muse-ember-1.1-api`, free only until 2026-12-15 per `settings.py`, so check what the group holds now). | Looks are defined there, not owned by an app; no store of finished pictures; no concept of reuse. |
| **strata-models** | `text-embed` (role model `bge-m3` per `models.toml`, whose comment cites the 2026-11-27 mail-retrieval eval; that eval's report instead keeps `qwen3-embedding-0.6b` as baseline and calls bge-m3's +0.008 MRR under its 0.02 minimum effect, so the two disagree, and both evals are on email and chat, not picture names; `strata_python.clients.models.embed_text`, 64 a batch, returns the model that made the vectors) and `image-embed` (`embed`; the role's model is `clip-vit-b-32`, and `runtimes/clip.py` takes `texts` as well as images; L2-normalised, paths or texts in the **same** space, so a text can be compared with a picture). `write`/`summarise` roles on Claude (`claude-haiku-5-5-api` is the `summarise` model). `svg-draw` (text to SVG, specialist models; its model is a placeholder, its eval "not yet run" in `models.toml`) and `vectorise`. A face store is the model for "one database for every app": its embeddings are pgvector `vector(512)` with an HNSW cosine index (`docs/database.md`). **Evals so far that involve CLIP** (docs repo `tech/code/strata-models/evals/2026-11-28-pictures/image-kind-report.md`, strata-models `docs/progress.md`): `image-kind` on 292 book-plate crops (CLIP B/32, L/14 and H/14 all adopted over the rules baseline, 85-88% of groups right), `face-kind` (CLIP B/32 plus a trained head), `nsfw` (zero-shot CLIP prompts flagged about 60 ordinary pictures and were useless for gore), strata-stills (CLIP features added nothing to edit prediction). The `image-embed` models are `clip-vit-b-32` (LAION-2B, 0.6 GB) and `clip-vit-bigg`. **No eval measures finding an illustration from a name**, so that quality is unmeasured and Etch's matching should be one (§4). | Runs on the owner's machine; callers use the client over HTTP. |
| **taxonomies** | Method and glossaries per domain, with `tools/term.py lookup <domain> "words"` (alias to heading word), `changes` and `term-request` issues for gaps. Domains today: `ux`, `agents`, `learning`, `recommending`, `voice`, `visual` (visual AI, not illustration), `taxonomies`. **No domain for things a picture shows** (animals, shapes, objects). | A runtime service. It is files and a script. |
| **ux-research** | Palette generation (`palette.mjs`, `ux-colour-science.md`), the Strata token contract, mood-to-theme method. Nothing on audience or age; strata-agent's looks are where "child" appears. | Audience definitions. |

## 3. Decisions proposed (reasons in brackets)

1. **SVG is the master; bitmaps are derived and disposable.** Rendered by `strata_python.svg.render` (resvg, no system fonts, deterministic) at the requested size and cached by (picture id, width, height, format). A picture's drawn content (`svg`, `spec_id`) is immutable and only its status changes; a replacement is a new row, the old one becomes `superseded` and is no longer served, so its renders are unreachable (they can be deleted). [One source, any size; the renderer already exists and is deterministic, so a cache can be rebuilt.]
2. **Etch calls strata-agent through an HTTP route that does not exist yet, and stores the result itself.** strata-agent stays a generic drawing service with no memory of pictures; Etch holds the store. Today a diagram is started only from its CLI or Python (§2), so the first strata-agent change is a route that accepts a `DiagramBrief` and returns a run to poll (Q9); it is a change to another repo and is Jonathan's to approve. [Matches "each app a thin layer over shared services"; avoids a second store.]
3. **Etch owns look definitions, strata-agent consumes them.** Start by naming strata-agent's existing looks (`look` field of the brief) so nothing is duplicated; move the definitions into Etch only when Etch needs one strata-agent lacks, passing a full `palette` and guidelines in the brief (it already accepts a palette). [Keeps step one small; the brief already allows both.]
4. **Names come from a taxonomy, not from the caller or the model.** A new `pictures` domain in taxonomies (§6). Etch never invents a heading word: an unknown name is a `term-request`, and until it is answered the picture is stored under a provisional name that is flagged. [Taxonomies owns naming; this is its own method.]
5. **One picture per (concept, look).** The concept is a taxonomy heading word plus an optional qualifier (`cow`, `cow/calf`); the look is the audience variant. A caller asks for `(name, audience)`; Etch resolves the name to a concept and the audience to a look. A **spec is look-independent** (what is in the picture: elements, relations, requirements); the look enters only when the spec is turned into a brief, so variants share content and a restyle re-uses the spec unchanged.
6. **Misses are asynchronous.** A request that needs drawing answers `202` with a job; the caller retries or is called back. Never block a round on a model call. Etch may answer a miss with the best close match marked `provisional` while the exact one draws, if the caller said it accepts that.
7. **Embeddings live in the shared Postgres with pgvector, as the face store does, and can be rebuilt from the store.** Vector, model name and dimension are kept per row, one column per dimension; a model change re-embeds, never mixes spaces (strata-models' own warning on `embed_text`).

## 4. Request flow

```
GET /api/v1/pictures/{name}?audience=early&size=256&accept=close
   1. resolve name -> concept   (exact heading word, then taxonomy alias; else step 1b)
   1b. unknown name: embed_text the name, nearest concepts; a near one above threshold is
       recorded as a local `proposed` alias (no taxonomy issue is filed from a request) and the
       request carries on with that concept only if accept=close, where proposed aliases count;
       otherwise 404 with candidates.
   2. look up (concept, look): found -> render/cache bitmap -> 200 image/png (ETag = hash).
   3. no picture for that look:
        a. a picture of the concept in another look -> offer it (same content): 200 with
           `X-Etch-Match: look` and `X-Etch-Job` (the restyle job, from the stored spec,
           drawn in the background); outcome `offered`.
        b. nearest by embedding over text + visual, above the threshold, and accept=close
           -> 200 with `X-Etch-Match: close` and the concept it really is.
        c. else queue a draw job -> 202 {job}.
   4. draw job: spec -> brief -> strata-agent diagram run -> SVG + checks + score
        -> store (status `candidate`) -> embed -> review first; auto-approve per concept
        category once its pass rate is known (Q7).
```

### Making a spec (step 4)

One `write`-class call through strata-models (Haiku to start if Q6 allows spending; Sonnet if the briefs prove weak, to be measured, not assumed) takes the concept, its taxonomy definition and aliases, and a few stored approved specs as examples (consistency by example), and returns a `PictureSpec` (JSON schema checked): `elements` (ids and what), `relations`, `requirements`, `labels` (usually none), canvas, and a one-line `alt`. Etch converts it to a `DiagramBrief` with the look's palette, font and background. The look's palette and guidelines are applied when the spec becomes a brief, not in the spec call. The spec is stored as written, so a later look is a re-draw from the same spec, not a new guess.

### Matching (step 3b)

Two scores, and which models, which prompt wording and which thresholds is **for a strata-models eval to decide, not for this doc** (its framework has datasets, candidates, a primary metric, a minimum effect worth a change and guards, as the mail-retrieval and image-kind reports show). The proposed eval, `picture-match`: a labelled set of (name or alias, picture) pairs from flashtap's catalogue, candidates `clip-vit-b-32`, `clip-vit-bigg` and the text-embed models over the concept's name and definition, metric MRR and hit@1 over the catalogue as the pool, with near-duplicate names ("bat", "cat/cats") as hard cases:
- **Text**: `text-embed` of the query against each concept's name, aliases and definition.
- **Visual**: `image-embed` of the query text against each stored picture's rendered PNG (CLIP puts text and pictures in one space), and, when a caller supplies an image, picture to picture.
A close match must pass both, because text alone matches "bat" the animal to "bat" the club, which is exactly what the taxonomy's distinct headings (`bat (animal)`) prevent.

## 5. Data model (strata_python.db, schema `etch`)

| Table | Columns (main ones) | Notes |
|---|---|---|
| `concepts` | `id`, `name` (heading word), `qualifier`, `definition`, `taxonomy_version`, `status` (`approved`, `provisional`) | Mirrors the taxonomy export, never edited by hand here |
| `aliases` | `concept_id`, `text`, `source` (`taxonomy`, `proposed`), `request_ref` | Only `taxonomy` aliases resolve without `accept=close` |
| `looks` | `id`, `name`, `audience`, `definition` (palette, guidelines, font), `version` | An audience is a look; see Q3 |
| `specs` | `id`, `concept_id`, `body` (JSON `PictureSpec`), `author_model`, `prompt_version`, `created_at` | Immutable |
| `pictures` | `id`, `concept_id`, `look_id`, `spec_id`, `svg`, `svg_sha256`, `status` (`candidate`, `approved`, `rejected`, `superseded`), `scores` (JSON: code checks, fidelity), `run_ref` (strata-agent run id), `origin` (`generated`, `imported`), `licence`, `attribution` | One approved picture per (concept, look) |
| `embeddings` | `picture_id` or `concept_id`, `kind` (`text`, `visual`), `model`, `dim`, `vector` | pgvector `vector(dim)` with an HNSW cosine index, one per model and dimension (a `Vector` column has a fixed dim); a new model is new rows and queries use one model |
| `renders` | `picture_id`, `width`, `height`, `format`, `sha256`, path | Files in the app home, rebuilt on demand |
| `requests` | `id`, `app`, `name`, `audience`, `resolved_concept`, `outcome` (`hit`, `close`, `offered`, `queued`, `miss`), `at` | What is asked for most is what to draw first; also the audit of near matches |
| `jobs` | `id`, `concept_id`, `look_id`, `state`, `error`, `agent_run`, `cost` | Retries and the budget |

The shared Postgres is the database (one database, a schema `etch`, never a database of its own: `docs/database.md`); the template's SQLite fallback and the unit tests keep working. `strata_python.db.vectors` stores a vector as `vector(dim)` on Postgres and JSON text elsewhere, with `cosine_distance` and an HNSW index helper for Postgres. The SQLite of the unit tests keeps vectors as text and searches in Python, the same as strata-models' own tests (`docs/database.md`).

## 6. Taxonomy

- **New domain `pictures` in taxonomies** (a request there, §9 Q4): headings for what pictures show (things, animals, actions, shapes, places), each with a definition that says what is in the picture and a near miss (`bat (animal)` and `bat (sports)`), aliases, and a **category** facet (animals, food, shapes...) that Etch uses for style families. Built by that repo's own method (facets, rounds, approval by agents with Jonathan's veto).
- Etch reads it as a **snapshot**: an export step in taxonomies (or a small script here) writes `concepts.json` with a version; Etch loads that at start and stores `taxonomy_version`. Etch never fetches `main` at request time. [The same reason strata-agent pins `term.py` to a reviewed revision.]
- A name Etch cannot resolve is filed through taxonomies' `term-request` form (`### Domain` `pictures`, `### Word`, the context of the request) by a CLI command, not automatically from a request, so a typo does not become an issue.
- Flashtap's `words.toml` ids become **aliases** (its catalogue ids and names, e.g. `noto:cow` and `cow`), so its rounds keep working while concept names are settled.

## 7. Flashtap's pictures

Etch should **import** them as seed pictures rather than have flashtap keep resolving names to icons in the browser: they are the content flashtap shows today and the best test of resolution. Plan: a one-off `etch import flashtap` reads flashtap's `catalogue.json` (names, plurals, categories, tags become concepts and aliases) and the SVG bodies from the pinned `@iconify-json/noto` and `@iconify-json/lucide` packages (`npm pack`, the way flashtap's tools get them; Etch's Python side needs no Node or strata-react dependency for this, only the two JSON files). Each picture is stored with `origin = imported`, its `licence` (Apache-2.0 for Noto, ISC for Lucide) and attribution, which NOTICE records; neither licence needs attribution at display time, so no per-response header is required. Concept names start as flashtap's titles until the taxonomy settles. Noto pictures are colour emoji and Lucide ones are monochrome line icons, so they are two looks of their own (`noto`, `lucide`), not Etch's. Flashtap later asks Etch for them instead of resolving icons in the browser. Not in step one; flashtap changes only once Etch is serving.

## 8. API and build order

Routes (the JSON routes are `ApiModel`s, so the OpenAPI types flow to the web app; the two image routes, the bitmap by name and `/svg`, are plain `Response`s with a media type and are left out of the generated types): `GET /api/v1/pictures/{name}` (above); `GET /api/v1/pictures/{id}/svg`; `GET /api/v1/concepts?q=` (resolve and search, with scores); `POST /api/v1/pictures` (ask for one, returns the job); `GET /api/v1/jobs/{id}`; `POST /api/v1/pictures/{id}/approve|reject`; `GET /api/v1/looks`. CLI: `etch serve`, `etch import flashtap`, `etch draw NAME [--look]`, `etch resolve NAME`, `etch embed`, `etch taxonomy load FILE` (removed since: strata-taxonomy holds the words). Screens (strata-react): a gallery by concept and look with the spec and scores beside each, a review queue for candidates, a requests page (what is asked for, what missed).

Milestones, each shippable:
1. **Rename and store**: package `etch`, the tables above, `import flashtap`, `GET` by name and rendering with cache, gallery screen. No generation.
2. **Resolution**: taxonomy snapshot, aliases, embeddings, `close` matching with models and thresholds from the `picture-match` eval (§4).
3. **Generation**: spec call, brief, strata-agent run, store candidate, review queue.
4. **Looks and audiences**: variants, restyle from a stored spec, flashtap switches over.
5. **Taxonomy `pictures` domain** runs alongside from step 2.

Costs and risks to watch: strata-agent's diagram task has run on real models but its docs give no success rate per brief on pictures like these (they are about lessons' diagrams, a hen beside a barn), so the quality of a generated picture is unknown and step 3 starts with an eval on ~20 concepts against the imported pictures (the Noto set, the one with colour, as the reference of "recognisable"); a model call per miss costs money, so a per-day budget and a request log decide what is drawn first; the spec is the contract between draws, so its schema is versioned.

## 9. Decisions confirmed on 2026-12-21

- Build the v1 consumer contract, a pinned-manifest pilot, measured matching, governed drawing, then looks/review/lifecycle and consumer migration. The contract and pilot need no model calls.
- **Taxonomy and compatibility:** the taxonomy now has `domains/pictures/concepts.csv`; Etch owns its concepts and loads that file. Exact resolution is heading → name → plural → alias; a search word (`keyword`, the words a picture's emoji came with) is never a name. Places, spaces, parentheses and encoded slashes work through the shared client. Unknown names remain requests, never invented canonical vocabulary.
- **Drawing boundary:** Etch adds a narrow asynchronous HTTP adapter in strata-agent over its existing diagram authoring kinds. Etch owns pictures/specs/jobs; strata-agent owns execution. No CLI subprocess path and no Etch-side second drawing engine.
- **Budget:** the first bounded trial uses explicitly free models only, with provenance and cost recorded. Paid expansion needs a new explicit user cap. No request-triggered automatic spend, and no unreviewed drawing is approved.
- **Approval and lifecycle:** every candidate is human-approved before it goes live. Previous approved art remains immutable until replacement approval; rejection/supersession and its review UI are remaining work.
- **Looks:** prove one use-case-led, non-imported look before defining a wider audience vocabulary. Do not presume the original `early`/`learner`/`plain` targets. Request `audience` currently names an existing look, not a separate age/user group.
- **Seed imports and privacy:** keep the 902 original icons as `noto`/`lucide` looks and retain their licence/attribution records; imported pictures start approved. No login or personal-photo store is part of this work.
- **Matching:** the text half is diagnostic. Select text/image/combined models and abstention thresholds from a new real `picture-match` eval; never promote the unmeasured `0.3` placeholder into a production decision.

## 10. Historical sources of the original proposal

Read directly in code or config (high confidence): flashtap `src/flashtap/pictures/catalogue.json` (902 entries, 863 `noto`, 39 `lucide`, fields, and its `sources` licences), `tools/build_pictures.py`, `tools/add_lucide_pictures.py`, `web/play/fit.ts`; strata-react `src/components/picture.tsx`, `src/lib/pictures.ts`, `package.json` (the two `@iconify-json` dependencies); strata-agent `src/strataagent/diagrams/looks.py` (look names and aliases), `diagrams/brief.py`, `cli.py` (`cmd_diagram`), `server/app.py` and `store.py` (`RunCreateIn`: the routes, none takes a brief), `settings.py` (`diagram_model`); strata-models `models.toml` (roles `text-embed` bge-m3, `image-embed` clip-vit-b-32, `summarise` Haiku, `write` Sonnet, `svg-draw`), `runtimes/clip.py` (`texts`), `README.md`; strata-python `clients/models.py` (`embed`, `embed_text`), `svg/render.py` (resvg, no system fonts), `db/vectors.py`; taxonomies `domains/` (the seven domains), `tools/term.py` (`lookup`, `changes`, `intake`) and `CLAUDE.md` (`term-request`).

Read in the eval reports and docs repo (medium; figures not re-run): the CLIP and text-embed eval results in §2, the shared-Postgres design (docs repo `tech/code/database/plan.md`, strata-models `docs/database.md`).

Taken from docs, not re-run (medium): strata-agent `docs/diagrams.md` and `CHANGELOG.md` (what the diagram task does and the eval figures), strata-models `README.md` (the service runs on the owner's GPU machine, the cloud roles and budgets).

Inferred or proposed, not in any repo (treat as design choices to check): everything under §3, §4, §5, §6, §8; that no existing eval covers name-to-picture matching (I searched the strata-models evals folder, `docs/progress.md` and the docs repo's eval reports, not every run); the cost and speed expectations; the audience names `early`, `learner`, `plain`.

Known stale elsewhere (not changed here): flashtap's `NOTICE` and `docs/progress.md` still say Twemoji, which is what this doc first repeated.
