"""Official flags, fetched from Wikimedia Commons and filed in the library for a person to approve. Etch never draws or
edits one: the master is the file Commons serves, kept with its page, author and licence.

Which file is a country's flag is Wikidata's "flag image" (P41, the preferred value only), so there is no list of file
names to keep here. A flag is filed as `flag:<preferred name>` in the look `official`; those facts about the file are in
the concept's spec (`canvas.flag`), since a look can carry only one licence and every flag has its own."""

import html
import re
import urllib.parse
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.contracts import ApiModel
from strata_python.http import Http
from strata_python.svg.guard import validate_and_measure_svg
from strata_python.svg.render import render_svg_to_png

from etch import importer, library, places, specs
from etch.assets import concept_ids
from etch.models import Look, Picture, PictureSpecRecord

LOOK = "official"
USER_AGENT = "etch-flag-import/1.0 (https://github.com/jburnhams/strata-etch)"  # Wikimedia asks for a way to reach us
QUERY_URL = "https://query.wikidata.org/sparql"
COMMONS_URL = "https://commons.wikimedia.org/w/api.php"
BATCH = 50  # titles Commons answers in one call


class Source(ApiModel):
    """Where one flag file came from and on what terms."""

    title: str  # "File:Flag of France.svg"
    source_url: str  # its page on Commons, which states the licence in full
    licence: str
    licence_url: str
    author: str
    sha1: str  # of the file as Commons held it
    wikidata: str
    iso2: str
    iso3: str


class Flag(Source):
    country: str
    picture_id: int
    status: str
    svg: str


class ImportResult(ApiModel):
    added: list[str]
    already_there: list[str]
    failed: list[str]  # "Country: why", never dropped silently


def client() -> Http:
    # Commons rate-limits bursts from shared addresses, so go slowly and wait as long as it says.
    return Http(USER_AGENT, min_interval=1.5, attempts=8, cool_down=0, https_only=True)


def wanted(names: Sequence[str] = (), *, observers: bool = False, all_places: bool = False) -> list[places.Country]:
    """The named countries, else every UN member (with `observers`, the two observers too; `all_places`, everything)."""
    if names:
        return [places.find(n) for n in names]
    statuses = {"un member", "un observer"} if observers else {"un member"}
    return [c for c in places.countries() if all_places or c.status in statuses]


def _flag_titles(http: Http, ids: Sequence[str], query_url: str) -> dict[str, str]:
    values = " ".join(f"wd:{i}" for i in ids)
    query = f"SELECT ?c ?f WHERE {{ VALUES ?c {{ {values} }} ?c wdt:P41 ?f }} ORDER BY ?c ?f"
    reply = http.get(query_url, params={"query": query, "format": "json"})
    reply.raise_for_status()
    found: dict[str, str] = {}
    for row in reply.json()["results"]["bindings"]:
        name = urllib.parse.unquote(row["f"]["value"].rsplit("/", 1)[-1])
        found.setdefault(row["c"]["value"].rsplit("/", 1)[-1], f"File:{name}")
    return found


