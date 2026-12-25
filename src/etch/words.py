"""The words are strata-taxonomy's: names, variants, category, meaning and description of everything Etch has a picture
of, read from the service and held in memory (`strata_python.assets.referenced`). Etch stores a concept's id only."""

import time

from strata_python.assets.referenced import Vocabulary
from strata_python.clients.taxonomy import Concept, Place, TaxonomyClient, Unavailable


class _Vocabulary(Vocabulary):
    def get(self, ref: int) -> Concept:
        """An id not yet held was made since the last read (by a command or an import), so read again for it."""
        try:
            return super().get(ref)
        except KeyError:
            self.stale()
            return super().get(ref)


VOCABULARY = _Vocabulary(TaxonomyClient(app="strata-etch"))


_places: tuple[TaxonomyClient, tuple[Place, ...]] | None = None
_refused: tuple[TaxonomyClient, float] | None = None  # who did not answer, and when to ask again
RETRY_S = 30  # reading one sentence looks up many words: a service that is down is not asked once for each


def places() -> tuple[Place, ...]:
    """The countries, continents and nations strata-taxonomy knows, with what each is called. Read once: they change
    with a release of that service, which restarting Etch picks up."""
    global _places, _refused
    client = VOCABULARY.client
    if _places is None or _places[0] is not client:
        if _refused and _refused[0] is client and time.monotonic() < _refused[1]:
            raise Unavailable("strata-taxonomy is not answering")
        try:
            _places = client, client.places()
        except Unavailable:
            _refused = client, time.monotonic() + RETRY_S
            raise
    return _places[1]
