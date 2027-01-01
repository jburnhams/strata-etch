"""Command line. From strata-python: `doctor` (versions and imports), `set` (a setting), `serve` (the web server) and
`openapi` (the schema file the web app's types are generated from). The app's own:

    etch import flashtap CATALOGUE --noto PATH [--lucide PATH]   add flashtap's pictures to the library
    etch import icons FILE [--noto PATH] [--lucide PATH] [--look NAME]   add standalone concept icons / seed SVGs
    etch look add NAME --title TITLE [--licence L] [--attribution A]                make a look of Etch's own
    etch import briefs SOURCE                                    add diagram briefs as diagram concepts with their specs
    etch import maps [FILE] [--look NAME]                        add declarative region-backed maps to the library
    etch import flags [--country NAME] [--observers] [--all]     fetch official flags from Wikimedia Commons to approve
    etch flag COUNTRY [-o FILE] [--width N]                      a country's approved flag, its source and licence
    etch map [words | --area A --capitals ...] [-o FILE] [--save]  draw a map or globe from real geography
    etch drawn WORDS... [--save] [-o FILE]                       draw a clock, fraction, coin, number line... from code
    etch export maps [-o FILE] [--look NAME] [--svg-dir DIR]     export approved region-backed maps as JSON
    etch search [WORDS...] [--status candidate|approved|rejected|superseded] [--look NAME]        find pictures
    etch approve ID / etch unapprove ID / etch reject ID [--reason WHY] [--note TEXT]                                        set a picture's status
    etch request NAME [--look NAME] [--note TEXT] [--spec FILE]                ask for a picture
    etch parts ID [FILE]                                                       show or set what can be recoloured
    etch regions ID [FILE | --clear]                                           show or set named 0..1 regions/anchors
    etch auto-approve [--dry-run] [--semantic]                                approve what passes the checks
    etch propose-parts [--sheet F] [--apply] [--only F] [--leave ID]                      propose parts by rule, for a person to check
    etch decisions ID [--json]                                               show the picture's review audit history
    etch requests                                                              list requests and their answers
    etch manifest [--look NAME]                                                content-addressed approved manifest
    etch draw NAME [--look NAME] [--spec-version N]                            ask strata-agent to draw a concept's spec
    etch jobs [--refresh] / etch cancel JOB                                    list drawings, collect finished ones, stop one
    etch check [PICTURE ...]                                                   match pictures against the library (strata-models)
    etch seen [--limit N | --list | --unknown] [--every] [--model M]           have a vision model name what is in each picture (strata-models)
    etch describe [--all] [--limit N]                                          write a one-line description of each concept (strata-models free group)
    etch match NAME [--limit N]                                                concepts nearest a name in meaning
    etch concepts show NAME / etch concepts merge KEEP OTHER [--tag TAG] / etch concepts rename NAME NEW [--tag TAG]       a concept with its pictures; join two that are one thing
    etch prefer ID / etch tag ID [TAG ...]                                     choose the preferred picture; tell pictures apart
    etch taxonomy missing [--level N] [--group G]                              what a picture library should show and this one does not
    etch sound ...                                                             sounds library (sound_cli.py)
    etch models ...                                                            3D models (solid/cli.py)
    etch generate ...                                                          procedural buildings & towns (generators/cli.py)"""

import argparse
import json
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast, get_args

from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from strata_python import cli as shared
from strata_python.client import Rejected, Unavailable
from strata_python.clients import models
from strata_python.clients.taxonomy import TaxonomyClient
from strata_python.colours import Part
from strata_python.http import HttpError
from strata_python.scene import Colour, State
from strata_python.svg.render import render_svg_to_png

from etch import (
    __version__,
    animation,
    animation_media,
    assets,
    autoapprove,
    briefs,
    coded,
    coded_saved,
    colours,
    concepts,
    db,
    describe,
    drawing,
    embeddings,
    flags,
    geo,
    importer,
    library,
    maps,
    maps_saved,
    materials,
    picmatch,
    propose,
    seen,
    settings,
    specs,
    specwriter,
    tags,
    taxonomy,
    textures,
    verdicts,
)
from etch import requests as asks
from etch.generators.cli import add_commands as add_generate_commands
from etch.models import Asset, Model, Picture
from etch.solid import ahead
from etch.solid import library as solid
from etch.solid.cli import add_commands as add_model_commands
from etch.sound_cli import add_commands as add_sound_commands

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.orm import Session


def run_server(host: str, port: int) -> None:
    from etch.server import app as server_app  # here, so the other commands do not import FastAPI's routes

    server_app.main(["--host", host, "--port", str(port)])


def create_app() -> "FastAPI":
    from etch.server.app import create_app as create  # only when `openapi` runs

    return create()


def _say(args: argparse.Namespace, data: object, text: str) -> None:
    print(json.dumps(data, indent=1) if args.json else text)


def _say_import(args: argparse.Namespace, result: importer.ImportResult) -> int:
    skipped = f", skipped {len(result.skipped)} (their set was not given or lacks the icon)" if result.skipped else ""
    _say(
        args,
        result.model_dump(mode="json"),
        f"{result.pictures} pictures added ({result.concepts} new concepts), {result.already_there} already there{skipped}",
    )
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    sets = {"noto": args.noto, "lucide": args.lucide}
    given = {name: Path(path) for name, path in sets.items() if path}
    if not given:
        sys.exit(
            "Give at least one icon set: --noto PATH or --lucide PATH (each an iconify icons.json, or the folder holding it)."
        )
    try:
        with db.session() as s:
            result = importer.import_flashtap(s, Path(args.catalogue), given)
    except ValueError as e:
        sys.exit(str(e))
    return _say_import(args, result)


def cmd_import_icons(args: argparse.Namespace) -> int:
    sets = {"noto": args.noto, "lucide": args.lucide}
    given = {name: Path(path) for name, path in sets.items() if path}
    manifest_path = Path(args.file)
    if not given:
        has_local_svg = False
        try:
            raw: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
            has_local_svg = isinstance(raw, list) and any(
                isinstance(item, dict) and bool(cast("dict[str, Any]", item).get("svg"))
                for item in cast("list[Any]", raw)
            )
        except (OSError, ValueError):
            pass
        if not has_local_svg:
            sys.exit(
                "Give at least one icon set: --noto PATH or --lucide PATH (each an iconify icons.json, or the folder holding it)."
            )
    try:
        with db.session() as s:
            result = importer.import_icons(s, manifest_path, given, look=args.look, for_review=args.for_review)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    return _say_import(args, result)


