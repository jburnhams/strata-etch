"""Which country a word means: by name, former or other spelling, or ISO 3166 code. The data is taxonomies'
(`geodata/places.json`, built by `tools/build_places_data.py`); nothing about a country's names is decided here."""

import functools
import json
import unicodedata
from pathlib import Path

from strata_python.contracts import ApiModel

DATA = Path(__file__).parent / "geodata" / "places.json"


class Country(ApiModel):
    id: str  # the Wikidata id
    iso2: str
    iso3: str
    type: str
    status: str  # "un member", "un observer", "partly recognised" or "none"
    preferred: list[str]
    official: list[str]
    short: list[str]
    alias: list[str]

    @property
    def name(self) -> str:
        return self.preferred[0]


def fold(text: str) -> str:
    """Case, accents, punctuation and a leading "the" do not tell two countries apart."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    words = "".join(c if c.isalnum() else " " for c in plain.replace("&", " and ")).split()
    return " ".join(words[1:] if words[:1] == ["the"] else words)


@functools.cache
def countries() -> tuple[Country, ...]:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    return tuple(Country.model_validate(p) for p in data["places"] if p["preferred"])


@functools.cache
def _index() -> tuple[dict[str, list[Country]], ...]:
    """One table per strength of match, strongest first: a preferred name beats a code, which beats an alias."""
    tables: tuple[dict[str, list[Country]], ...] = ({}, {}, {}, {})
    for c in countries():
        codes = [c.id, c.iso2, c.iso3]
        for table, words in zip(tables, (c.preferred, codes, c.official + c.short, c.alias), strict=True):
            # "Myanmar (Burma)" is found by either word too.
            parts = [part for w in words if "(" in w for part in w.rstrip(")").split("(", 1)]
            for key in {fold(w) for w in [*words, *parts] if w}:
                if key:
                    table.setdefault(key, []).append(c)
    return tables


def find(query: str) -> Country:
    """The one country `query` names. KeyError when none does, ValueError when several do equally well."""
    key = fold(query).removeprefix("flag of ").removeprefix("the ")
    for table in _index():
        found = table.get(key, [])
        if len(found) > 1:  # a current state wins over a territory that shares the word
            found = [c for c in found if c.status.startswith("un ")] or found
        if len(found) == 1:
            return found[0]
        if found:
            raise ValueError(f"{query!r} could be {' or '.join(c.name for c in found)}; say which.")
    raise KeyError(f"There is no country called {query!r}.")
