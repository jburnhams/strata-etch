"""The library as a tree: strata-taxonomy says which node each concept is in (`GET /api/v1/categories`), and here the
pictures, the 3D models or the sounds are counted into it. Materials are nearly all one node of that tree, so theirs is
strata-taxonomy's families (wood, stone). A node with fewer assets than `fold` is not worth a step of its own: it is not
offered, and its assets are shown with its parent's."""

import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.assets.store import STATUSES
from strata_python.clients.taxonomy import CategoryBook, CategoryNode, Material, TaxonomyClient
from strata_python.contracts import ApiModel

from etch.models import Concept, Look, MaterialLook, Model, Picture, Sound
from etch.words import VOCABULARY

FOLD = 24
KEEP_S = 60.0  # the tree and who is where change hourly at most
PREVIEWS = 4
Kind = Literal["pictures", "models", "materials", "sounds"]

_read: tuple[TaxonomyClient, float, CategoryBook] | None = None


class Crumb(ApiModel):
    key: str
    label: str


class Branch(ApiModel):
    key: str
    label: str
    count: int
    previews: list[int]  # picture, model or material ids; sounds have nothing to show


class BrowseView(ApiModel):
    node: str  # "" is the whole library
    trail: list[Crumb]  # from the top down to `node`
    branches: list[Branch]  # largest first
    total: int  # assets under `node`
    loose: int  # those in none of the branches: the ones to show here


def _categories() -> CategoryBook:
    global _read
    client = VOCABULARY.client
    held = _read  # once: another thread may forget it meanwhile
    if held is None or held[0] is not client or time.monotonic() - held[1] > KEEP_S:
        held = _read = client, time.monotonic(), client.categories()
    return held[2]


def forget() -> None:
    """Read the tree again at the next question."""
    global _read
    _read = None


def _held(db: Session, kind: Kind, status: str | None, look: str | None) -> dict[int, list[int]]:
    """Each concept's asset ids, of those asked for: Etch's concept ids, but strata-taxonomy's for materials, as their
    looks are filed. Pictures are of any status unless asked; the rest are the approved ones, as their own screens have
    them. A look is only a picture's."""
    every = kind == "sounds" and status == ""  # as the sounds' own list takes it
    if status is not None and not every and status not in STATUSES:
        raise ValueError(f"The status must be one of {', '.join(STATUSES)}; not {status!r}.")
    wanted = status or "approved"
    if kind == "models":
        stmt = select(Model.concept_id, Model.id).where(Model.status == wanted).order_by(Model.id)
    elif kind == "sounds":
        stmt = select(Sound.concept_id, Sound.id).order_by(Sound.id)
        if not every:
            stmt = stmt.where(Sound.status == wanted)
    elif kind == "materials":
        stmt = select(MaterialLook.concept_id, MaterialLook.id).where(MaterialLook.status == wanted)
        stmt = stmt.order_by(MaterialLook.id)
    else:
        stmt = select(Picture.concept_id, Picture.id).order_by(Picture.id)
        if status is not None:
            stmt = stmt.where(Picture.status == status)
        if look:
            stmt = stmt.join(Look, Look.id == Picture.look_id).where(Look.name == look)
    held: dict[int, list[int]] = defaultdict(list)
    for concept, asset in db.execute(stmt):
        held[concept].append(asset)
    return held


def _placed(db: Session, concepts: list[int]) -> tuple[dict[str, CategoryNode], dict[int, str]]:
    """The tree, and the node of each of Etch's concepts that has one."""
    book = _categories()
    rows = db.scalars(select(Concept).where(Concept.id.in_(concepts)))
    return {n.key: n for n in book.nodes}, {c.id: book.concepts.get(c.said.id, "") for c in rows}


def _families(materials: Sequence[Material] | None) -> tuple[dict[str, CategoryNode], dict[int, str]]:
    """The materials' tree, one node a family. A concept that is no longer a material is left out."""
    of = {m.concept_id: m.family for m in (VOCABULARY.client.materials() if materials is None else materials)}
    return {f: CategoryNode(f, f.capitalize()) for f in set(of.values()) if f}, of


class _Tree:
    """The assets asked for, filed: `under` each node, the concepts in it and below."""

    def __init__(
        self,
        db: Session,
        kind: Kind,
        status: str | None,
        look: str | None,
        materials: Sequence[Material] | None = None,
    ) -> None:
        self.held = _held(db, kind, status, look)
        if kind == "materials":
            self.nodes, node_of = _families(materials)
            self.held = {c: assets for c, assets in self.held.items() if c in node_of}
        else:
            self.nodes, node_of = _placed(db, list(self.held))
        self.under: defaultdict[str, set[int]] = defaultdict(set)
        self.count: Counter[str] = Counter()
        for concept, assets in self.held.items():
            key = node_of.get(concept, "")
            if key not in self.nodes:
                key = ""  # not placed yet, or in a node the tree no longer has: shown at the top
            while True:
                self.under[key].add(concept)
                self.count[key] += len(assets)
                if not key:
                    break
                key = self.nodes[key].parent

    def branches(self, node: str, fold: int) -> list[str]:
        big = [n.key for n in self.nodes.values() if n.parent == node and self.count[n.key] >= max(fold, 1)]
        return sorted(big, key=lambda k: (-self.count[k], self.nodes[k].label))

    def own(self, node: str, fold: int) -> set[int]:
        return self.under[node].difference(*(self.under[k] for k in self.branches(node, fold)))

    def check(self, node: str) -> None:
        if node and node not in self.nodes:
            raise KeyError(f"There is no category called {node!r}.")


def view(
    db: Session,
    node: str = "",
    fold: int = FOLD,
    status: str | None = None,
    look: str | None = None,
    kind: Kind = "pictures",
) -> BrowseView:
    tree = _Tree(db, kind, status, look)
    tree.check(node)
    trail: list[Crumb] = []
    key = node
    while key:
        trail.insert(0, Crumb(key=key, label=tree.nodes[key].label))
        key = tree.nodes[key].parent
    branches = [
        Branch(
            key=k,
            label=tree.nodes[k].label,
            count=tree.count[k],
            previews=[]
            if kind == "sounds"
            else [tree.held[c][-1] for c in sorted(tree.under[k], key=lambda c: (-len(tree.held[c]), c))[:PREVIEWS]],
        )
        for k in tree.branches(node, fold)
    ]
    total = tree.count[node]
    return BrowseView(
        node=node,
        trail=trail,
        branches=branches,
        total=total,
        loose=total - sum(b.count for b in branches),
    )


def concepts_at(
    db: Session,
    node: str,
    fold: int,
    status: str | None,
    look: str | None,
    kind: Kind = "pictures",
    materials: Sequence[Material] | None = None,
) -> set[int]:
    """The concepts whose assets are shown at `node` itself; `fold` 0 takes everything under it. Ids as `_held` has
    them."""
    tree = _Tree(db, kind, status, look, materials)
    tree.check(node)
    return tree.own(node, fold) if fold else tree.under[node]
