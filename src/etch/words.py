"""The words are strata-taxonomy's: names, variants, category, meaning and description of everything Etch has a picture
of, read from the service and held in memory (`strata_python.assets.referenced`). Etch stores a concept's id only."""

import time

from pydantic import Field
from strata_python.assets.referenced import Vocabulary
from strata_python.clients.taxonomy import Concept, Place, Rejected, TaxonomyClient, Unavailable
from strata_python.contracts import ApiModel
from strata_python.model3d import animation


class _Vocabulary(Vocabulary):
    def get(self, ref: int) -> Concept:
        """An id not yet held was made since the last read (by a command or an import), so read again for it."""
        try:
            return super().get(ref)
        except KeyError:
            self.stale()
            return super().get(ref)


VOCABULARY = _Vocabulary(TaxonomyClient(app="strata-etch"))

SOUND_ACTIONS_LIST = "sound-actions"


class SoundAction(ApiModel):
    """One canonical sound action from strata-taxonomy's `sound-actions` list."""

    id: str
    word: str
    family: str = ""
    aliases: list[str] = Field(default_factory=list)
    audioset_id: str = ""


_FALLBACK_SOUND_ACTIONS: tuple[SoundAction, ...] = tuple(SoundAction(id=a, word=a) for a in animation.ACTIONS)


_places: tuple[TaxonomyClient, tuple[Place, ...]] | None = None
_refused: tuple[TaxonomyClient, float] | None = None  # who did not answer, and when to ask again
_sound_actions: tuple[TaxonomyClient, tuple[SoundAction, ...]] | None = None
_sound_actions_refused: tuple[TaxonomyClient, float] | None = None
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


def sound_actions() -> tuple[SoundAction, ...]:
    """The canonical sound actions governed by strata-taxonomy (`sound-actions` list). Cached per client; falls back
    to the 8 animation actions when an older taxonomy server answers 404 (`Rejected`)."""
    global _sound_actions, _sound_actions_refused
    client = VOCABULARY.client
    if _sound_actions is None or _sound_actions[0] is not client:
        if (
            _sound_actions_refused
            and _sound_actions_refused[0] is client
            and time.monotonic() < _sound_actions_refused[1]
        ):
            raise Unavailable("strata-taxonomy is not answering")
        try:
            wl = client.word_list(SOUND_ACTIONS_LIST)
            parsed = tuple(
                SoundAction(
                    id=item.id,
                    word=item.label,
                    family=item.fields.get("family", ""),
                    aliases=[a for a in (item.fields.get("aliases") or "").split() if a],
                    audioset_id=item.fields.get("audioset_id", ""),
                )
                for item in wl.items
            )
            _sound_actions = client, parsed
        except Rejected:
            _sound_actions = client, _FALLBACK_SOUND_ACTIONS
        except Unavailable:
            _sound_actions_refused = client, time.monotonic() + RETRY_S
            raise
    return _sound_actions[1]


def reset_sound_actions_cache() -> None:
    """Clear cached sound actions so a test or refresh re-reads strata-taxonomy."""
    global _sound_actions, _sound_actions_refused
    _sound_actions, _sound_actions_refused = None, None


def resolve_sound_action(raw: str) -> str:
    """Normalise an action id, label or alias to its canonical taxonomy id, or raise ValueError."""
    clean = " ".join((raw or "").strip().lower().split())
    slug = clean.replace(" ", "-")
    if clean:
        for action in sound_actions():
            keys = {action.id.lower(), action.word.lower(), action.word.lower().replace(" ", "-")}
            for alias in action.aliases:
                al = alias.lower()
                keys.add(al)
                keys.add(al.replace("-", " "))
            if clean in keys or slug in keys:
                return action.id
    raise ValueError(f"There is no sound action {raw!r}; see /api/sounds/actions for the list from strata-taxonomy.")


def sound_action_family(action: str) -> str:
    """The `sound-family` for a canonical action id, or empty string if unknown or unlisted."""
    try:
        for entry in sound_actions():
            if entry.id == action:
                return entry.family
    except Unavailable:
        return ""
    return ""
