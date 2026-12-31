"""The sounds library: concept-keyed WAV recordings with optional links to a visual asset (picture or 3D model), an
animation clip, a timing offset and tags. Actions are governed by strata-taxonomy's `sound-actions` list (`words.py`).

Kept separate from the visual `assets` table while reusing `strata_python.assets` (`AssetRow`, `DecisionRow`,
`ReferencedLibrary`) for the review workflow (`candidate`, `approved`, `rejected`, `superseded`) and append-only audit
history. Multiple approved takes may coexist for one slot; `preferred` picks the default for single-sound callers."""

import datetime
import os
from collections import Counter
from collections.abc import Sequence
from typing import Literal, cast, get_args

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from strata_python.assets.names import parse_tags
from strata_python.assets.referenced import ReferencedLibrary
from strata_python.assets.store import Count, Status, as_utc
from strata_python.contracts import ApiModel, Page
from strata_python.model3d import sound as wav

from etch import settings, verdicts, words
from etch.models import Asset, Concept, Sound, SoundDecision, SoundRequest
from etch.words import VOCABULARY

ORIGINS: tuple[str, ...] = ("imported", "recorded", "generated", "seeded")
Origin = Literal["imported", "recorded", "generated", "seeded"]
RequestState = Literal["answered", "unapproved", "open"]
MAX_NAME = 120
MAX_NOTE = 300
MAX_CLIP = 80
MAX_AT_S = 60.0

# Empty `slot`: multiple approved takes can coexist for the same concept, action, asset, clip, timing and tags.
SOUNDS = ReferencedLibrary(Concept, Sound, SoundDecision, VOCABULARY, noun="sound", slot=())


class SoundSummary(ApiModel):
    """One sound in a list or `/api/v1/` answer. Its audio file is at `url` (`/api/v1/sounds/{id}.wav`)."""

    id: int
    concept_id: int
    taxonomy_concept_id: int
    name: str
    category: str
    action: str
    family: str
    asset_id: int | None
    asset_kind: str | None
    clip: str
    at: float
    tags: list[str]
    duration_s: float
    status: Status
    preferred: bool
    origin: str
    sha256: str
    source: str
    licence: str
    url: str


class SoundDecisionOut(ApiModel):
    """One recorded review decision on a sound."""

    status: Status
    reason: str
    note: str
    actor: str
    created: datetime.datetime


class SoundDetail(SoundSummary):
    """One sound with its provenance, review decisions and sibling takes of the same concept and action."""

    source_ref: str
    created: datetime.datetime
    decided: datetime.datetime | None
    decisions: list[SoundDecisionOut]
    others: list[SoundSummary]


class SoundFacets(ApiModel):
    """Counts across all sounds, for filters."""

    statuses: list[Count]
    actions: list[Count]
    families: list[Count]
    categories: list[Count]


class SoundRequestOut(ApiModel):
    """A sound request with its live answer derived from the library."""

    id: int
    name: str
    action: str
    asset_id: int | None
    clip: str
    tags: list[str]
    note: str
    created: datetime.datetime
    state: RequestState
    sound_id: int | None


def _asset_kinds(db: Session, rows: Sequence[Sound]) -> dict[int, str]:
    ids = {r.asset_id for r in rows if r.asset_id is not None}
    if not ids:
        return {}
    return dict(db.execute(select(Asset.id, Asset.kind).where(Asset.id.in_(ids))).all())  # type: ignore[arg-type]


def _summary(row: Sound, concept: Concept, kinds: dict[int, str]) -> SoundSummary:
    said = concept.said
    return SoundSummary(
        id=row.id,
        concept_id=row.concept_id,
        taxonomy_concept_id=said.id,
        name=said.name,
        category=said.category,
        action=row.action,
        family=words.sound_action_family(row.action),
        asset_id=row.asset_id,
        asset_kind=kinds.get(row.asset_id) if row.asset_id is not None else None,
        clip=row.clip,
        at=row.at,
        tags=row.tags.split(),
        duration_s=row.duration_s,
        status=cast(Status, row.status),
        preferred=row.preferred,
        origin=row.origin,
        sha256=row.sha256,
        source=row.source,
        licence=row.licence,
        url=f"/api/v1/sounds/{row.id}.wav",
    )


