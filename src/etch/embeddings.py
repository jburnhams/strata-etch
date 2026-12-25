"""Finding a concept by meaning, for a name no concept has: strata-taxonomy compares the request with its concepts'
words (`POST /api/v1/understand`), and what Etch adds is which of them it has and the picture each would answer with."""

from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel

from etch.assets import PICTURES
from etch.requests import best_picture_id

APP = "etch"  # the app name strata-models books its work under
MAX_QUERY = 120


class Match(ApiModel):
    """A concept near a name. `distance` is cosine distance (0 the same direction, up to 2); `close` is strata-taxonomy's
    word on whether it is near enough to count; `picture_id` is the approved picture a request for its name (in no look
    in particular) would be answered with, if any."""

    concept_id: int
    name: str
    category: str
    distance: float | None  # None when meaning could not be looked up and words alone ranked it
    close: bool
    picture_id: int | None


def match(db: Session, name: str, k: int = 5) -> list[Match]:
    """The `k` concepts nearest to `name` in meaning, closest first. ValueError (a 400) for an empty or overlong name;
    `taxonomy.Unavailable` (a 503) when strata-taxonomy, or the model it asks, is down."""
    clean = " ".join((name or "").split())
    if not clean:
        raise ValueError("Say what the picture should show.")
    if len(clean) > MAX_QUERY:
        raise ValueError(f"Use at most {MAX_QUERY} characters for the name; this is {len(clean)}.")
    return [
        Match(
            concept_id=c.id,
            name=c.name,
            category=c.category,
            distance=near.distance,
            close=near.close,
            picture_id=best_picture_id(db, c)[1],
        )
        for c, near in PICTURES.nearest(db, clean, limit=k)
    ]
