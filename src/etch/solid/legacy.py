"""Links made while this library was strata-threedee. The proxy sends `/threedee/...` to `/from-threedee/...` here, and
this answers each with a redirect to where it is now, turning the old model number into the asset's id."""

import re
from urllib.parse import quote, urlencode

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from strata_python.db.web import DbSession

from etch.models import Model

# Where a path carries a model's old number, and what goes after the new one.
_BY_NUMBER = re.compile(r"^(?P<before>models/|compare/|api/models/|api/v1/instances/)(?P<id>\d{1,9})(?P<after>(/.*)?)$")


def new_path(db: Session, path: str) -> str:
    """Where `path`, one of strata-threedee's, is in Etch. KeyError (a 404) for a number no model had."""
    hit = _BY_NUMBER.match(path)
    if hit:
        found = db.scalar(select(Model.id).where(Model.legacy_id == int(hit["id"])))
        if found is None:
            raise KeyError(f"strata-threedee had no model {hit['id']}.")
        after = hit["after"]
        if hit["before"] == "api/v1/instances/" and after == "/meta":
            after = "/model/meta"
        before = "models/compare/" if hit["before"] == "compare/" else hit["before"]
        return f"{before}{found}{after}"
    # Pages whose address is not the same here: the library was at the root, and comparing had no `models/` before it.
    if path in ("", "compare"):
        return f"models/{path}".rstrip("/")
    if re.match(r"^api/v1/concepts/\d{1,9}/meta$", path):
        return path.removesuffix("meta") + "model/meta"
    return path


def add_legacy(app: FastAPI) -> None:
    @app.get("/from-threedee/{path:path}", include_in_schema=False)
    def from_threedee(path: str, request: Request, s: DbSession) -> RedirectResponse:
        # Relative, so it holds behind a proxy that serves Etch under a path: up out of `from-threedee` and the rest.
        up = "../" * (path.count("/") + 1)
        query = urlencode(request.query_params.multi_items())
        target = up + quote(new_path(s, path)) + (f"?{query}" if query else "")
        return RedirectResponse(target, status_code=308)
