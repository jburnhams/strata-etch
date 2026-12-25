"""The words are strata-taxonomy's: names, variants, category, meaning and description of everything Etch has a picture
of, read from the service and held in memory (`strata_python.assets.referenced`). Etch stores a concept's id only."""

from strata_python.assets.referenced import Vocabulary
from strata_python.clients.taxonomy import Concept, TaxonomyClient


class _Vocabulary(Vocabulary):
    def get(self, ref: int) -> Concept:
        """An id not yet held was made since the last read (by a command or an import), so read again for it."""
        try:
            return super().get(ref)
        except KeyError:
            self.stale()
            return super().get(ref)


VOCABULARY = _Vocabulary(TaxonomyClient(app="strata-etch"))
