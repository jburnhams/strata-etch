"""Etch's copy of strata-taxonomy's words."""

from strata_python.clients.taxonomy import Concept, ConceptName
from strata_python.clients.taxonomy_memory import MemoryTaxonomy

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
