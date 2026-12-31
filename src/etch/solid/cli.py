"""`etch models ...`: the commands for 3D models, which were strata-threedee's.

etch models packs / import [PACK ...] [--folder DIR]        the packs, and bringing them in
etch models search [WORDS...] / get NAME [--variant V] [-o FILE]   find a model
etch models export NAME [--format md2|obj] -o FOLDER|ZIP    write it for Quake 2 or another tool
etch models sound add|list|remove                           the sounds a thing makes
etch models still NAME [--look L] -o FILE                   draw it
etch models missing [--group G]                             key things no approved model shows
etch models adopt [--from URL] [--files DIR] [--dry-run]     bring strata-threedee's library across"""

import argparse
import contextlib
import json
import os
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any, get_args

from strata_python.client import Rejected, Unavailable
from strata_python.clients import models as models_client
from strata_python.clients.taxonomy import TaxonomyClient
from strata_python.db.config import local_url, resolve_url
from strata_python.model3d import detail as levels
from strata_python.model3d import gltf
from strata_python.model3d import still as thumbs
from strata_python.model3d.export import FORMATS, Options
from strata_python.model3d.normalize import compress_textures, normalize_glb
from strata_python.model3d.quake2 import KINDS

from etch import db
from etch.solid import abo, adopt, export, health, importer, library, real, shrink, sounds, taxonomy