def _plain(text: str) -> str:
    """Commons gives an author as HTML."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", text)).split())


def _file_info(http: Http, titles: Sequence[str], commons_url: str) -> dict[str, dict[str, str]]:
    reply = http.get(
        commons_url,
        params={
            "action": "query",
            "format": "json",
            "formatversion": 2,
            "redirects": 1,
            "titles": "|".join(titles),
            "prop": "imageinfo",
            "iiprop": "url|sha1|extmetadata",
        },
    )
    reply.raise_for_status()
    query = reply.json()["query"]
    # A title may be spelled again by Commons ("_" to " ") or redirect to the file's newer name.
    moved = {m["from"]: m["to"] for key in ("normalized", "redirects") for m in query.get(key, [])}
    pages = {p["title"]: p for p in query["pages"]}
    out: dict[str, dict[str, str]] = {}
    for title in titles:
        final = title
        for _ in range(3):
            final = moved.get(final, final)
        info = (pages.get(final, {}).get("imageinfo") or [None])[0]
        if info is None:
            continue
        meta = {k: str(v.get("value", "")) for k, v in info.get("extmetadata", {}).items()}
        out[title] = {
            "title": final,
            "url": info["url"],
            "source_url": info["descriptionurl"],
            "sha1": info["sha1"],
            "licence": _plain(meta.get("LicenseShortName", "")),
            "licence_url": meta.get("LicenseUrl", ""),
            "author": _plain(meta.get("Artist", ""))[:300],
        }
    return out


def concept_name(country: places.Country) -> str:
    return f"flag:{country.name}".lower()


def _look(db: Session) -> None:
    if db.scalar(select(Look.id).where(Look.name == LOOK)) is None:
        importer.add_look(db, LOOK, "Official flags", "Each flag has its own", "Wikimedia Commons")


def _file(db: Session, country: places.Country, info: dict[str, str], data: bytes) -> bool:
    """File one downloaded flag as a candidate; False when this very file is already there."""
    svg = data.decode("utf-8-sig")
    validate_and_measure_svg(svg)
    render_svg_to_png(svg, width=64, font_files=library.FONTS)  # one that cannot be drawn is no use to anyone
    name = concept_name(country)
    digest = library.digest(svg)
    if db.scalar(
        select(Picture.id)
        .join(Look, Look.id == Picture.look_id)
        .where(Picture.concept_id.in_(concept_ids(db, name)), Look.name == LOOK, Picture.svg_sha256 == digest)
    ):
        return False
    source = Source(
        **{k: info[k] for k in ("title", "source_url", "licence", "licence_url", "author", "sha1")},
        wikidata=country.id,
        iso2=country.iso2,
        iso3=country.iso3,
    )
    spec = specs.PictureSpec(kind="illustration", alt=f"Flag of {country.name}", canvas={"flag": source.model_dump()})
    record = specs.save_spec(db, name, spec, author_model="code", prompt_version="commons")
    picture = specs.put_picture(
        db,
        name,
        LOOK,
        svg,
        origin="imported",
        source_ref=f"commons:{info['sha1'][:12]}:{info['title']}"[:160],
        spec_version=record.version,
    )
    picture.tags = ""
    db.commit()
    return True


def import_flags(
    db: Session,
    wanted_countries: Sequence[places.Country],
    http: Http | None = None,
    *,
    query_url: str = QUERY_URL,
    commons_url: str = COMMONS_URL,
) -> ImportResult:
    """Fetch and file each country's flag. Running it again adds only files that have changed or failed before."""
    http = http or client()
    _look(db)
    titles = _flag_titles(http, [c.id for c in wanted_countries], query_url)
    unique = sorted(set(titles.values()))
    info: dict[str, dict[str, str]] = {}
    for start in range(0, len(unique), BATCH):
        info |= _file_info(http, unique[start : start + BATCH], commons_url)
    out = ImportResult(added=[], already_there=[], failed=[])
    for country in wanted_countries:
        found = info.get(titles.get(country.id, ""))
        if found is None:
            out.failed.append(f"{country.name}: no flag file found")
            continue
        try:
            reply = http.get(found["url"])
            reply.raise_for_status()
            added = _file(db, country, found, reply.body)
        except Exception as e:  # one bad file or refused download must not lose the other 192
            db.rollback()
            out.failed.append(f"{country.name}: {e}")
            continue
        (out.added if added else out.already_there).append(country.name)
    return out


def get(db: Session, query: str, status: str = "approved") -> Flag:
    """The flag of the country `query` names (a name or ISO code): the newest approved file."""
    country = places.find(query)
    row = db.execute(
        select(Picture, PictureSpecRecord)
        .join(Look, Look.id == Picture.look_id)
        .join(PictureSpecRecord, PictureSpecRecord.id == Picture.spec_id)
        .where(
            Picture.concept_id.in_(concept_ids(db, concept_name(country))),
            Look.name == LOOK,
            Picture.status == status,
        )
        .order_by(Picture.preferred.desc(), Picture.decided.desc(), Picture.id.desc())
        .limit(1)
    ).first()
    if row is None:
        raise KeyError(f"There is no {status} flag of {country.name} yet; `etch import flags` fetches one to approve.")
    picture, record = row
    source = Source.model_validate(record.body["canvas"]["flag"])
    return Flag(
        **source.model_dump(), country=country.name, picture_id=picture.id, status=picture.status, svg=picture.svg
    )