def _check_clip(clip: str) -> str:
    clean = clip.strip()
    if len(clean) > MAX_CLIP:
        raise ValueError(f"Use at most {MAX_CLIP} characters for the clip name; this is {len(clean)}.")
    return clean


def _check_asset(db: Session, concept: Concept, asset_id: int | None) -> None:
    if asset_id is None:
        return
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise KeyError(f"There is no asset {asset_id}.")
    if asset.concept_id not in SOUNDS.same(db, concept):
        raise ValueError(f"Asset {asset_id} does not belong to concept {concept.name!r}.")


def add(
    db: Session,
    concept_id: int,
    action: str,
    data: bytes,
    source: str,
    licence: str,
    *,
    at: float = 0.0,
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
    origin: str = "imported",
    source_ref: str = "",
    status: Status = "candidate",
    actor: str = "operator",
    record_decision: bool = False,
) -> Sound:
    """Keep `data` as a sound of `concept_id`. Deduplicates exact `(concept, asset, action, clip, at, tags, sha256)`."""
    concept = db.get(Concept, concept_id)
    if concept is None:
        raise KeyError(f"There is no concept {concept_id}.")
    canonical = words.resolve_sound_action(action)
    if not 0 <= at <= MAX_AT_S:
        raise ValueError(f"The time must be from 0 to {int(MAX_AT_S)} seconds.")
    if not source.strip() or not licence.strip():
        raise ValueError("Say where the sound came from and what licence it has.")
    if origin not in ORIGINS:
        raise ValueError(f"There is no origin {origin!r}; use {', '.join(ORIGINS)}.")
    clean_clip = _check_clip(clip)
    _check_asset(db, concept, asset_id)
    samples, rate = wav.read(data)
    duration_s = round(len(samples) / rate, 4)
    tag_str = parse_tags(tags)
    sha = settings.sound_files().put(data, ".wav")
    found = db.scalars(
        select(Sound).where(
            Sound.concept_id == concept.id,
            Sound.asset_id == asset_id,
            Sound.action == canonical,
            Sound.clip == clean_clip,
            Sound.at == at,
            Sound.tags == tag_str,
            Sound.sha256 == sha,
        )
    ).first()
    if found is not None:
        if status == "approved" and found.status != "approved":
            found.status = "approved"
            found.decided = datetime.datetime.now(datetime.UTC)
            if record_decision:
                SOUNDS.record(db, found, "approved", "Added as approved.", actor)
            db.flush()
        return found
    row = Sound(
        concept_id=concept.id,
        asset_id=asset_id,
        action=canonical,
        clip=clean_clip,
        at=at,
        sha256=sha,
        duration_s=duration_s,
        origin=origin,
        source=source.strip(),
        licence=licence.strip(),
        source_ref=source_ref.strip(),
        tags=tag_str,
        status=status,
    )
    db.add(row)
    db.flush()
    if status == "approved" and record_decision:
        SOUNDS.record(db, row, "approved", "Added as approved.", actor)
        db.flush()
    return row


