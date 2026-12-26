"""Brings strata-threedee's library into this one: its records and its files, for the switch from that app to Etch.

It only reads there. Etch's ids are already taken by pictures, so each model gets a new one and keeps the old as
`legacy_id` (`legacy.py` redirects with it). Concepts are matched by strata-taxonomy's id and packs by their slug. It can
be run again, after a rehearsal or a late decision in the old library: what is already here takes the old library's
status and choice, and nothing is added twice."""

import datetime
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import MetaData, Table, create_engine, select
from sqlalchemy.orm import Session
from strata_python.files import BlobStore

from etch import settings
from etch.models import Concept, Model, Pack, PictureDecision, Sound

SCHEMA = "threedee"  # strata-threedee's, in the shared Postgres
# Copied as they are. The ids, the concept and the pack are looked up here; `legacy_id` and `origin` are set.
_MODEL = (
    "status", "tags", "preferred", "source_ref", "created", "decided", "sha256", "author", "source", "size_bytes",
    "triangles", "width", "height", "depth", "real_size",
)  # fmt: skip
_CHANGES = ("status", "preferred", "decided")  # what a person can still change there
_DECISION = ("status", "note", "actor", "created")


@dataclass
class Report:
    added: int = 0
    updated: int = 0
    decisions: int = 0
    sounds: int = 0
    files: int = 0
    missing: list[str] = field(default_factory=list[str])  # files the old library names and does not hold


def _rows(url: str) -> dict[str, list[dict[str, Any]]]:
    engine = create_engine(url)
    try:
        meta = MetaData()
        schema = SCHEMA if engine.dialect.name == "postgresql" else None
        found: dict[str, list[dict[str, Any]]] = {}
        with engine.connect() as c:
            for name in ("packs", "concepts", "models", "decisions", "sounds"):
                table = Table(name, meta, schema=schema, autoload_with=c)
                found[name] = [
                    {k: _aware(v) for k, v in row.items()}
                    for row in c.execute(select(table).order_by(table.c.id)).mappings()
                ]
        return found
    finally:
        engine.dispose()


def _aware(value: Any) -> Any:
    """SQLite gives times back without their zone; both libraries write UTC."""
    if isinstance(value, datetime.datetime) and value.tzinfo is None:
        return value.replace(tzinfo=datetime.UTC)
    return value


def adopt(db: Session, url: str, files: str, copy: bool = True) -> Report:
    """Copy the library at `url`, whose model files are under `files`, into `db` and Etch's model folder. The caller
    commits."""
    old = _rows(url)
    report = Report()
    concepts = _concepts(db, old["concepts"])
    packs = _packs(db, old["packs"])
    store = settings.model_files()
    source = BlobStore(files)

    def bring(sha: str, ext: str) -> None:
        if store.has(sha, ext):
            return
        if not source.has(sha, ext):
            report.missing.append(source.path(sha, ext))
            return
        data = source.read(sha, ext)
        if source.digest(data) != sha:
            raise ValueError(f"{source.path(sha, ext)} is not the file its name says.")
        if copy:
            store.put(data, ext)
        report.files += 1

    ids: dict[int, int] = {}
    for row in old["models"]:
        bring(row["sha256"], ".glb")
        pack_id = packs[row["pack_id"]]
        m = db.scalar(select(Model).where(Model.legacy_id == row["id"]))
        if m is None:
            # Already imported here from the same pack: the same model, which takes the old one's number and state.
            m = db.scalar(
                select(Model).where(
                    Model.pack_id == pack_id,
                    Model.source_ref == row["source_ref"],
                    Model.sha256 == row["sha256"],
                    Model.legacy_id.is_(None),
                )
            )
        if m is None:
            m = Model(
                concept_id=concepts[row["concept_id"]],
                pack_id=pack_id,
                legacy_id=row["id"],
                origin="imported",
                **{k: row[k] for k in _MODEL},
            )
            db.add(m)
            report.added += 1
        elif any(_aware(getattr(m, k)) != row[k] for k in _CHANGES) or m.legacy_id is None:
            for k in _CHANGES:
                setattr(m, k, row[k])
            m.legacy_id = row["id"]
            report.updated += 1
        db.flush()
        ids[row["id"]] = m.id

    for row in old["decisions"]:
        asset = ids[row["asset_id"]]
        kept = db.scalars(select(PictureDecision).where(PictureDecision.asset_id == asset))
        if not any((d.status, _aware(d.created)) == (row["status"], row["created"]) for d in kept):
            db.add(PictureDecision(asset_id=asset, **{k: row[k] for k in _DECISION}))
            report.decisions += 1

    for row in old["sounds"]:
        bring(row["sha256"], ".wav")
        concept, action, at, sha = concepts[row["concept_id"]], row["action"], row["at"], row["sha256"]
        same = select(Sound.id).where(
            Sound.concept_id == concept,
            Sound.asset_id.is_(None),
            Sound.action == action,
            Sound.at == at,
            Sound.sha256 == sha,
        )
        if db.scalar(same) is None:
            db.add(
                Sound(
                    concept_id=concept,
                    action=action,
                    at=at,
                    sha256=sha,
                    source=row["source"],
                    licence=row["licence"],
                    status="approved",
                )
            )
            report.sounds += 1
    db.flush()
    return report


def _concepts(db: Session, rows: list[dict[str, Any]]) -> dict[int, int]:
    """Old concept id to Etch's."""
    here = {c.ref: c.id for c in db.scalars(select(Concept))}
    out: dict[int, int] = {}
    for row in rows:
        if row["ref"] not in here:
            made = Concept(ref=row["ref"])
            db.add(made)
            db.flush()
            here[row["ref"]] = made.id
        out[row["id"]] = here[row["ref"]]
    return out


def _packs(db: Session, rows: list[dict[str, Any]]) -> dict[int, int]:
    here = {p.slug: p.id for p in db.scalars(select(Pack))}
    out: dict[int, int] = {}
    for row in rows:
        if row["slug"] not in here:
            made = Pack(**{k: row[k] for k in ("slug", "title", "author", "licence", "home", "revision")})
            db.add(made)
            db.flush()
            here[row["slug"]] = made.id
        out[row["id"]] = here[row["slug"]]
    return out
