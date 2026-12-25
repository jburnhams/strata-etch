"""Etch's copy of strata-taxonomy's words."""

import pytest
from strata_python.clients.taxonomy import Concept, ConceptName
from strata_python.clients.taxonomy import Place, Unavailable
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

from etch import geo

from etch import specs
from etch.models import Concept as Row
from etch.words import VOCABULARY


def test_a_concept_made_since_the_last_read_is_read_at_once(taxonomy: MemoryTaxonomy):
    taxonomy.put(Concept(1, "cat"))
    assert VOCABULARY.get(1).name == "cat"
    taxonomy.put(Concept(2, "dog"))  # by another process
    assert VOCABULARY.get(2).name == "dog"


def test_a_name_is_added_over_a_search_word_of_the_same_text(taxonomy: MemoryTaxonomy):
    taxonomy.put(Concept(1, "tram", names=(ConceptName("car", "", "keyword"),)))
    assert specs.add_words(Row(ref=1), [("car", "keyword")]) == 0
    assert specs.add_words(Row(ref=1), [("car", "added")]) == 1


def test_a_taxonomy_that_is_down_is_not_asked_for_every_word(taxonomy: MemoryTaxonomy, monkeypatch: pytest.MonkeyPatch):
    asked: list[int] = []

    def down() -> tuple[Place, ...]:
        asked.append(1)
        raise Unavailable("down")

    monkeypatch.setattr(taxonomy, "places", down)
    assert geo.detect("a map of France with Spain")
    assert len(asked) == 1
