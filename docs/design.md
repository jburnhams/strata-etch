# Etch: design

Status: **proposal** (2026-12-20), written before any Etch code. The open questions in §9 are Jonathan's; the rest follows from what the sibling repos do today (read 2026-12-20, so check the named files before relying on a detail).

## 1. What Etch is

Etch owns the illustrations every strata app shows, and serves them. A picture is **stored as SVG with the spec it was made from** and **served as a bitmap on demand** (PNG at a requested size, cached). An app asks for a picture by name and audience; Etch answers with a picture it has, a close match it is allowed to use, or a queued job that draws a new one. Etch owns the **look**: one visual system (line weight, palette, corner rounding, level of detail) in a few **audience variants**, so every app's pictures read as one family.

Not Etch's job: drawing (strata-agent), embeddings and LLM calls (strata-models), the vocabulary (taxonomies), deciding which picture a lesson or round needs (the calling app).

## 2. What exists today

| Repo | What it gives Etch | What it does not |
|---|---|---|
| **flashtap** | 192 pictures referenced as `noto:<name>` in `src/flashtap/packs/words.toml` (e.g. `noto:cow`), drawn from Twemoji through `twemoji-colr-font` (a font, not files; graphics CC-BY 4.0). Rounds carry the id, the web board draws it as text in that font. Measures (lengths, balance, water level) are data drawn by strata-react, not pictures. Maps, charts and grids are drawn by strata-react from data too. | No picture store, no files, no names beyond the word id; categories are flashtap's own. |
| **strata-agent** | `diagram` task (`docs/diagrams.md`): a `DiagramBrief` (title, size, background, `palette`, `elements` with ids, `labels`, `relations`, `requirements`, and `look`) in, a checked SVG out, judged by a second model with no reference picture, scored by code (`diagrams/universal.py`) and by a vision model (`fidelity.py`). Named **looks** (`diagrams/looks.py`: `child-vivid`, a textbook look, a storybook look, a technical look; OKLCH palettes with every ink checked at WCAG 4.5:1 and drawing guidelines). Also `redraw` (picture to shapes) and `vectorise`. Run by `POST /api/runs`, `strata-agent diagram BRIEF.json`, or the worker. Free model groups only unless paid is allowed; "nothing has run on a real model yet" per its doc. | Looks are defined there, not owned by an app; no store of finished pictures; no concept of reuse. |
| **strata-models** | `text-embed` (`strata_python.clients.models.embed_text`, 64 a batch, returns the model that made the vectors) and `image-embed` (`embed`, CLIP, L2-normalised, paths or texts in the **same** space, so a text can be compared with a picture). `write`/`summarise` roles on Claude (`claude-haiku-5-5-api` is the `summarise` model). `svg-draw` (text to SVG, specialist models) and `vectorise`. A face store is the model for "one database for every app". | Runs on the owner's machine; callers use the client over HTTP. |
| **taxonomies** | Method and glossaries per domain, with `tools/term.py lookup <domain> "words"` (alias to heading word), `changes` and `term-request` issues for gaps. Domains today: `ux`, `agents`, `learning`, `recommending`, `voice`, `visual` (visual AI, not illustration), `taxonomies`. **No domain for things a picture shows** (animals, shapes, objects). | A runtime service. It is files and a script. |
| **ux-research** | Palette generation (`palette.mjs`, `ux-colour-science.md`), the Strata token contract, mood-to-theme method. Nothing on audience or age; strata-agent's looks are where "child" appears. | Audience definitions. |

## 3. Decisions proposed (reasons in brackets)

