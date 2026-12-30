"""Bringing a pack into the library.

A pack is a TOML file in `packs/`: where the files are (a GitHub repository at one commit), who made them, the licence,
and which of its files are what. The files themselves are never in this repository; `load` fetches them (or reads a
folder), packs each into one GLB and records it. Imported models are approved: a person chose each line of the list. A pack marked `review` waits for one instead.

Run again it adds what is new and changes nothing else. A file whose bytes changed at a newer revision becomes a new
model and the old one is superseded, so an id always means the same bytes; a model a person rejected stays rejected."""

import hashlib
import json
import os
import tomllib
from collections.abc import Sequence
from importlib import resources
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python import colours
from strata_python.assets.names import clean_name, parse_tags
from strata_python.clients.taxonomy import ConceptName
from strata_python.contracts import ApiModel
from strata_python.files import inside
from strata_python.http import Http
from strata_python.model3d import gltf

from etch import __version__, settings
from etch.models import Concept, Model, Pack, PictureDecision
from etch.solid import real
from etch.solid.library import MODELS
from etch.solid.product import Known, Product
from etch.words import VOCABULARY

LICENCES = frozenset({"Apache-2.0", "CC0-1.0", "CC-BY-4.0"})  # what the library takes: free to change, sell and pass on
FILE_BYTES = 200_000_000  # a scanned product with four large pictures is up to 90 MB
# Names are the ones Etch and the word lists use ("flag:france", "piñata"), so only what would break a URL
# or a query is refused.
Name = Annotated[
    str, Field(pattern=r"^[^\sA-Z/?#%\\.\x00-\x1f](?:[^A-Z/?#%\\\x00-\x1f]*[^\sA-Z/?#%\\\x00-\x1f])?$", max_length=120)
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt key in a manifest is an error, not a missing fact


class Entry(_Strict):
    """One file of a pack and what it is."""

    name: Name
    file: str
    category: Name
    variant: str = Field(default="", max_length=60)
    aliases: list[Name] = []
    tags: str = ""
    author: str = ""  # when the pack gathers several makers' work
    source: str = ""
    # Read this instead of the pack's own file, when another copy is better: the pack's animals are still, and the same
    # maker's rigged ones are elsewhere. `file` stays the model's identity, so the new one supersedes the old.
    url: str = Field(default="", pattern=r"^(https://raw\.githubusercontent\.com/[^/]+/[^/]+/[0-9a-f]{40}/.+)?$")
    size: real.Size | None = None  # from sizes.txt (`packs`), never written in a pack
    sha256: str = ""  # of the file where it is published, for one whose address does not promise the same bytes
    product: Product | None = None  # both from the pack's JSON file (`packs`), never written in its TOML
    parts: list[dict[str, Any]] = []  # optional recolourable GLB parts (`strata_python.colours.Part`)

    @field_validator("url")
    @classmethod
    def _stays_at_its_commit(cls, url: str) -> str:
        if ".." in url.split("/") or "%" in url:  # either could climb out of the commit to a branch
            raise ValueError("url must name a file at its commit, with no '..' or '%'")
        return url


class Manifest(_Strict):
    title: str
    author: str
    licence: str
    home: str
    repo: str = ""  # none for a pack built here (made/), which is only read from a folder
    revision: str = Field(default="", pattern=r"^([0-9a-f]{40})?$")  # a commit, never a branch: same import, same files
    # Or, for a collection published as plain files: where they are. Each then has its hash in the pack's JSON file.
    files: str = Field(
        default="", pattern=r"^(https://amazon-berkeley-objects\.s3\.amazonaws\.com/3dmodels/original)?$"
    )
    folder: str = ""
    ext: str
    real_size: bool = (
        False  # said only of a pack whose sizes were checked: most are made to look right together, not to scale
    )
    review: bool = False  # true: nothing of it is served until a person approves it
    own_physics: bool = False  # the files are already in metres with their physics and joints: sizes.txt is not applied
    models: list[Entry]


class ImportResult(ApiModel):
    added: int
    replaced: int
    already_there: int
    skipped: list[str]


def packs(*, from_taxonomy: bool = True) -> dict[str, Manifest]:
    """The packs the library knows, by slug."""
    folder = resources.files("etch.solid") / "packs"
    found = {p.name.removesuffix(".toml"): p for p in folder.iterdir() if p.name.endswith(".toml")}
    table = real.sizes_with_taxonomy() if from_taxonomy else real.sizes()
    out: dict[str, Manifest] = {}
    for slug in sorted(found):
        m = Manifest.model_validate(tomllib.loads(found[slug].read_text("utf-8")))
        if m.files:
            told = {
                file: Known.model_validate(k)
                for file, k in json.loads((folder / f"{slug}.json").read_text("utf-8")).items()
            }
            # A real product's size and weight were measured, so what the word lists say of its kind is not applied.
            m.models = [
                e.model_copy(update={"sha256": told[e.file].sha256, "product": told[e.file].product}) for e in m.models
            ]
        elif not m.own_physics:
            m.models = [e.model_copy(update={"size": real.size_of(table, e.name, e.variant)}) for e in m.models]
        out[slug] = m
    return out


def _http() -> Http:
    return Http(f"strata-etch/{__version__}", min_interval=0.02)


def from_files(m: Manifest) -> gltf.Read:
    """Reads a published collection's files. None is kept: each is whole, and together they are over a gigabyte."""
    http = Http(f"strata-etch/{__version__}", min_interval=0.02, timeout=120.0, max_bytes=FILE_BYTES)

    def read(path: str) -> bytes:
        return http.get(f"{m.files}/{path}").raise_for_status().body

    return read


def fetched(m: Manifest) -> gltf.Read:
    """Reads the pack from where it is published."""
    return from_files(m) if m.files else from_github(m)


def from_github(m: Manifest, base: str = "https://raw.githubusercontent.com") -> gltf.Read:
    """Reads the pack's files from GitHub at its revision. Files are kept for the import: a pack shares one texture."""
    if not m.repo:
        raise ValueError(
            f"{m.title} is not on GitHub: build it (made/README.md or assets/fetch.py) and import it with --folder."
        )
    http = _http()
    kept: dict[str, bytes] = {}

    def read(path: str) -> bytes:
        if path not in kept:
            url = (
                path if path.startswith(("http://", "https://")) else f"{base}/{m.repo}/{m.revision}/{m.folder}/{path}"
            )
            kept[path] = http.get(url).raise_for_status().body
        return kept[path]

    return read


def from_folder(m: Manifest, checkout: str) -> gltf.Read:
    """Reads them from a checkout of the pack's repository instead."""

    def read(path: str) -> bytes:
        if path.startswith("https://"):  # an entry's own `url` is not in the checkout
            return _http().get(path).raise_for_status().body
        with open(inside(os.path.join(checkout, m.folder), path), "rb") as f:
            return f.read()

    return read


def _beside(url: str, read: gltf.Read) -> gltf.Read:
    """What a model names is beside the model: for an entry with its own `url`, beside that, not in the pack."""
    if not url:
        return read
    return lambda path: read(f"{url.rsplit('/', 1)[0]}/{path}")


def validate_glb_parts(data: bytes, raw_parts: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate declarative material parts against a GLB via a trial recolour and return normalized JSON dicts."""
    parts = [colours.Part.model_validate(part) for part in raw_parts]
    if not parts:
        return []
    colours.check_parts(parts)
    trial = {part.id: "#010203" if part.default != "#010203" else "#030201" for part in parts}
    colours.recolour_glb(data, parts, trial)
    return [part.model_dump(mode="json", exclude_defaults=True) for part in parts]


def _read(e: Entry, ext: str, read: gltf.Read) -> bytes:
    """An entry's file as one GLB, its real size when that is known, standing on the floor."""
    raw = read(e.url or e.file + ext)
    if e.sha256 and hashlib.sha256(raw).hexdigest() != e.sha256:
        raise ValueError("the file published there is not the one that was chosen.")
    data = gltf.pack(raw, _beside(e.url, read))
    size = e.size
    if e.product and e.product.weight_kg:  # made to the product's measure already: only its weight is added
        size = real.Size("h", gltf.Glb(data).size[1], e.product.weight_kg)
    return real.fit(data, size) if size else data


def load(db: Session, slug: str, m: Manifest, read: gltf.Read) -> ImportResult:
    """Import a pack. A file that cannot be read or kept is skipped with the reason; the rest go in."""
    if m.licence not in LICENCES:
        raise ValueError(f"{slug} is {m.licence}; the library only keeps {' and '.join(sorted(LICENCES))}.")
    pack = db.scalar(select(Pack).where(Pack.slug == slug))
    if pack is None:
        pack = Pack(slug, m.title, m.author, m.licence, m.home, m.revision)
        db.add(pack)
    pack.title, pack.author, pack.licence, pack.home, pack.revision = m.title, m.author, m.licence, m.home, m.revision
    db.flush()
    out = ImportResult(added=0, replaced=0, already_there=0, skipped=[])
    for e in m.models:
        try:
            data = _read(e, m.ext, read)
            facts = gltf.Glb(data)
            parts_json = validate_glb_parts(data, e.parts) or None
            product = e.product.model_dump(mode="json", exclude_defaults=True) if e.product else None
        except (ValueError, OSError, RuntimeError) as err:  # RuntimeError: strata-python's HttpError
            out.skipped.append(f"{e.file}: {err}")
            continue
        concept, meant = _concept(db, e, out)
        sha = settings.model_files().put(data, ".glb")
        old = list(db.scalars(select(Model).where(Model.pack_id == pack.id, Model.source_ref == e.file)))
        live = [o for o in old if o.status != "superseded"]
        same = next((o for o in live if o.sha256 == sha), None)
        if same is not None:
            if same.parts != parts_json:
                same.parts = parts_json
            if same.product != product:
                same.product = product
            out.already_there += 1
            continue
        turned_down = any(o.status == "rejected" for o in live)
        waiting = any(o.status == "candidate" for o in live)
        inherits = any(o.preferred for o in live)
        for o in live:
            MODELS.record(db, o, "superseded", "Its pack has a newer version.", "import")
        prior = next((o for o in old if o.sha256 == sha), None)
        if prior is not None:
            prior_rejected = (
                db.scalar(
                    select(PictureDecision.id)
                    .where(PictureDecision.asset_id == prior.id, PictureDecision.status == "rejected")
                    .limit(1)
                )
                is not None
            )
            target_status = "candidate" if turned_down or waiting or m.review or prior_rejected else "approved"
            prior.concept_id = live[0].concept_id if live else concept.id
            prior.tags = (
                live[0].tags if live and live[0].concept_id != concept.id else parse_tags([e.variant, *meant.split()])
            )
            prior.preferred = inherits and not turned_down and target_status == "approved"
            prior.parts = parts_json
            prior.product = product
            MODELS.record(db, prior, target_status, "Restored by pack import.", "import")
        else:
            width, height, depth = facts.size
            db.add(
                Model(
                    # A person may have moved the model to a better concept than the pack's name; new bytes keep it.
                    concept_id=live[0].concept_id if live else concept.id,
                    pack_id=pack.id,
                    source_ref=e.file,
                    sha256=sha,
                    origin="imported",
                    # The pack's variant and meaning describe the pack's name for it, so a moved model keeps the tags it had.
                    tags=live[0].tags
                    if live and live[0].concept_id != concept.id
                    else parse_tags([e.variant, *meant.split()]),
                    author=e.author or m.author,
                    source=e.source or _published(m, e),
                    # New bytes of a model somebody turned down deserve a look, not a pass.
                    status="candidate" if turned_down or waiting or m.review else "approved",
                    preferred=inherits and not turned_down,
                    size_bytes=len(data),
                    triangles=facts.triangles,
                    width=width,
                    height=height,
                    depth=depth,
                    real_size=m.real_size or e.size is not None,
                    parts=parts_json,
                    product=product,
                )
            )
        db.flush()
        if live:
            out.replaced += 1
        else:
            out.added += 1
    db.commit()
    return out


def _published(m: Manifest, e: Entry) -> str:
    """Where a person can see the file as its maker published it."""
    if m.files:
        return f"{m.files}/{e.file}{m.ext}"
    return f"https://github.com/{m.repo}/blob/{m.revision}/{m.folder}/{e.file}{m.ext}" if m.repo else m.home


AUTHORED = "authored"  # the pack of models strata-agent's runs hand in one at a time: no file in packs/


def submit(db: Session, *, name: str, variant: str, category: str, source: str, key: str, glb: bytes) -> int:
    """File one model an authoring run made, as a candidate for a person to judge; its number. `key` names the run, so
    sending it again changes nothing. It is in metres with its own physics, so it is not resized."""
    manifest = Manifest(
        title="Authored by strata-agent",
        author="strata-agent",
        licence="CC0-1.0",
        home="https://github.com/jburnhams/strata-agent",
        ext=".glb",
        real_size=True,
        review=True,
        own_physics=True,
        models=[Entry(name=name, file=key, category=category, variant=variant, source=source)],
    )
    done = load(db, AUTHORED, manifest, lambda _path: glb)
    found = db.scalar(
        select(Model.id)
        .join(Pack, Pack.id == Model.pack_id)
        .where(Pack.slug == AUTHORED, Model.source_ref == key, Model.sha256 == hashlib.sha256(glb).hexdigest())
    )
    if found is None:
        raise ValueError(f"The model could not be kept: {' '.join(done.skipped) or 'it was not a GLB file'}")
    return found


def _concept(db: Session, e: Entry, out: ImportResult) -> tuple[Concept, str]:
    """The app's row for the thing an entry names, and the tags the name stands for ("pig face": pig, `face`).
    strata-taxonomy is told of a thing or a name it does not have; what it already says is left alone."""
    name = clean_name(e.name)
    hit = VOCABULARY.named(name)
    thing = hit[0] if hit else VOCABULARY.ensure(name, category=e.category)
    meant = hit[1] if hit else ""
    if not thing.category:
        thing = VOCABULARY.ensure(thing.name, category=e.category)
    variant = parse_tags([e.variant])
    wanted = [ConceptName(clean_name(a), variant, "pack") for a in e.aliases]
    wanted += [ConceptName(t, "", "keyword") for t in e.tags.lower().split()]
    have = {n.text for n in thing.names} | {thing.name, thing.heading.lower()}
    for n in wanted:
        taken = VOCABULARY.named(n.text)
        if n.source == "pack" and taken and taken[0].id != thing.id:
            out.skipped.append(f"{e.file}: {n.text!r} already means {taken[0].name}.")
        elif n.text not in have:
            VOCABULARY.learn(VOCABULARY.client.add_concept_name(thing.id, n))  # without reading every word again
    return MODELS.held(db, thing), meant