def add_by_name(
    db: Session,
    name: str,
    action: str,
    data: bytes,
    source: str,
    licence: str,
    *,
    at: float = 0.0,
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
    origin: str = "imported",
    source_ref: str = "",
    status: Status = "candidate",
    actor: str = "operator",
    record_decision: bool = False,
) -> Sound:
    """Keep `data` as a sound resolved by concept `name` (or inferred from `asset_id` when `name` is blank)."""
    clean_name = name.strip()
    if not clean_name:
        if asset_id is None:
            raise ValueError("Say which concept or asset this sound is for.")
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise KeyError(f"There is no asset {asset_id}.")
        return add(
            db,
            asset.concept_id,
            action,
            data,
            source,
            licence,
            at=at,
            asset_id=asset_id,
            clip=clip,
            tags=tags,
            origin=origin,
            source_ref=source_ref,
            status=status,
            actor=actor,
            record_decision=record_decision,
        )
    hit = VOCABULARY.named(clean_name)
    if hit is None:
        VOCABULARY.stale()
        hit = VOCABULARY.named(clean_name)
    if hit is None:
        raise KeyError(f"There is no concept called {clean_name!r}.")
    concept = SOUNDS.held(db, hit[0])
    extra = hit[1].split() if hit[1] else []
    return add(
        db,
        concept.id,
        action,
        data,
        source,
        licence,
        at=at,
        asset_id=asset_id,
        clip=clip,
        tags=[*extra, *tags],
        origin=origin,
        source_ref=source_ref,
        status=status,
        actor=actor,
        record_decision=record_decision,
    )


def _get_pair(db: Session, sound_id: int) -> tuple[Sound, Concept]:
    row = db.execute(
        select(Sound, Concept).join(Concept, Concept.id == Sound.concept_id).where(Sound.id == sound_id)
    ).first()
    if row is None:
        raise KeyError(f"There is no sound {sound_id}.")
    return row[0], row[1]


def decisions(db: Session, sound_id: int) -> list[SoundDecisionOut]:
    """Every review decision on a sound, oldest first."""
    _get_pair(db, sound_id)
    rows = db.scalars(select(SoundDecision).where(SoundDecision.asset_id == sound_id).order_by(SoundDecision.id))
    return [
        SoundDecisionOut(
            status=cast(Status, d.status),
            reason=d.reason,
            note=d.note,
            actor=d.actor,
            created=as_utc(d.created),
        )
        for d in rows
    ]


def detail(db: Session, sound_id: int) -> SoundDetail:
    """One sound with its provenance, review history and sibling takes of the same concept and action."""
    row, concept = _get_pair(db, sound_id)
    same = SOUNDS.same(db, concept)
    siblings = list(
        db.scalars(
            select(Sound)
            .where(Sound.concept_id.in_(same), Sound.action == row.action, Sound.id != row.id)
            .order_by(Sound.id)
        )
    )
    kinds = _asset_kinds(db, [row, *siblings])
    summary = _summary(row, concept, kinds)
    return SoundDetail(
        **summary.model_dump(),
        source_ref=row.source_ref,
        created=as_utc(row.created),
        decided=as_utc(row.decided) if row.decided is not None else None,
        decisions=decisions(db, sound_id),
        others=[_summary(s, concept, kinds) for s in siblings],
    )


def approve(db: Session, sound_id: int, note: str = "", actor: str = "operator") -> SoundDetail:
    SOUNDS.approve(db, sound_id, note, actor)
    return detail(db, sound_id)


def reject(db: Session, sound_id: int, reason: str = "", note: str = "", actor: str = "operator") -> SoundDetail:
    if reason not in get_args(verdicts.Reason):
        raise ValueError(f"There is no reason {reason!r}.")
    SOUNDS.reject(db, sound_id, note, actor, reason=reason)
    return detail(db, sound_id)


def reopen(db: Session, sound_id: int, note: str = "", actor: str = "operator") -> SoundDetail:
    SOUNDS.reopen(db, sound_id, note, actor)
    return detail(db, sound_id)


def prefer(db: Session, sound_id: int) -> SoundDetail:
    """Mark an approved sound as preferred inside its `(concept, action, asset, clip)` scope only."""
    row, concept = SOUNDS.locked(db, sound_id)
    if row.status != "approved":
        raise ValueError(f"Only an approved sound can be preferred; this one is {row.status}.")
    same = SOUNDS.same(db, concept)
    others = db.scalars(
        select(Sound).where(
            Sound.concept_id.in_(same),
            Sound.action == row.action,
            Sound.asset_id == row.asset_id,
            Sound.clip == row.clip,
            Sound.id != row.id,
        )
    )
    for other in others:
        other.preferred = False
    row.preferred = True
    db.commit()
    return detail(db, sound_id)