1. **SVG is the master; bitmaps are derived and disposable.** Rendered by `strata_python.svg.render` (resvg, no system fonts, deterministic) at the requested size and cached by (picture id, width, height, format). Picture rows are immutable and a superseded picture gets a new id, so old renders are simply unreachable. [One source, any size; the renderer already exists and is deterministic, so a cache can be rebuilt.]
2. **Etch calls strata-agent over its HTTP API and stores the result itself.** strata-agent stays a generic drawing service with no memory of pictures; Etch holds the store. [Matches "each app a thin layer over shared services"; avoids a second store.]
3. **Etch owns look definitions, strata-agent consumes them.** Start by naming strata-agent's existing looks (`look` field of the brief) so nothing is duplicated; move the definitions into Etch only when Etch needs one strata-agent lacks, passing a full `palette` and guidelines in the brief (it already accepts a palette). [Keeps step one small; the brief already allows both.]
4. **Names come from a taxonomy, not from the caller or the model.** A new `pictures` domain in taxonomies (§6). Etch never invents a heading word: an unknown name is a `term-request`, and until it is answered the picture is stored under a provisional name that is flagged. [Taxonomies owns naming; this is its own method.]
5. **One picture per (concept, look).** The concept is a taxonomy heading word plus an optional qualifier (`cow`, `cow/calf`); the look is the audience variant. A caller asks for `(name, audience)`; Etch resolves the name to a concept and the audience to a look. A **spec is look-independent** (what is in the picture: elements, relations, requirements); the look enters only when the spec is turned into a brief, so variants share content and a restyle re-uses the spec unchanged.
6. **Misses are asynchronous.** A request that needs drawing answers `202` with a job; the caller retries or is called back. Never block a round on a model call. Etch may answer a miss with the best close match marked `provisional` while the exact one draws, if the caller said it accepts that.
7. **Embeddings are a cache over the store, rebuilt from it.** Vector, model name and dimension are kept per picture; a model change re-embeds, never mixes spaces (strata-models' own warning on `embed_text`).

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

Two scores, compared to thresholds that are **set by an eval, not guessed** (a labelled set of name/picture pairs; strata-models already has the eval machinery):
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
| `embeddings` | `picture_id` or `concept_id`, `kind` (`text`, `visual`), `model`, `dim`, `vector` | A new model is new rows; queries use one model |
| `renders` | `picture_id`, `width`, `height`, `format`, `sha256`, path | Files in the app home, rebuilt on demand |
| `requests` | `id`, `app`, `name`, `audience`, `resolved_concept`, `outcome` (`hit`, `close`, `offered`, `queued`, `miss`), `at` | What is asked for most is what to draw first; also the audit of near matches |
| `jobs` | `id`, `concept_id`, `look_id`, `state`, `error`, `agent_run`, `cost` | Retries and the budget |

SQLite by default; Postgres in deployment, as the other apps. Vectors are plain float arrays with a brute-force nearest search: at thousands of pictures that is milliseconds, and `strata_python.db.vectors` exists if it ever is not.

## 6. Taxonomy

- **New domain `pictures` in taxonomies** (a request there, §9 Q4): headings for what pictures show (things, animals, actions, shapes, places), each with a definition that says what is in the picture and a near miss (`bat (animal)` and `bat (sports)`), aliases, and a **category** facet (animals, food, shapes...) that Etch uses for style families. Built by that repo's own method (facets, rounds, approval by agents with Jonathan's veto).
- Etch reads it as a **snapshot**: an export step in taxonomies (or a small script here) writes `concepts.json` with a version; Etch loads that at start and stores `taxonomy_version`. Etch never fetches `main` at request time. [The same reason strata-agent pins `term.py` to a reviewed revision.]
- A name Etch cannot resolve is filed through taxonomies' `term-request` form (`### Domain` `pictures`, `### Word`, the context of the request) by a CLI command, not automatically from a request, so a typo does not become an issue.
- Flashtap's `words.toml` ids become **aliases** (`flashtap:cow` or plain `cow`), so its rounds keep working while concept names are settled.

## 7. Flashtap's pictures

Etch should **import** them as seed pictures, not have flashtap depend on a font forever: they are the content flashtap shows today and the best test of resolution. Plan: a one-off `etch import twemoji` reads the 192 `noto:` ids, takes the SVGs from the Twemoji source (CC-BY 4.0, recorded per picture in `licence` and `attribution`, and in NOTICE), stores them with `origin = imported`, concept names from flashtap's word ids until the taxonomy settles. Flashtap later asks Etch for `GET /api/v1/pictures/{name}?audience=&size=` (its word id as the name, an alias) instead of drawing a font glyph. Not in step one; flashtap changes only once Etch is serving. Open: imported emoji are not in an Etch look (§9 Q1).

