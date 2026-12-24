"""The words are strata-taxonomy's: names, variants, category, meaning and description of everything Etch has a picture
of, read from the service and held in memory (`strata_python.assets.referenced`). Etch stores a concept's id only."""

from strata_python.assets.referenced import Vocabulary
from strata_python.clients.taxonomy import TaxonomyClient

VOCABULARY = Vocabulary(TaxonomyClient(app="strata-etch"))