def set_tags(db: Session, sound_id: int, tags: Sequence[str]) -> SoundDetail:
    row, _ = SOUNDS.locked(db, sound_id)
    row.tags = parse_tags(tags)
    db.commit()
    return detail(db, sound_id)


def remove(db: Session, sound_id: int) -> None:
    """Delete a sound row. Its WAV blob stays on disk because another sound may share the same bytes."""
    row = db.get(Sound, sound_id)
    if row is None:
        raise KeyError(f"There is no sound {sound_id}.")
    db.delete(row)
    db.flush()


def path(db: Session, sound_id: int) -> str:
    """The WAV file on disk. KeyError (404) when the sound or its file is missing."""
    row = db.get(Sound, sound_id)
    if row is None:
        raise KeyError(f"There is no sound {sound_id}.")
    found = settings.sound_files().path(row.sha256, ".wav")
    if not os.path.isfile(found):
        alt = settings.model_files().path(row.sha256, ".wav")
        if os.path.isfile(alt):
            return alt
        raise KeyError("The sound's file is not in the library's folder; add it again.")
    return found


def sha_of(db: Session, sound_id: int) -> str:
    row = db.get(Sound, sound_id)
    if row is None:
        raise KeyError(f"There is no sound {sound_id}.")
    return row.sha256


def page(
    db: Session,
    q: str = "",
    *,
    action: str = "",
    family: str = "",
    category: str = "",
    status: str | None = "approved",
    asset_id: int | None = None,
    after: int | None = None,
    limit: int = 60,
    concepts: set[int] | None = None,
) -> Page[SoundSummary]:
    """Paged search across sounds, ordered by id ascending."""
    query = select(Sound, Concept).join(Concept, Concept.id == Sound.concept_id)
    if status:
        query = query.where(Sound.status == status)
    if action:
        query = query.where(Sound.action == words.resolve_sound_action(action))
    if family:
        allowed = [a.id for a in words.sound_actions() if a.family == family]
        if not allowed:
            return Page(items=[], next=None)
        query = query.where(Sound.action.in_(allowed))
    if asset_id is not None:
        query = query.where(Sound.asset_id == asset_id)
    if concepts is not None:
        query = query.where(Sound.concept_id.in_(sorted(concepts)))
    if category:
        refs = [c.id for c in VOCABULARY.all() if c.category == category]
        if not refs:
            return Page(items=[], next=None)
        query = query.where(Concept.ref.in_(refs))
    if q.strip():
        query = SOUNDS.matching(query, q, Sound.action, Sound.clip, Sound.source)
    paged = query.where(Sound.id > after) if after is not None else query
    rows = list(db.execute(paged.order_by(Sound.id).limit(limit + 1)).all())
    more = len(rows) > limit
    chosen = rows[:limit]
    kinds = _asset_kinds(db, [r[0] for r in chosen])
    return Page(
        items=[_summary(r[0], r[1], kinds) for r in chosen],
        next=str(chosen[-1][0].id) if more else None,
    )


def facets(db: Session) -> SoundFacets:
    """Counts across all sounds, for filters."""
    statuses = [
        Count(name=str(name), count=n)
        for name, n in db.execute(
            select(Sound.status, func.count(Sound.id)).group_by(Sound.status).order_by(Sound.status)
        )
    ]
    actions = [
        Count(name=str(name), count=n)
        for name, n in db.execute(
            select(Sound.action, func.count(Sound.id)).group_by(Sound.action).order_by(Sound.action)
        )
    ]
    fam_counts: Counter[str] = Counter()
    for entry in actions:
        fam = words.sound_action_family(entry.name)
        if fam:
            fam_counts[fam] += entry.count
    cat_counts: Counter[str] = Counter()
    for ref, n in db.execute(
        select(Concept.ref, func.count(Sound.id)).join(Concept, Concept.id == Sound.concept_id).group_by(Concept.ref)
    ):
        category = VOCABULARY.get(ref).category
        if category:
            cat_counts[category] += n
    categories = [Count(name=k, count=v) for k, v in sorted(cat_counts.items())]
    return SoundFacets(
        statuses=statuses,
        actions=actions,
        families=[Count(name=k, count=v) for k, v in sorted(fam_counts.items())],
        categories=categories,
    )