def cmd_packs(_args: argparse.Namespace) -> int:
    for slug, m in importer.packs().items():
        print(f"  {slug:20} {len(m.models):4} models  {m.licence:10} {m.title}, by {m.author}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    known = importer.packs(from_taxonomy=True)
    # With none named: every pack that can be fetched (one built here needs its build folder).
    chosen: list[str] = args.pack or [slug for slug, m in known.items() if m.repo]
    unknown = [slug for slug in chosen if slug not in known]
    if unknown:
        sys.exit(f"There is no pack {unknown[0]!r}; the packs are {', '.join(known)}.")
    if args.folder and len(chosen) != 1:
        sys.exit("--folder is one pack's checkout, so name the one pack to import.")
    skipped = 0
    with db.session() as s:
        for slug in chosen:
            m = known[slug]
            read = importer.from_folder(m, args.folder) if args.folder else importer.from_github(m)
            r = importer.load(s, slug, m, read)
            print(f"{slug}: {r.added} added, {r.replaced} replaced, {r.already_there} already there")
            for line in r.skipped:
                print(f"  skipped {line}", file=sys.stderr)
            skipped += len(r.skipped)
    return 1 if skipped else 0


def _count(text: str) -> int:
    if (n := int(text)) < 0:
        raise argparse.ArgumentTypeError("a count cannot be negative")
    return n


def cmd_import_abo(args: argparse.Namespace) -> int:
    folder = Path(args.data) if args.data else abo.cache()
    ids = abo.LOOKED_AT if args.looked_at else Path(args.ids) if args.ids else None
    named = abo.choices(ids) if ids else None
    every = abo.products(*abo.metadata(folder), named)
    listed = [p for p in every if named is None or p.item_id in named]
    known = {p.item_id for p in listed}
    found = abo.chosen(listed, things=args.thing or (), per_thing=args.per_thing, limit=args.limit)
    if named is not None and (missing := sorted(named.keys() - known)):
        print(f"Not found, or with nothing to say what they are: {', '.join(missing)}", file=sys.stderr)
    if args.dry_run:
        with db.peek() as s:
            there = abo.held(s) if s else {}
        new = [p for p in found if p.item_id not in there]
        for thing, n in Counter(p.thing for p in new).most_common():
            print(f"{thing}: {n}")
        print(f"{len(new)} products to bring in, {len(found) - len(new)} already there")
        return 0
    with db.session() as s:
        r = abo.load(s, found, abo.fetch(), approve=args.approve, again=args.mend)
    print(f"{abo.PACK}: {r.added} added, {r.replaced} replaced, {r.already_there} already there")
    if r.still_faulty:
        print(f"  still with a fault: {', '.join(r.still_faulty)}", file=sys.stderr)
    for line in r.skipped:
        print(f"  skipped {line}", file=sys.stderr)
    return 1 if r.skipped else 0


def cmd_adopt(args: argparse.Namespace) -> int:
    home = os.environ.get("THREEDEE_HOME") or os.path.join(os.path.expanduser("~"), ".threedee")
    # Where strata-threedee itself would look: its variable, the shared one, the shared Postgres, else its SQLite file.
    url = args.source or resolve_url("threedee", default=local_url(home, "threedee"))
    with db.session() as s:
        r = adopt.adopt(s, url, args.files or os.path.join(home, "models"), copy=not args.dry_run)
        if not args.dry_run:
            s.commit()
    said = "would be " if args.dry_run else ""
    print(
        f"{r.added} models {said}added, {r.updated} updated; {r.decisions} decisions, {r.sounds} sounds, {r.files} files"
    )
    for path in r.missing:
        print(f"  missing {path}", file=sys.stderr)
    return 1 if r.missing else 0


def cmd_seed_taxonomy(args: argparse.Namespace) -> int:
    client = TaxonomyClient(app="etch")
    try:
        r = real.seed_taxonomy_sizes(
            client,
            source=args.source,
            create_missing=args.create_missing,
            apply=args.apply,
        )
    except Unavailable as e:
        sys.exit(f"strata-taxonomy at {client.url()} is unavailable: {e}")
    except Rejected as e:
        sys.exit(f"strata-taxonomy at {client.url()} rejected sizes: {e}")
    verb = "seeded" if args.apply else "would seed"
    print(
        f"{verb} {r.seeded} world records ({r.matched} matched, {r.skipped_measured} measured kept, "
        f"{r.skipped_wildcards} wildcards skipped, {len(r.missing)} missing)"
    )
    return 0


def cmd_taxonomy_missing(args: argparse.Namespace) -> int:
    client = TaxonomyClient(app="etch")
    try:
        wanted = client.word_list(taxonomy.KEY_CONCEPTS)
    except (Unavailable, Rejected) as e:
        sys.exit(f"strata-taxonomy at {client.url()} did not give the list: {e}")
    with db.session() as s:
        n, gaps = taxonomy.missing(s, wanted, args.group)
    print(f"{len(gaps)} of {n} key things have no approved model")
    groups: dict[str, list[str]] = {}
    for i in gaps:
        groups.setdefault(i.fields.get("group", "other"), []).append(i.label)
    for group, words in groups.items():
        print(f"  {group} ({len(words)}): {', '.join(words)}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    failed = 0
    with db.session() as s:
        found = library.check_targets(s, args.pack)
    for m, said, path in found:
        data = _read(path)
        variant = library.variant_words(m.tags)
        findings = health.check(data, real_size=bool(m.real_size))
        findings.extend(
            health.check_scale(
                (m.width, m.height, m.depth), health.expected_size(said, variant), real_size=bool(m.real_size)
            )
        )
        med_data: bytes | None = None
        with contextlib.suppress(gltf.ModelError):
            doc, _ = gltf.split_glb(data)
            if levels.supported(doc):
                med_path = library._level_path(m.sha256, "medium")  # pyright: ignore[reportPrivateUsage]
                med_data = _read(med_path) if os.path.isfile(med_path) else levels.lighten(data, "medium")
                findings.extend(health.check_level(data, med_data))
        if args.render:
            findings.extend(health.check_render(data, med_data))
        if args.waste:
            findings.extend(health.wasted(data))
        if args.looks:
            findings.extend(health.check_looks(data))
        model_failed = any(f.severity == "fail" for f in findings)
        if args.semantic:
            try:
                sem = health.check_semantic(data, said.name, variant=variant, sha256=m.sha256)
            except models_client.Unavailable as e:
                sys.exit(f"strata-models is not reachable ({e}); start it or set STRATA_MODELS_URL.")
            except (models_client.JobFailed, ValueError) as e:
                print(f"  #{m.id:<5} {said.name:24} err  semantic check failed: {e}", file=sys.stderr)
                model_failed = True
            else:
                findings.extend(sem)
                model_failed = model_failed or any(f.severity == "fail" for f in sem)
        failed += int(model_failed)
        for f in findings:
            print(f"  #{m.id:<5} {said.name:24} {f.severity:4} {f.check}: {f.message}")
    print(f"{len(found)} models checked, {failed} failed")
    return 1 if failed else 0


def cmd_search(args: argparse.Namespace) -> int:
    with db.session() as s:
        found = library.page(s, " ".join(args.words), limit=args.limit)
    for m in found.items:
        print(f"  #{m.id:<4} {m.name}{f' ({m.variant})' if m.variant else '':20} {m.category:10} {m.pack}")
    if not found.items:
        print("  (none)")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    max_texture: int | None = args.max_texture
    if (args.normalize or max_texture is not None or args.textures) and not args.out:
        sys.exit("--normalize, --max-texture and --textures require -o/--out.")
    if max_texture is not None and not 64 <= max_texture <= 2048:
        sys.exit(f"--max-texture must be between 64 and 2048; got {max_texture}.")
    with db.session() as s:
        try:
            m = library.described(s, library.find(s, args.name, args.variant))
            if args.out:
                src = library.glb_path(m.sha256)
                if args.normalize or max_texture is not None or args.textures:
                    if os.path.exists(args.out) and os.path.samefile(src, args.out):
                        sys.exit("--out must not overwrite the stored source GLB.")
                    data = _read(src)
                    if args.normalize:
                        data = normalize_glb(data, max_texture_size=max_texture or 512).glb
                    elif max_texture is not None:
                        data = compress_textures(data, max_texture_size=max_texture).glb
                    if args.textures:
                        data = shrink.in_format(data, args.textures)
                    with open(args.out, "wb") as f:
                        f.write(data)
                else:
                    shutil.copyfile(src, args.out)
        except KeyError as e:
            sys.exit(str(e.args[0]))
    print(args.out or json.dumps(m.model_dump(mode="json"), indent=1))
    return 0


def _read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def cmd_export(args: argparse.Namespace) -> int:
    pairs = [c.split("=", 1) for c in args.clip]
    if any(len(p) != 2 for p in pairs):
        sys.exit("--clip is ACTION=CLIP, such as run=Gallop.")
    try:
        options = Options(
            name=args.as_name,
            kind=args.kind,
            skin=args.skin,
            height=args.height,
            palette=export.palette(args.palette) if args.palette else None,
            like=_read(args.like) if args.like else None,
            clips=dict(pairs),
        )
        with db.session() as s:
            out = export.of_model(s, library.find(s, args.name, args.variant).id, args.format, options)
        if args.out.endswith(".zip"):
            with open(args.out, "wb") as f:
                f.write(out.zip())
        else:
            for path, data in out.files.items():
                to = os.path.join(args.out, *path.split("/"))
                os.makedirs(os.path.dirname(to), exist_ok=True)
                with open(to, "wb") as f:
                    f.write(data)
    except KeyError as e:
        sys.exit(str(e.args[0]))
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    for path in sorted(out.files):
        print(f"  {path}")
    for note in out.notes:
        print(note)
    print(f"written to {args.out}")
    return 0


def cmd_sound_add(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            m = library.find(s, args.name, args.variant)
            sound_id = sounds.add(s, m.id, args.action, _read(args.file), args.source, args.licence, args.at)
            s.commit()
        except KeyError as e:
            sys.exit(str(e.args[0]))
        except (ValueError, OSError) as e:
            sys.exit(str(e))
    print(f"sound #{sound_id}: {args.name} {args.action}")
    return 0


def cmd_sound_list(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            found = library.find(s, args.name, args.variant).sounds
        except KeyError as e:
            sys.exit(str(e.args[0]))
    for x in found:
        print(f"  #{x.id:<4} {x.action:8} at {x.at:g}s  {x.clip or '(no movement)':20} {x.licence:14} {x.source}")
    if not found:
        print("  (none)")
    return 0


def cmd_sound_remove(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            sounds.remove(s, args.id)
            s.commit()
        except KeyError as e:
            sys.exit(str(e.args[0]))
    print(f"removed sound #{args.id}")
    return 0


def cmd_picture(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            m = library.find(s, args.name, args.variant)
            shutil.copyfile(library.still_path(m.sha256, args.look), args.out)
        except (KeyError, ValueError) as e:
            sys.exit(str(e.args[0]))
    print(args.out)
    return 0


def add_commands(commands: Any) -> None:
    models = commands.add_parser("models", help="3D models: import packs, find, export, sounds")
    sub = models.add_subparsers(dest="models_cmd", required=True)
    sub.add_parser("packs", help="list the packs that can be imported").set_defaults(fn=cmd_packs)
    i = sub.add_parser("import", help="bring packs into the library (all of them, or those named)")
    i.add_argument("pack", nargs="*")
    i.add_argument("--folder", help="read from a checkout of the pack's repository instead of GitHub")
    i.set_defaults(fn=cmd_import)
    b = sub.add_parser("import-abo", help="bring in Amazon Berkeley Objects' products: full 3D models and listings")
    b.add_argument("--thing", action="append", help="only this thing (chair, sofa ...); may be given again")
    b.add_argument("--per-thing", type=_count, default=0, help="at most this many of each thing")
    b.add_argument("--limit", type=_count, default=0, help="at most this many in all (a model is about 20 MB)")
    only = b.add_mutually_exclusive_group()
    only.add_argument(
        "--ids", help="only these: a file of `id[,thing[,variant[,category[,pieces]]]]` lines (1 undoes a count)"
    )
    only.add_argument("--looked-at", action="store_true", help="only the models looked at one at a time")
    b.add_argument("--approve", action="store_true", help="serve them at once instead of waiting for a person")
    b.add_argument(
        "--mend", action="store_true", help="also fetch again each waiting model that fails a check, and mend it"
    )
    b.add_argument("--data", help="folder for the dataset's metadata (default: in Etch's home)")
    b.add_argument("--dry-run", action="store_true", help="count what would be brought in")
    b.set_defaults(fn=cmd_import_abo)
    a = sub.add_parser("adopt", help="bring strata-threedee's library across; safe to run again")
    a.add_argument("--from", dest="source", help="its database URL (default: from its environment or home)")
    a.add_argument("--files", help="its folder of model files (default: models in its home)")
    a.add_argument("--dry-run", action="store_true", help="say what would be done, and keep none of the records")
    a.set_defaults(fn=cmd_adopt)
    tm = sub.add_parser("missing", help="what strata-taxonomy says a library should show, and no approved model does")
    tm.add_argument("--group", action="append", default=[], help="only this group, such as food or home (repeatable)")
    tm.set_defaults(fn=cmd_taxonomy_missing)
    st = sub.add_parser("seed-taxonomy", help="seed sizes.txt world facts into strata-taxonomy")
    st.add_argument("--apply", action="store_true", help="write records to strata-taxonomy (default: dry run)")
    st.add_argument("--create-missing", action="store_true", help="create missing concepts in strata-taxonomy")
    st.add_argument("--source", default="sizes.txt", help="source label stored on seeded records")
    st.set_defaults(fn=cmd_seed_taxonomy)
    c = sub.add_parser("check", help="look for faults: geometry, winding, bloat, textures, physics, scale, medium LOD")
    c.add_argument("pack", nargs="*", help="only these packs (default: every model)")
    c.add_argument("--waste", action="store_true", help="also count wasted triangles: seconds a model")
    c.add_argument("--looks", action="store_true", help="also verify WebGPU light preview stays smaller than medium")
    c.add_argument(
        "--render",
        action="store_true",
        help="also render front, back and side views to check appearance and medium-level visual diff",
    )
    c.add_argument(
        "--semantic",
        action="store_true",
        help="also verify object identity, integrity and orientation via strata-models VLM",
    )
    c.set_defaults(fn=cmd_check)
    f = sub.add_parser("search", help="find approved models by words")
    f.add_argument("words", nargs="*")
    f.add_argument("--limit", type=int, default=60)
    f.set_defaults(fn=cmd_search)
    g = sub.add_parser("get", help="the model a name is answered with")
    g.add_argument("name")
    g.add_argument("--variant", default="", help='how it differs from the plain thing, such as "chopped"')
    g.add_argument("--normalize", action="store_true", help="generalize part materials and compress bespoke textures")
    g.add_argument("--max-texture", type=int, help="maximum embedded texture dimension (64..2048)")
    g.add_argument("--textures", choices=get_args(shrink.Format), help="the format of every texture in the file")
    g.add_argument("-o", "--out", help="write its GLB file here")
    g.set_defaults(fn=cmd_get)
    x = sub.add_parser("export", help="write a model as a Quake 2 player or monster, or as OBJ")
    x.add_argument("name")
    x.add_argument("--variant", default="")
    x.add_argument("--format", choices=sorted(FORMATS), default="md2")
    x.add_argument("--kind", choices=KINDS, default="model", help="md2: what the game is to use it as")
    x.add_argument("--as", dest="as_name", default="", help="the folder's name (default: the model's)")
    x.add_argument("--skin", default="skin", help="md2: the skin's file name")
    x.add_argument("--height", type=float, help="md2: in game units (a player stands 56)")
    x.add_argument("--like", help="md2: the tris.md2 of the monster to replace; its frames, size and skins are copied")
    x.add_argument("--clip", action="append", default=[], help="md2: ACTION=CLIP, such as run=Gallop (repeatable)")
    x.add_argument("--palette", help="md2: pics/colormap.pcx or the .pak holding it (default: the setting)")
    x.add_argument("-o", "--out", required=True, help="a folder (the game's, or a mod's) or a .zip")
    x.set_defaults(fn=cmd_export)
    so = sub.add_parser("sound", help="the sounds a thing makes, played with its movements and put in exports")
    ssub = so.add_subparsers(dest="sound_cmd", required=True)
    sa = ssub.add_parser("add", help="keep a WAV file as a sound of a model's thing; listen to it first")
    sa.add_argument("name")
    sa.add_argument("action", help="idle, walk, run, attack, pain, death, jump or crouch")
    sa.add_argument("file")
    sa.add_argument("--variant", default="")
    sa.add_argument("--at", type=float, default=0, help="seconds into the movement")
    sa.add_argument("--source", required=True, help="the model and prompt, or the recording's page and author")
    sa.add_argument("--licence", required=True, help='such as "CC0-1.0"')
    sa.set_defaults(fn=cmd_sound_add)
    sl = ssub.add_parser("list", help="the sounds of a model's thing")
    sl.add_argument("name")
    sl.add_argument("--variant", default="")
    sl.set_defaults(fn=cmd_sound_list)
    sr = ssub.add_parser("remove", help="forget a sound")
    sr.add_argument("id", type=int)
    sr.set_defaults(fn=cmd_sound_remove)
    pic = sub.add_parser("still", help="draw the model a name is answered with")
    pic.add_argument("name")
    pic.add_argument("--variant", default="", help='how it differs from the plain thing, such as "chopped"')
    pic.add_argument("--look", choices=get_args(thumbs.Look), default="standard")
    pic.add_argument("-o", "--out", required=True, help="write the PNG here")
    pic.set_defaults(fn=cmd_picture)