## 8. API and build order

Routes (the JSON routes are `ApiModel`s, so the OpenAPI types flow to the web app; the two image routes, the bitmap by name and `/svg`, are plain `Response`s with a media type and are left out of the generated types): `GET /api/v1/pictures/{name}` (above); `GET /api/v1/pictures/{id}/svg`; `GET /api/v1/concepts?q=` (resolve and search, with scores); `POST /api/v1/pictures` (ask for one, returns the job); `GET /api/v1/jobs/{id}`; `POST /api/v1/pictures/{id}/approve|reject`; `GET /api/v1/looks`. CLI: `etch serve`, `etch import twemoji`, `etch draw NAME [--look]`, `etch resolve NAME`, `etch embed`, `etch taxonomy load FILE`. Screens (strata-react): a gallery by concept and look with the spec and scores beside each, a review queue for candidates, a requests page (what is asked for, what missed).

Milestones, each shippable:
1. **Rename and store**: package `etch`, the tables above, `import twemoji`, `GET` by name and rendering with cache, gallery screen. No generation.
2. **Resolution**: taxonomy snapshot, aliases, embeddings, `close` matching with thresholds from a small eval.
3. **Generation**: spec call, brief, strata-agent run, store candidate, review queue.
4. **Looks and audiences**: variants, restyle from a stored spec, flashtap switches over.
5. **Taxonomy `pictures` domain** runs alongside from step 2.

Costs and risks to watch: strata-agent's diagram task has not run on a real model (its own doc), so quality of a generated picture is unknown and step 3 starts with an eval on ~20 concepts against the imported emoji as the reference of "recognisable"; a model call per miss costs money, so a per-day budget and a request log decide what is drawn first; the spec is the contract between draws, so its schema is versioned.

## 9. Questions for Jonathan

1. **Imported emoji and the Etch look.** Should the 192 Twemoji pictures be the seed set as they are (a consistent look of their own, already recognisable), or only a test reference while Etch draws everything in its own look? Recommend: import as seeds in a look named `emoji`, never replace them unless an Etch-look picture is approved for the same concept.
2. **Package name and port.** Rename `src/app` to `src/etch` (and `./etch`)? A port for `serve` (the template's 8360 is shared by strata-agent's default; flashtap uses 8361, strata-models 8366). Recommend `etch`, and a free port you pick.
3. **Audiences.** Which variants first? Recommend three, named for what the pictures are for, never an age: `early` (strata-agent's `child-vivid`: bold, few parts, big shapes), `learner` (its textbook look: honest colour, every part nameable), `plain` (its technical look: for adults and tools). Are those right, and does flashtap need the first only for now?
4. **A `pictures` domain in taxonomies.** OK to start one (a scope note and a first batch seeded from flashtap's words)? Without it Etch has no approved names, so milestone 2 waits for it. Alternative: Etch keeps its own concept list for now and the domain is built from it later.
5. **Who may ask, and is anything private?** These pictures are generic, so no login is assumed beyond the app's own network rules. Confirm; if pictures of family or learners ever enter, that is a different store.
6. **Budget and models.** Free groups only (strata-agent's current rule) or may Etch spend on Haiku for specs and a paid drawing model? Recommend: Haiku for specs (cheap, measured later), free groups for drawing until a run shows the quality is too low.
7. **Approval.** Should a generated picture go live only after a person approves it in the review queue, or auto-approve when the scores pass? Recommend: review at first, auto-approve per concept category once its pass rate is known.
8. **Licensing.** Twemoji is CC-BY 4.0 (attribution required wherever shown). Fine to carry that in NOTICE and an `X-Etch-Attribution` header, or would you rather draw replacements before anything is public?