def for_concept(
    db: Session,
    concept: Concept,
    *,
    action: str = "",
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
    include_concept: bool = True,
    all_clips: bool = False,
    include_candidates: bool = False,
) -> list[SoundSummary]:
    """Approved sounds for `concept`, ranked most specific first (asset match, clip match, tag match, preferred, newest).

    When `asset_id` is omitted, only concept-wide (`asset_id IS NULL`) sounds are returned so an override tied to one
    visual asset never leaks onto another. When `asset_id` is given, sounds for that asset come first and concept-wide
    sounds follow as fallback unless `include_concept=False`."""
    same = SOUNDS.same(db, concept)
    query = select(Sound).where(Sound.concept_id.in_(same))
    if not include_candidates:
        query = query.where(Sound.status == "approved")
    if action:
        query = query.where(Sound.action == words.resolve_sound_action(action))
    if asset_id is not None:
        if include_concept:
            query = query.where(or_(Sound.asset_id == asset_id, Sound.asset_id.is_(None)))
        else:
            query = query.where(Sound.asset_id == asset_id)
    else:
        query = query.where(Sound.asset_id.is_(None))
    clean_clip = clip.strip()
    if clean_clip:
        query = query.where(or_(Sound.clip == clean_clip, Sound.clip == ""))
    elif not all_clips:
        query = query.where(Sound.clip == "")
    rows = list(db.scalars(query))
    wanted = set(parse_tags(tags).split())
    if wanted:
        rows = [r for r in rows if wanted <= set(r.tags.split())]
    rows.sort(
        key=lambda r: (
            asset_id is not None and r.asset_id != asset_id,
            bool(clean_clip) and r.clip != clean_clip,
            (not wanted) and bool(r.tags),
            not r.preferred,
            -r.id,
        )
    )
    kinds = _asset_kinds(db, rows)
    return [_summary(r, concept, kinds) for r in rows]


def for_taxonomy_concept(
    db: Session,
    taxonomy_concept_id: int,
    *,
    action: str = "",
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
) -> list[SoundSummary]:
    """Approved sounds for a strata-taxonomy concept id. Empty list when Etch holds none yet; 404 when taxonomy has no id."""
    tax_concept = VOCABULARY.get(taxonomy_concept_id)
    rows = SOUNDS.rows(db, tax_concept)
    if not rows:
        return []
    return for_concept(db, rows[0], action=action, asset_id=asset_id, clip=clip, tags=tags)


def for_asset(
    db: Session,
    asset_id: int,
    *,
    action: str = "",
    clip: str = "",
    tags: Sequence[str] = (),
    include_concept: bool = True,
    include_candidates: bool = False,
) -> list[SoundSummary]:
    """Sounds attached to visual `asset_id` (plus concept-wide fallbacks when `include_concept=True`)."""
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise KeyError(f"There is no asset {asset_id}.")
    concept = db.get(Concept, asset.concept_id)
    if concept is None:
        raise KeyError(f"There is no concept {asset.concept_id}.")
    return for_concept(
        db,
        concept,
        action=action,
        asset_id=asset_id,
        clip=clip,
        tags=tags,
        include_concept=include_concept,
        all_clips=not clip.strip(),
        include_candidates=include_candidates,
    )


def find_by_name(
    db: Session,
    name: str,
    *,
    action: str = "",
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
) -> list[SoundSummary]:
    """Approved sounds resolved by descriptive concept `name` (empty list if concept exists with no matching sounds)."""
    found = SOUNDS.named(db, name)
    if found is None:
        raise KeyError(f"There is no sound of {name.strip().lower()!r}.")
    concept, meant = found
    if meant:
        tagged = for_concept(db, concept, action=action, asset_id=asset_id, clip=clip, tags=[*meant.split(), *tags])
        if tagged:
            return tagged
    return for_concept(db, concept, action=action, asset_id=asset_id, clip=clip, tags=tags)