def cmd_import_briefs(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            r = briefs.import_briefs(s, Path(args.source))
    except (FileNotFoundError, ValueError) as e:
        sys.exit(str(e))
    lines = [f"{len(r.saved)} specs saved, {len(r.already_there)} already had one, {len(r.skipped)} left out"]
    lines += [f"  left out: {x}" for x in r.skipped]
    _say(args, r.model_dump(mode="json"), "\n".join(lines))
    return 0


def cmd_look_add(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            look = importer.add_look(s, args.name, args.title, args.licence, args.attribution)
            made = {"name": look.name, "title": look.title}
    except ValueError as e:
        sys.exit(str(e))
    _say(args, made, f"look {made['name']!r} made ({made['title']})")
    return 0


def cmd_import_maps(args: argparse.Namespace) -> int:
    seed_path = Path(args.file) if args.file else None
    try:
        with db.session() as s:
            result = maps.import_maps(s, seed_path, look=args.look)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    _say(
        args,
        result.model_dump(mode="json"),
        f"{result.pictures} maps added ({result.concepts} new concepts, {result.specs} specs, {result.aliases} aliases), {result.already_there} already there",
    )
    return 0


def cmd_import_flags(args: argparse.Namespace) -> int:
    try:
        countries = flags.wanted(args.country, observers=args.observers, all_places=args.all)
        with db.session() as s:
            result = flags.import_flags(s, countries)
    except (KeyError, ValueError, HttpError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    lines = [f"{len(result.added)} flags added to approve, {len(result.already_there)} already there"]
    lines += [f"failed: {f}" for f in result.failed]
    _say(args, result.model_dump(mode="json"), "\n".join(lines))
    return 1 if result.failed else 0


def cmd_flag(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            flag = flags.get(s, " ".join(args.country))
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    if args.output:
        output = Path(args.output)
        if output.suffix.lower() == ".png":
            output.write_bytes(render_svg_to_png(flag.svg, width=args.width, font_files=library.FONTS))
        else:
            output.write_text(flag.svg, encoding="utf-8")
    text = f"{flag.country} ({flag.iso2}): {flag.licence or 'licence on its page'}; {flag.source_url}"
    _say(args, flag.model_dump(mode="json", exclude={"svg"}), text)
    return 0


def cmd_export_maps(args: argparse.Namespace) -> int:
    output_path = Path(args.output) if args.output else None
    svg_dir = Path(args.svg_dir) if args.svg_dir else None
    try:
        with db.session() as s:
            bundle = maps.write_maps_export(s, output_path, look=args.look, svg_dir=svg_dir)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    if output_path is None:
        print(json.dumps(bundle.model_dump(mode="json"), indent=1))
    else:
        _say(
            args,
            {"output": str(output_path), "maps": len(bundle.maps)},
            f"exported {len(bundle.maps)} map(s) to {output_path}",
        )
    return 0


def cmd_map(args: argparse.Namespace) -> int:
    if args.words:
        req = geo.detect(" ".join(args.words))
        if req is None:
            sys.exit('No map is asked for there; say "map of ..." or "globe ...".')
    else:
        req = geo.MapRequest(
            area=args.area,
            view="globe" if args.globe else "flat",
            by="continents" if args.continents else "countries",
            countries=args.countries,
            seas=args.seas,
            capitals=args.capitals,
            cities=args.cities,
            highlight=args.highlight,
        )
    req.look = args.look
    req.label_order, req.label_size = args.label_order, args.label_size
    req.label_spacing, req.max_labels = args.label_spacing, args.max_labels
    try:
        with db.session() as s:
            saved = maps_saved.save(s, req) if args.save else None
            out = saved.map if saved else maps_saved.draw(s, req)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    if args.output:
        Path(args.output).write_text(out.svg + "\n", encoding="utf-8")
    made = {
        "name": saved.name if saved else None,
        "picture_id": saved.picture_id if saved else None,
        "area": out.area,
        "labelled": [x.name for x in out.labels],
        "dropped": out.dropped,
    }
    filed = f", filed as {saved.name!r} (#{saved.picture_id}) to approve" if saved else ""
    _say(args, made, f"map of {out.title}: {len(out.labels)} labels, {len(out.dropped)} did not fit{filed}")
    return 0


def cmd_drawn(args: argparse.Namespace) -> int:
    if args.switch:
        if args.words or args.look or args.save or args.output:
            sys.exit("Use --switch on its own: it draws every emoji concept and files each to approve.")
        with db.session() as s:
            filed, skipped = coded_saved.switch(s)
            if args.approve:
                for d in filed:
                    if d.picture_id is not None:  # save always files one
                        status = library.detail(s, d.picture_id).status
                        if status == "candidate":
                            status = library.set_status(s, d.picture_id, "approved").status
                        if status != "approved":  # someone rejected this drawing: that stands
                            skipped[d.name] = f"its drawing (#{d.picture_id}) was {status}"
                            continue
                        # Preferred, so it answers a plain request instead of the emoji in its own look.
                        concepts.prefer(s, d.picture_id)
                _tell_agent(s)
            else:  # a drawing someone has already decided on is not waiting to be approved
                for d in filed:
                    if d.picture_id is not None:
                        status = library.detail(s, d.picture_id).status
                        if status != "candidate":
                            skipped[d.name] = f"its drawing (#{d.picture_id}) was already {status}"
        filed = [d for d in filed if d.name not in skipped]
        said = "".join(f"  #{d.picture_id:<5} {d.name}\n" for d in filed)
        said += "".join(f"  left out: {name}: {why}\n" for name, why in skipped.items())
        data = {"filed": [d.model_dump(mode="json", exclude={"svg"}) for d in filed], "skipped": skipped}
        _say(args, data, f"{said}{len(filed)} drawn, {'approved and preferred' if args.approve else 'to approve'}")
        return 0
    if args.approve:
        sys.exit("--approve goes with --switch.")
    req = coded.detect(" ".join(args.words))
    if req is None:
        kinds = ", ".join(k.kind for k in coded.kinds())
        sys.exit(f'Say the whole picture, such as "clock showing half past three". Etch draws: {kinds}.')
    req.look = args.look
    try:
        if args.save:
            with db.session() as s:
                out = coded_saved.save(s, req)
        else:
            out = coded.draw(req)
    except (RuntimeError, ValueError) as e:
        sys.exit(str(e))
    if args.output:
        Path(args.output).write_text(out.svg + "\n", encoding="utf-8")
    filed = f", filed as {out.name!r} (#{out.picture_id}) to approve" if args.save else ""
    _say(args, out.model_dump(mode="json", exclude={"svg"}), out.alt + filed)
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    with db.session() as s:
        page = library.search(s, " ".join(args.words), args.status, args.look, None, None, args.limit)
    if args.json:
        print(json.dumps(page.model_dump(mode="json"), indent=1))
        return 0
    for p in page.items:
        print(f"  #{p.id:<5} {p.name:24} {p.look:7} {p.status:10} {p.category}")
    if not page.items:
        print("  (no pictures found)")
    elif page.next:
        print(f"  ... more: raise --limit above {args.limit}")
    return 0


TELL_S = 5.0  # a person is waiting for their prompt back; the server's own sender has longer


def _tell_agent(s: "Session") -> None:
    """Send strata-agent what is waiting to be said of its drawings. The decision is already kept, so a failure is only
    mentioned (on stderr: `--json` output stays JSON)."""
    if waiting := verdicts.deliver(s, timeout_s=TELL_S):
        print(f"strata-agent has not been told yet and will be later: {waiting}", file=sys.stderr)


def _set_status(args: argparse.Namespace, status: str) -> int:
    try:
        with db.session() as s:
            d = library.set_status(s, args.id, status)
            _say(args, d.model_dump(mode="json"), f"#{d.id} {d.name} ({d.look}) is now {d.status}")
            _tell_agent(s)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            d = library.reject_picture(s, args.id, args.note, args.reason)
            _say(args, d.model_dump(mode="json"), f"#{d.id} {d.name} ({d.look}) is now {d.status}")
            _tell_agent(s)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    return 0


def _why(event: library.DecisionOut) -> str:
    words = " ".join(filter(None, (event.reason and f"[{event.reason}]", event.note))) or "(no note)"
    return words if event.told is None else f"{words} (strata-agent: {event.told})"


def cmd_decisions(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            events = library.decisions(s, args.id)
    except KeyError as e:
        sys.exit(str(e.args[0]))
    if args.json:
        print(json.dumps([event.model_dump(mode="json") for event in events], indent=1))
        return 0
    if not events:
        print("  (no recorded decisions)")
    for event in events:
        print(f"  {event.created.isoformat()} {event.status:<10} {event.actor}: {_why(event)}")
    return 0


def cmd_materials(args: argparse.Namespace) -> int:
    """Load, list, approve and reject material looks."""
    try:
        with db.session() as s:
            if args.action == "load":
                added = materials.load(s, Path(args.target[0]) if args.target else materials.SEED)
                print(f"{len(added)} added as candidates.")
            elif args.action == "list":
                statuses: tuple[materials.Status, ...] = ("approved", "candidate", "rejected")
                for status in statuses:
                    for o in materials.listed(s, status):
                        print(o.id, o.name, o.family, o.colour, o.status, sep="\t")
            elif args.action == "bake":
                return _bake(s, [int(t) for t in args.target], tuple(args.size or textures.AHEAD))
            elif args.action == "prebake":
                count = materials.prebake_swatches(s, prepare=ahead.painted, report=lambda msg: print(msg, flush=True))
                print(f"{count} material swatches prebaked.")
            else:
                ids = [o.id for o in materials.listed(s, "candidate")] if args.target == ["all"] else args.target
                status: materials.Status = "approved" if args.action == "approve" else "rejected"
                for look_id in ids:
                    materials.set_status(s, int(look_id), status)
                print(f"{len(ids)} {status}.")
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    return 0


def _bake(s: "Session", ids: list[int], sizes: tuple[int, ...]) -> int:
    """Bake ahead the models named, or else every approved one with parts, in every textured look."""
    query = select(Model).where(Model.id.in_(ids) if ids else Model.status == "approved").order_by(Model.id)
    models: list[tuple[Model, bytes]] = []
    for m in s.scalars(query):
        if colours.parts_of(m):
            models.append((m, Path(solid.web_glb_path(m.sha256, None)).read_bytes()))
    failed = materials.bake_ahead(s, models, sizes, lambda said: print(said, flush=True))
    print(f"{len(models)} models looked at, {len(failed)} bakes refused.")
    return 1 if failed else 0


def cmd_parts(args: argparse.Namespace) -> int:
    """Show an asset's recolourable parts, or set them from a JSON file (a list; an empty one clears them)."""
    try:
        with db.session() as s:
            if args.file:
                declared = json.loads(Path(args.file).read_text(encoding="utf-8"))
                found = colours.set_parts(s, args.id, [Part.model_validate(p) for p in declared])
            else:
                found = colours.parts_of(s.get_one(Asset, args.id))
    except NoResultFound:
        sys.exit(f"There is no asset {args.id}.")
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    print(json.dumps([p.model_dump(mode="json", exclude_defaults=True) for p in found], indent=1))
    return 0


def cmd_regions(args: argparse.Namespace) -> int:
    """Show a picture's normalised 0..1 regions, replace them from a JSON file, or clear them."""
    if args.file and args.clear:
        sys.exit("Pass either a JSON file or --clear, not both.")
    try:
        with db.session() as s:
            if args.clear:
                found = concepts.set_regions(s, args.id, [])
            elif args.file:
                declared = json.loads(Path(args.file).read_text(encoding="utf-8"))
                if not isinstance(declared, list):
                    raise ValueError("Regions file must contain a JSON list.")
                found = concepts.set_regions(
                    s, args.id, [specs.PictureRegion.model_validate(r) for r in cast("list[Any]", declared)]
                )
            else:
                pic = s.get(Picture, args.id)
                if pic is None:
                    raise KeyError(f"There is no picture {args.id}.")
                found = specs.parse_regions(pic.regions) or []
    except (KeyError, ValueError, OSError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    print(json.dumps([r.model_dump(mode="json", exclude_none=True) for r in found], indent=1))
    return 0


def cmd_parts_propose(args: argparse.Namespace) -> int:
    """Propose a recolourable body for each approved picture without parts; nothing changes without `--apply`."""
    client = TaxonomyClient(app="strata-etch")
    with db.session() as s:
        found = propose.propose(s, client.colouring, args.concept or None)
        if args.sheet:
            Path(args.sheet).write_text(propose.sheet(found), encoding="utf-8")
        only = None
        if args.only:
            only = {int(word) for word in Path(args.only).read_text(encoding="utf-8").split()}
        done = propose.apply(s, found, set(args.leave), only) if args.apply else []
    for p in found:
        print(f"{p.asset_id:>6}  {p.name:<30} {'body' if p.part else '-':<4} {p.why}")
    offered = sum(p.part is not None for p in found)
    print(f"{offered} of {len(found)} pictures have a part to offer; {len(done)} declared.")
    return 0


def cmd_elements(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            drawing = animation.drawing_of(s, args.id)
        found = tags.elements(drawing)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    if args.sheet:
        Path(args.sheet).write_bytes(render_svg_to_png(tags.sheet(drawing), font_files=library.FONTS))
    print(found.model_dump_json())
    return 0


def cmd_auto_approve(args: argparse.Namespace) -> int:
    """Approve what waits for review and passes the automatic checks; the rest stays for a person."""
    with db.session() as s:
        passed = autoapprove.sweep(s, apply=not args.dry_run, semantic=bool(args.semantic))
    for p in passed:
        print(f"{p.kind} {p.id}: {p.why}")
    print(f"{len(passed)} {'would be approved' if args.dry_run else 'approved'}")
    return 0


def cmd_tags(args: argparse.Namespace) -> int:
    """List a picture's tags, propose a set from a file, or approve, reject or preview one set."""
    try:
        with db.session() as s:
            if args.action == "add":
                ask = tags.TagsIn(
                    tags=tags.Tags.model_validate_json(Path(args.target).read_bytes()), source=args.source
                )
                saved = tags.propose(s, args.picture, ask)
                autoapprove.moving_parts(s, only=saved.id)
                print(tags.get(s, saved.id).model_dump_json(indent=1))
            elif args.action == "list":
                found = tags.every(s, args.picture)
                print(json.dumps([t.model_dump(mode="json", exclude_defaults=True) for t in found], indent=1))
            elif args.action == "svg":
                Path(args.output).write_text(tags.preview(s, int(args.target)), encoding="utf-8")
            else:
                status = "approved" if args.action == "approve" else "rejected"
                print(tags.set_status(s, int(args.target), status).model_dump_json(indent=1))
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    return 0


def cmd_rig(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            rig = animation.set_rig(s, args.id, animation.Rig.model_validate_json(Path(args.file).read_bytes()))
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    print(rig.model_dump_json(indent=1))
    return 0


def cmd_physics(args: argparse.Namespace) -> int:
    """Show how an asset behaves, or set it from a JSON file."""
    try:
        with db.session() as s:
            if args.file:
                body = animation.PhysicsBody.model_validate_json(Path(args.file).read_bytes())
                found = animation.set_physics(s, args.id, body)
            else:
                found = animation.physics_of(s, args.id)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]))
    print(found.model_dump_json(indent=1))
    return 0


def cmd_animate(args: argparse.Namespace) -> int:
    try:
        scene = animation.Scene.model_validate_json(Path(args.scene).read_bytes()) if args.scene else animation.Scene()
        with db.session() as s:
            made = animation.create(s, animation.AnimationIn(picture_id=args.id, name=args.name, scene=scene))
            if args.out:
                Path(args.out).write_text(animation.svg(s, made.id), encoding="utf-8")
    except (KeyError, ValueError, RuntimeError) as e:
        sys.exit(str(e.args[0]))
    hits = len(made.motion.impacts)
    print(f"animation #{made.id}: {made.name!r}, {made.motion.duration} s, {hits} impacts, {made.status}")
    return 0


def cmd_impact_sound(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            made = animation_media.generate(s, args.id, args.prompt, args.seed)
    except (KeyError, ValueError, RuntimeError, Unavailable) as e:
        sys.exit(str(e.args[0]))
    print(f"sound #{made.id}: {made.source}")
    return 0


def cmd_animation(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            if args.action == "svg":
                drawn = animation.svg(s, args.id)
                if args.out:
                    Path(args.out).write_text(drawn, encoding="utf-8")
                else:
                    print(drawn)
                return 0
            if args.action == "mp4":
                if not args.out:
                    sys.exit("Say where to write the video: -o FILE.mp4")
                shutil.copy(animation_media.video(s, args.id), args.out)
                return 0
            done = animation.set_status(s, args.id, "approved" if args.action == "approve" else "rejected")
    except (KeyError, ValueError, RuntimeError) as e:
        sys.exit(str(e.args[0]))
    print(f"animation #{done.id}: {done.status}")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    return _set_status(args, "approved")


def cmd_unapprove(args: argparse.Namespace) -> int:
    return _set_status(args, "candidate")


def cmd_request(args: argparse.Namespace) -> int:
    spec: specs.PictureSpec | None = None
    if args.spec:
        try:
            spec = specs.PictureSpec.model_validate_json(Path(args.spec).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            sys.exit(f"Cannot read spec {args.spec}: {e}")
    try:
        with db.session() as s:
            r = asks.create(s, args.name, args.look, args.note, spec=spec)
    except ValueError as e:
        sys.exit(str(e))
    _say(
        args,
        r.model_dump(mode="json"),
        f"request #{r.id} for {r.name!r}: {r.state}" + (f" by picture #{r.picture_id}" if r.picture_id else ""),
    )
    return 0


def _say_job(args: argparse.Namespace, j: drawing.JobOut) -> None:
    extra = f" ({j.failure})" if j.failure else f" as picture #{j.picture_id}" if j.picture_id else ""
    _say(
        args,
        j.model_dump(mode="json"),
        f"drawing #{j.id}: {j.name!r} in {j.look}, spec v{j.spec_version}: {j.status}{extra}",
    )


def cmd_draw(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            _say_job(
                args,
                drawing.submit(
                    s,
                    args.name,
                    look=args.look,
                    spec_version=args.spec_version,
                    author=args.author,
                    max_cost=args.max_cost,
                ),
            )
    except drawing.DrawingError as e:
        sys.exit(str(e))
    return 0


def cmd_jobs(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            if args.refresh:
                try:
                    failed: drawing.DrawingError | None = None
                    for job_id in drawing.under_way(s):
                        try:
                            drawing.refresh(s, job_id)
                        except drawing.DrawingError as e:  # one that cannot be read does not hold up the others
                            failed = failed or e
                    if failed:
                        raise failed
                finally:
                    _tell_agent(s)  # a drawing that cannot be read is no reason to hold back what waits on others
            rows = drawing.jobs(s)
    except drawing.DrawingError as e:
        sys.exit(str(e))
    if args.json:
        print(json.dumps([r.model_dump(mode="json") for r in rows], indent=1))
    for r in rows if not args.json else []:
        _say_job(args, r)
    return 0


def cmd_cancel(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            _say_job(args, drawing.cancel(s, args.job))
    except (drawing.DrawingError, KeyError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    try:
        with db.session() as s:
            m = library.manifest(s, args.look)
    except KeyError as e:
        sys.exit(str(e.args[0]))
    _say(
        args,
        m.model_dump(mode="json"),
        f"manifest {m.manifest_hash} ({m.look}): {len(m.items)} approved picture(s)",
    )
    return 0


def cmd_requests(args: argparse.Namespace) -> int:
    with db.session() as s:
        page = asks.page(s, None, args.limit)
    if args.json:
        print(json.dumps(page.model_dump(mode="json"), indent=1))
        return 0
    for r in page.items:
        print(f"  #{r.id:<5} {r.name:24} {r.state:10} {r.audience or '':7} {r.note}")
    if not page.items:
        print("  (no requests yet: ./etch request cat)")
    return 0


def cmd_describe(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            r = describe.build(s, everything=args.all, limit=args.limit)
        except models.Unavailable as e:
            sys.exit(f"strata-models is not reachable ({e}); start it or set STRATA_MODELS_URL.")
    _say(
        args,
        r.model_dump(mode="json"),
        f"{r.described} concepts described, {r.skipped} skipped (no usable answer), {r.remaining} still without one",
    )
    return 0


def cmd_seen(args: argparse.Namespace) -> int:
    with db.session() as s:
        if args.list:
            rows = seen.named(s)
            _say(args, rows, "\n".join(f"{i}\t{name}\t{', '.join(things)}" for i, name, things in rows))
            return 0
        if args.unknown:
            gaps = seen.unknown(s)
            _say(args, gaps, "\n".join(f"{i}\t{name}" for i, name in gaps))
            return 0
        try:
            r = seen.build(s, limit=args.limit, model=args.model, every=args.every)
        except models.Unavailable as e:
            sys.exit(f"strata-models is not reachable ({e}); start it or set STRATA_MODELS_URL.")
    _say(
        args,
        r.model_dump(mode="json"),
        f"{r.looked} pictures looked at, {r.skipped} skipped (no usable answer), {r.remaining} still to look at; "
        f"{r.unknown} left alone, as strata-taxonomy has no meaning to say whether they are for a noun (--unknown)",
    )
    return 0


def cmd_spec_prompt(args: argparse.Namespace) -> int:
    print(specwriter.prompt(args.kind))
    return 0


def cmd_spec_write(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            rec = specwriter.write(s, args.name, kind=args.kind, note=args.note or "")
        except specwriter.SpecWriteError as e:
            sys.exit(str(e))
        except models.Unavailable as e:
            sys.exit(f"strata-models is not reachable ({e}); start it or set STRATA_MODELS_URL.")
        out = {"name": args.name, "version": rec.version, "prompt_version": rec.prompt_version}
    _say(args, out, f"spec v{out['version']} written for {args.name!r} ({out['prompt_version']})")
    return 0


def cmd_check(args: argparse.Namespace) -> int:

    with db.session() as s:
        try:
            built = picmatch.build(s)
            ids = args.picture or list(
                s.scalars(select(Picture.id).where(Picture.status == "candidate").order_by(Picture.id))
            )
            rows: list[picmatch.CheckOut] = []
            for i in ids:
                picmatch.check(s, i)
                rows.append(picmatch.out(s, i))
        except models.Unavailable as e:
            sys.exit(f"strata-models is not reachable ({e}); start it or set STRATA_MODELS_URL.")
        except (KeyError, ValueError) as e:
            sys.exit(str(e.args[0]))
    lines = [f"embedded {built.pictures} pictures and {built.concepts} concept texts"]
    for r in rows:
        lines.append(
            f"#{r.picture_id}: {r.verdict}; best {r.best_concept} {r.best_score}; own {r.own_score} (rank {r.own_rank}); "
            f"nearest own picture #{r.nearest_picture_id} {r.nearest_similarity}"
        )
    _say(args, [r.model_dump(mode="json") for r in rows], "\n".join(lines))
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            found = embeddings.match(s, args.name, args.limit)
        except ValueError as e:
            sys.exit(str(e))
        except Unavailable as e:
            sys.exit(f"Matching by meaning is not available ({e}); start strata-taxonomy and strata-models.")
    if args.json:
        print(json.dumps([m.model_dump(mode="json") for m in found], indent=1))
        return 0
    for m in found:
        pic = f"picture #{m.picture_id}" if m.picture_id else "no approved picture"
        print(
            f"  {'  -  ' if m.distance is None else format(m.distance, '.3f')} {'close' if m.close else '     '} {m.name:24} {m.category:12} {pic}"
        )
    return 0


def _fact(value: object) -> str:
    return " / ".join(cast("list[str]", value)) if isinstance(value, list) else str(value)


def _say_concept(args: argparse.Namespace, c: concepts.ConceptDetail) -> int:
    lines = [f"{c.name}" + (f" (also {', '.join(c.also)})" if c.also else "")]
    for p in c.pictures:
        marks = " ".join([*(f"[{t}]" for t in p.picture_tags), *(["preferred"] if p.preferred else [])])
        shown = (
            ", ".join(f"{k} {_fact(v)}" for k, v in p.shows.model_dump(exclude_none=True).items()) if p.shows else ""
        )
        lines.append(f"  #{p.id} {p.look} {p.status} {marks}".rstrip() + (f" (shows: {shown})" if shown else ""))
    _say(args, c.model_dump(mode="json"), "\n".join(lines))
    return 0


def cmd_concept(args: argparse.Namespace) -> int:
    """`concepts show`, `concepts merge`, `prefer` and `tag`: each answers with the concept as it now is."""
    try:
        with db.session() as s:
            if args.change == "merge":
                out = concepts.merge(s, args.keep, args.other, args.tag)
            elif args.change == "rename":
                out = concepts.rename(s, args.name, args.new, args.tag)
            elif args.change == "prefer":
                out = concepts.prefer(s, args.id)
            elif args.change == "tag":
                out = concepts.set_tags(s, args.id, args.tags)
            elif args.change == "shows":
                facts = {k: getattr(args, k) for k in specs.Shows.model_fields}
                out = concepts.set_shows(s, args.id, specs.Shows.model_validate(facts))
            else:
                c = assets.resolve_concept(s, args.name)
                if c is None:
                    raise KeyError(f"There is no concept called {args.name!r}.")
                out = concepts.detail(s, c.id)
    except (KeyError, ValueError) as e:
        sys.exit(str(e.args[0]) if isinstance(e, KeyError) else str(e))
    return _say_concept(args, out)


def cmd_taxonomy_missing(args: argparse.Namespace) -> int:
    try:
        wanted = TaxonomyClient(app="strata-etch").word_list(args.list)
        with db.session() as s:
            r = taxonomy.missing(s, wanted, group=args.group, level=args.level)
    except (ValueError, Rejected, Unavailable) as e:
        sys.exit(str(e))
    groups: dict[str, list[str]] = {}
    for m in r.missing:
        groups.setdefault(m.group or "other", []).append(m.word)
    lines = [f"{len(r.missing)} of the {r.wanted} on {r.word_list} have no approved picture."]
    lines += [f"  {g} ({len(words)}): {', '.join(words)}" for g, words in groups.items()]
    _say(args, r.model_dump(mode="json"), "\n".join(lines))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="etch")
    sub = p.add_subparsers(dest="cmd", required=True)
    shared.add_doctor(
        sub, "etch", __version__, ("fastapi", "uvicorn", "pydantic", "sqlalchemy", "strata_python", "resvg_py")
    )

    imp = sub.add_parser("import", help="add pictures from another app to the library")
    imp_sub = imp.add_subparsers(dest="source", required=True)
    fl = imp_sub.add_parser("flashtap", help="flashtap's picture catalogue (noto and lucide icons)")
    fl.add_argument("catalogue", help="flashtap's src/flashtap/pictures/catalogue.json")
    fl.add_argument("--noto", help="@iconify-json/noto's icons.json, or its folder")
    fl.add_argument("--lucide", help="@iconify-json/lucide's icons.json, or its folder")
    fl.add_argument("--json", action="store_true")
    fl.set_defaults(fn=cmd_import)
    ic = imp_sub.add_parser("icons", help="standalone concept icons / seed SVG JSON list")
    ic.add_argument(
        "file", help="JSON list of {name, ref, plural?, category?, tags?, heading?, subject_group?, aliases?, svg?}"
    )
    ic.add_argument("--noto", help="@iconify-json/noto's icons.json, or its folder")
    ic.add_argument("--lucide", help="@iconify-json/lucide's icons.json, or its folder")
    ic.add_argument("--look", help="look for local seed SVGs (default: the default_look setting)")
    ic.add_argument(
        "--for-review", action="store_true", help="add every new picture as a candidate for a person to approve"
    )
    ic.add_argument("--json", action="store_true")
    ic.set_defaults(fn=cmd_import_icons)
    bf = imp_sub.add_parser(
        "briefs", help="diagram briefs (a file or folder of DiagramBrief JSON) as diagram concepts with their specs"
    )
    bf.add_argument("source", help="a brief JSON file, or a folder of them (strata-agent's docs/diagram-briefs/corpus)")
    bf.add_argument("--json", action="store_true")
    bf.set_defaults(fn=cmd_import_briefs)
    im = imp_sub.add_parser("maps", help="declarative region-backed maps (defaults to bundled seeds/maps.json)")
    im.add_argument("file", nargs="?", help="JSON map seed file (default: bundled src/etch/seeds/maps.json)")
    im.add_argument("--look", help="target look (default: the default_look setting)")
    im.add_argument("--json", action="store_true")
    im.set_defaults(fn=cmd_import_maps)

    lk = sub.add_parser("look", help="looks of Etch's own (pictures drawn here, not imported)")
    lk_sub = lk.add_subparsers(dest="action", required=True)
    la = lk_sub.add_parser("add", help="make a look")
    la.add_argument("name", help="the short word a request and a URL use, e.g. etch")
    la.add_argument("--title", required=True, help="what a person reads, e.g. 'Etch flat colour'")
    la.add_argument("--licence", default="", help="licence of the pictures (default: none stated)")
    la.add_argument("--attribution", default="")
    la.add_argument("--json", action="store_true")
    la.set_defaults(fn=cmd_look_add)

    fg = imp_sub.add_parser("flags", help="official country flags from Wikimedia Commons, filed to approve")
    fg.add_argument(
        "--country", action="append", default=[], help="only this country (repeatable); default: UN members"
    )
    fg.add_argument("--observers", action="store_true", help="the two UN observers too")
    fg.add_argument("--all", action="store_true", help="every country and territory that has a flag")
    fg.add_argument("--json", action="store_true")
    fg.set_defaults(fn=cmd_import_flags)

    fl_ = sub.add_parser("flag", help="a country's approved flag, by name or ISO code")
    fl_.add_argument("country", nargs="+")
    fl_.add_argument("-o", "--output", help="write it here (.svg, or .png)")
    fl_.add_argument("--width", type=int, default=600, help="PNG width in pixels")
    fl_.add_argument("--json", action="store_true")
    fl_.set_defaults(fn=cmd_flag)

    ex = sub.add_parser("export", help="export assets from the library")
    ex_sub = ex.add_subparsers(dest="kind", required=True)
    em_ex = ex_sub.add_parser("maps", help="export approved region-backed maps as a declarative JSON seed file")
    em_ex.add_argument("-o", "--output", help="write JSON to this path instead of stdout")
    em_ex.add_argument("--look", help="source look (default: the default_look setting)")
    em_ex.add_argument(
        "--svg-dir", help="write standalone SVG masters into this folder and reference them via svg_file"
    )
    em_ex.add_argument("--json", action="store_true")
    em_ex.set_defaults(fn=cmd_export_maps)

    mp = sub.add_parser("map", help='draw a map or globe from real geography: words ("map of Europe"), or options')
    mp.add_argument("words", nargs="*", help="the map in words; without them the options below say it")
    mp.add_argument("--area", default="world", help="world, a continent, uk, or countries joined by commas")
    mp.add_argument("--globe", action="store_true")
    mp.add_argument("--continents", action="store_true", help="each region a continent")
    mp.add_argument("--countries", action="store_true", help="label countries")
    mp.add_argument("--seas", action="store_true", help="label seas and oceans")
    mp.add_argument("--capitals", action="store_true", help="label capital cities")
    mp.add_argument("--cities", type=int, default=0, help="label this many of the largest cities")
    mp.add_argument("--highlight", action="append", default=[], help="colour this country (repeatable)")
    mp.add_argument("--label-order", choices=["size", "importance"], default="size", help="which labels win for room")
    mp.add_argument("--label-size", type=int, help="text height in pixels, 8 to 64")
    mp.add_argument("--label-spacing", choices=["tight", "normal", "roomy"], default="normal")
    mp.add_argument("--max-labels", type=int)
    mp.add_argument("--look", help="child-vivid (default) or educational")
    mp.add_argument("--save", action="store_true", help="file it in the library as a candidate")
    mp.add_argument("-o", "--output", help="write the SVG here")
    mp.add_argument("--json", action="store_true")
    mp.set_defaults(fn=cmd_map)

    dr = sub.add_parser("drawn", help='draw from code: "clock showing half past three", "3 by 4 array", "50p coin"')
    dr.add_argument("words", nargs="*")
    dr.add_argument("--look", choices=list(coded.LOOKS))
    dr.add_argument("--save", action="store_true", help="file it in the library as a candidate")
    dr.add_argument("--switch", action="store_true", help="draw every library concept whose name is a drawing")
    dr.add_argument("--approve", action="store_true", help="with --switch: also approve each and make it preferred")
    dr.add_argument("-o", "--output", help="write the SVG here")
    dr.add_argument("--json", action="store_true")
    dr.set_defaults(fn=cmd_drawn)

    se = sub.add_parser("search", help="find pictures by name, plural, category or tag")
    se.add_argument("words", nargs="*")
    se.add_argument("--status", choices=list(library.STATUSES))
    se.add_argument("--look")
    se.add_argument("--limit", type=int, default=40)
    se.add_argument("--json", action="store_true")
    se.set_defaults(fn=cmd_search)

    for name, fn, help_ in (
        ("approve", cmd_approve, "approve a picture"),
        ("unapprove", cmd_unapprove, "make an approved picture a candidate again"),
    ):
        c = sub.add_parser(name, help=help_)
        c.add_argument("id", type=int)
        c.add_argument("--json", action="store_true")
        c.set_defaults(fn=fn)

    rp = sub.add_parser("reject", help="reject a candidate, preserving any currently approved picture")
    rp.add_argument("id", type=int)
    rp.add_argument(
        "--reason", choices=[r for r in get_args(verdicts.Reason) if r], default="", help="quick reason for rejection"
    )
    rp.add_argument("--note", default="", help="the same in your own words (up to 500 characters)")
    rp.add_argument("--json", action="store_true")
    rp.set_defaults(fn=cmd_reject)

    hd = sub.add_parser("decisions", help="show a picture's review audit history")
    hd.add_argument("id", type=int)
    hd.add_argument("--json", action="store_true")
    hd.set_defaults(fn=cmd_decisions)

    pa = sub.add_parser("parts", help="show or set what can be recoloured in a picture or model")
    pa.add_argument("id", type=int)
    pa.add_argument("file", nargs="?", help="JSON list of parts (strata_python.colours.Part)")
    pa.set_defaults(fn=cmd_parts)
    mt = sub.add_parser("materials", help="the looks a model's part can be asked for in")
    mt.add_argument("action", choices=("list", "load", "approve", "reject", "bake", "prebake"))
    mt.add_argument(
        "--size", type=int, action="append", choices=textures.SIZES, help="bake: repeatable (default: 128 256 512)"
    )
    mt.add_argument(
        "target",
        nargs="*",
        help="load: a JSON file (default: the seed); approve, reject: look ids, or all; bake: model ids",
    )
    mt.set_defaults(fn=cmd_materials)
    rn = sub.add_parser("regions", help="show or set normalised 0..1 regions/anchors on a picture")
    rn.add_argument("id", type=int)
    rn.add_argument("file", nargs="?", help="JSON list of PictureRegion objects")
    rn.add_argument("--clear", action="store_true", help="remove all regions from the picture")
    rn.set_defaults(fn=cmd_regions)
    pp = sub.add_parser("propose-parts", help="propose what can be recoloured, by rule, for a person to look over")
    pp.add_argument("--concept", type=int, action="append", help="a strata-taxonomy id; repeatable (default: all)")
    pp.add_argument("--sheet", help="write an HTML page showing each proposal in colour")
    pp.add_argument("--apply", action="store_true", help="declare the proposed parts")
    pp.add_argument("--leave", type=int, action="append", default=[], help="an asset id not to declare; repeatable")
    pp.add_argument("--only", help="a file of asset ids: declare no others")
    pp.set_defaults(fn=cmd_parts_propose)

    el = sub.add_parser("elements", help="number a drawing's elements, for tagging what moves")
    el.add_argument("id", type=int)
    el.add_argument("--sheet", help="also write a PNG picking out each element")
    el.set_defaults(fn=cmd_elements)
    aa = sub.add_parser("auto-approve", help="approve what passes the automatic checks")
    aa.add_argument("--dry-run", action="store_true", help="only say what would be approved")
    aa.add_argument("--semantic", action="store_true", help="also verify waiting 3D models via strata-models VLM")
    aa.set_defaults(fn=cmd_auto_approve)
    tg = sub.add_parser("tags", help="which elements of a drawing move, and how")
    tg.add_argument("action", choices=("list", "add", "approve", "reject", "svg"))
    tg.add_argument("target", nargs="?", default="", help="add: the tags' JSON file; approve, reject, svg: the tags id")
    tg.add_argument("--picture", type=int, help="list and add: the picture")
    tg.add_argument("--source", default="person", help="add: who says so")
    tg.add_argument("-o", "--output", default="tags.svg", help="svg: where to write")
    tg.set_defaults(fn=cmd_tags)
    rg = sub.add_parser("rig", help="say where the moving body is in a picture's drawing")
    rg.add_argument("id", type=int)
    rg.add_argument("file", help="JSON: {x, y, radius, fixed?} (etch.animation.Rig)")
    rg.set_defaults(fn=cmd_rig)

    ph = sub.add_parser("physics", help="show or set how an asset behaves when it moves")
    ph.add_argument("id", type=int)
    ph.add_argument("file", nargs="?", help="JSON (etch.animation.PhysicsBody)")
    ph.set_defaults(fn=cmd_physics)

    an = sub.add_parser("animate", help="bake a rigged picture moving in a scene, to approve")
    an.add_argument("id", type=int)
    an.add_argument("name")
    an.add_argument("--scene", help="JSON (etch.animation.Scene); the default is a throw from the left")
    an.add_argument("-o", "--out", help="also write the moving SVG here")
    an.set_defaults(fn=cmd_animate)

    so = sub.add_parser("impact-sound", help="generate the sound an asset's thing makes when it hits something")
    so.add_argument("id", type=int)
    so.add_argument("prompt")
    so.add_argument("--seed", type=int, default=1)
    so.set_defaults(fn=cmd_impact_sound)

    av = sub.add_parser("animation", help="approve or reject an animation, or write its SVG or MP4")
    av.add_argument("id", type=int)
    av.add_argument("action", choices=("approve", "reject", "svg", "mp4"))
    av.add_argument("-o", "--out", help="where to write the SVG or MP4")
    av.set_defaults(fn=cmd_animation)

    rq = sub.add_parser("request", help="ask for a picture")
    rq.add_argument("name")
    rq.add_argument("--look", help="the look it should be in (default: the default_look setting)")
    rq.add_argument("--note", default="")
    rq.add_argument("--spec", help="optional JSON file holding a PictureSpec")
    rq.add_argument("--json", action="store_true")
    rq.set_defaults(fn=cmd_request)
    dr = sub.add_parser("draw", help="ask strata-agent to draw a concept from its latest spec (a free-model candidate)")
    dr.add_argument("name")
    dr.add_argument(
        "--look",
        help="the look to draw and record it in (default: child-vivid for a picture or a simple diagram, else educational)",
    )
    dr.add_argument("--spec-version", type=int, help="draw this spec version instead of the latest")
    dr.add_argument(
        "--author",
        help="author model for this drawing (default: the author_model setting); a paid one also needs --max-cost, else the run fails once it costs anything",
    )
    dr.add_argument(
        "--max-cost",
        type=float,
        default=0,
        help="most this drawing may cost in dollars, up to 1 (default 0: free models only)",
    )
    dr.add_argument("--json", action="store_true")
    dr.set_defaults(fn=cmd_draw)

    jb = sub.add_parser("jobs", help="list drawings, newest first")
    jb.add_argument(
        "--refresh", action="store_true", help="ask strata-agent about the ones under way and keep finished ones"
    )
    jb.add_argument("--json", action="store_true")
    jb.set_defaults(fn=cmd_jobs)

    ca = sub.add_parser("cancel", help="stop a drawing that is under way")
    ca.add_argument("job", type=int)
    ca.add_argument("--json", action="store_true")
    ca.set_defaults(fn=cmd_cancel)

    rl = sub.add_parser("requests", help="list requests, newest first, with their answers")
    rl.add_argument("--limit", type=int, default=20)
    rl.add_argument("--json", action="store_true")
    rl.set_defaults(fn=cmd_requests)
    mn = sub.add_parser("manifest", help="content-addressed manifest of approved pictures for a look")
    mn.add_argument("--look", help="look name (default: the default_look setting)")
    mn.add_argument("--json", action="store_true")
    mn.set_defaults(fn=cmd_manifest)

    ck = sub.add_parser(
        "check", help="match pictures against the library: which concept each looks like (default: every candidate)"
    )
    ck.add_argument("picture", nargs="*", type=int, help="picture ids (default: all candidates)")
    ck.add_argument("--json", action="store_true")
    ck.set_defaults(fn=cmd_check)
    ds = sub.add_parser("describe", help="write a one-line description of each concept, for matching names by meaning")
    ds.add_argument("--all", action="store_true", help="describe every concept again")
    ds.add_argument("--limit", type=int, help="at most this many concepts now")
    ds.add_argument("--json", action="store_true")
    ds.set_defaults(fn=cmd_describe)
    se = sub.add_parser("seen", help="have a vision model name what is in each picture that is not for a noun")
    se.add_argument("--limit", type=int, help="at most this many pictures now")
    se.add_argument("--list", action="store_true", help="print what is recorded instead: id, name, what is seen")
    se.add_argument("--unknown", action="store_true", help="print the pictures whose word has no meaning instead")
    se.add_argument("--every", action="store_true", help="look at nouns' pictures too")
    se.add_argument("--json", action="store_true")
    se.add_argument("--model", default=seen.MODEL, help=f"another strata-models vision model (default {seen.MODEL})")
    se.set_defaults(fn=cmd_seen)
    sp = sub.add_parser(
        "spec-prompt", help="print the spec-writing prompt for a kind, for a person or subagent to follow"
    )
    sp.add_argument("kind", choices=specwriter.KINDS)
    sp.set_defaults(fn=cmd_spec_prompt)
    sw = sub.add_parser(
        "spec-write", help="have the free group write a spec for a concept by that prompt (next version)"
    )
    sw.add_argument("name")
    sw.add_argument("--kind", choices=specwriter.KINDS, help="prompt kind (default: from the name)")
    sw.add_argument("--note", help="anything the writer should know: what it is for, what must be told apart")
    sw.add_argument("--json", action="store_true")
    sw.set_defaults(fn=cmd_spec_write)
    mt = sub.add_parser("match", help="the concepts nearest a name in meaning, with their distance")
    mt.add_argument("name")
    mt.add_argument("--limit", type=int, default=5)
    mt.add_argument("--json", action="store_true")
    mt.set_defaults(fn=cmd_match)

    cc = sub.add_parser("concepts", help="a concept with its pictures, and joining two that are one thing")
    cc_sub = cc.add_subparsers(dest="action", required=True)
    cs = cc_sub.add_parser("show", help="a concept with every picture it has")
    cs.add_argument("name")
    cs.set_defaults(change="show")
    cm = cc_sub.add_parser("merge", help="move OTHER's pictures, specs and names to KEEP, and remove OTHER")
    cm.add_argument("keep")
    cm.add_argument("other")
    cm.add_argument("--tag", default="", help="tag the moved pictures (two views of one thing: cat, cat face)")
    cm.set_defaults(change="merge")
    cr = cc_sub.add_parser("rename", help="give a concept a new name; the old one keeps working")
    cr.add_argument("name")
    cr.add_argument("new")
    cr.add_argument("--tag", default="", help="the tag of the pictures the old name meant")
    cr.set_defaults(change="rename")
    pf = sub.add_parser("prefer", help="make an approved picture its concept's preferred one")
    pf.add_argument("id", type=int)
    pf.set_defaults(change="prefer")
    tg = sub.add_parser("tag", help="set the tags that tell a picture from its concept's others (none clears them)")
    tg.add_argument("id", type=int)
    tg.add_argument("tags", nargs="*")
    tg.set_defaults(change="tag")
    sh = sub.add_parser("shows", help="record what can be seen in a picture (no fact clears the record)")
    sh.add_argument("id", type=int)
    sh.add_argument("--colour", choices=get_args(Colour), help="the one colour it would be called")
    sh.add_argument("--state", choices=get_args(State))
    sh.add_argument("--part", help="the broken part of a broken thing: leg")
    sh.add_argument("--doing", help="what a person or animal is doing: sitting")
    sh.add_argument("--thing", dest="things", action="append", help="a name it could be given, once for each: dog")
    sh.set_defaults(change="shows")
    for changer in (cs, cm, cr, pf, tg, sh):
        changer.add_argument("--json", action="store_true")
        changer.set_defaults(fn=cmd_concept)

    tx = sub.add_parser("taxonomy", help="what the shared lists of words say")
    tx_sub = tx.add_subparsers(dest="action", required=True)
    tn = tx_sub.add_parser("missing", help="what strata-taxonomy says a picture library should show, and this does not")
    tn.add_argument("--list", default=taxonomy.KEY_CONCEPTS, help="one of its lists (default: %(default)s)")
    tn.add_argument("--group", default="", help="only one group, such as body or home")
    tn.add_argument(
        "--level", type=int, default=0, choices=(1, 2, 3), help="only words this common: 1 is the commonest"
    )
    tn.add_argument("--json", action="store_true")
    tn.set_defaults(fn=cmd_taxonomy_missing)

    def cmd_shows_check(args: argparse.Namespace) -> int:
        with db.session() as s:
            issues = colours.check_shows(s)
        if args.json:
            print(json.dumps({"issues": issues, "count": len(issues)}, indent=2))
        elif not issues:
            print("All recorded picture shows facts match strata-taxonomy colours and scene states.")
        else:
            for item in issues:
                print(f"picture {item['picture_id']} ({item['concept']}): {item['issue']}")
        return 1 if args.strict and issues else 0

    sc = sub.add_parser("shows-check", help="validate picture shows colours against strata-taxonomy and scene states")
    sc.add_argument("--strict", action="store_true", help="exit 1 if any issue is found")
    sc.add_argument("--json", action="store_true")
    sc.set_defaults(fn=cmd_shows_check)

    add_sound_commands(sub)
    add_model_commands(sub)
    add_generate_commands(sub)
    shared.add_set(sub, settings.SETTINGS)
    shared.add_serve(sub, run_server, default_port=8376)
    shared.add_openapi(sub, create_app)
    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except (Unavailable, Rejected) as e:  # strata-taxonomy holds the names, so little can be done without it
        sys.exit(str(e))