def best(
    db: Session,
    name: str,
    *,
    action: str = "",
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
) -> SoundSummary:
    """The single best approved sound for `name` (and filters), or KeyError (404) when none exists."""
    hits = find_by_name(db, name, action=action, asset_id=asset_id, clip=clip, tags=tags)
    if not hits:
        detail_action = f" {action!r}" if action else ""
        raise KeyError(f"There is no approved{detail_action} sound of {name.strip().lower()!r}.")
    return hits[0]


def _answer_request(db: Session, req: SoundRequest) -> SoundRequestOut:
    state: RequestState = "open"
    sound_id: int | None = None
    found = SOUNDS.named(db, req.name)
    if found is not None:
        concept, meant = found
        tag_list = [*meant.split(), *req.tags.split()]
        approved = for_concept(
            db, concept, action=req.action, asset_id=req.asset_id, clip=req.clip, tags=tag_list, all_clips=not req.clip
        )
        if approved:
            state, sound_id = "answered", approved[0].id
        else:
            candidates = for_concept(
                db,
                concept,
                action=req.action,
                asset_id=req.asset_id,
                clip=req.clip,
                tags=tag_list,
                all_clips=not req.clip,
                include_candidates=True,
            )
            if candidates:
                state = "unapproved"
    return SoundRequestOut(
        id=req.id,
        name=req.name,
        action=req.action,
        asset_id=req.asset_id,
        clip=req.clip,
        tags=req.tags.split(),
        note=req.note,
        created=as_utc(req.created),
        state=state,
        sound_id=sound_id,
    )


def create_request(
    db: Session,
    name: str,
    action: str,
    *,
    asset_id: int | None = None,
    clip: str = "",
    tags: Sequence[str] = (),
    note: str = "",
) -> SoundRequestOut:
    """Save a request for a sound; rejects unknown actions, empty/oversized fields, or mismatched assets."""
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Say which concept the sound is for.")
    if len(clean) > MAX_NAME:
        raise ValueError(f"Use at most {MAX_NAME} characters for the name; this is {len(clean)}.")
    canonical = words.resolve_sound_action(action)
    clean_clip = _check_clip(clip)
    clean_note = (note or "").strip()
    if len(clean_note) > MAX_NOTE:
        raise ValueError(f"Use at most {MAX_NOTE} characters for the note; this is {len(clean_note)}.")
    if asset_id is not None:
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise KeyError(f"There is no asset {asset_id}.")
        found = SOUNDS.named(db, clean)
        if found is not None and asset.concept_id not in SOUNDS.same(db, found[0]):
            raise ValueError(f"Asset {asset_id} does not belong to concept {found[0].name!r}.")
    req = SoundRequest(
        name=clean,
        action=canonical,
        asset_id=asset_id,
        clip=clean_clip,
        tags=parse_tags(tags),
        note=clean_note,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return _answer_request(db, req)


def list_requests(db: Session, *, after: int | None = None, limit: int = 60) -> Page[SoundRequestOut]:
    query = select(SoundRequest).order_by(SoundRequest.id.desc())
    if after is not None:
        query = query.where(SoundRequest.id < after)
    rows = list(db.scalars(query.limit(limit + 1)))
    more = len(rows) > limit
    chosen = rows[:limit]
    return Page(items=[_answer_request(db, r) for r in chosen], next=str(chosen[-1].id) if more else None)


def delete_request(db: Session, request_id: int) -> SoundRequestOut:
    req = db.get(SoundRequest, request_id)
    if req is None:
        raise KeyError(f"There is no sound request {request_id}.")
    out = _answer_request(db, req)
    db.delete(req)
    db.commit()
    return out
