"""`etch sound ...`: manage concept-keyed sounds, review workflow, and sound requests."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, get_args

from etch import db, sounds, verdicts, words


def _emit(value: Any, as_json: bool, text: str) -> int:
    print(json.dumps(value, indent=2, default=str) if as_json else text)
    return 0


def cmd_actions(args: argparse.Namespace) -> int:
    items = [a for a in words.sound_actions() if not args.family or a.family == args.family]
    if args.json:
        return _emit([a.model_dump() for a in items], True, "")
    for a in items:
        extra = f" ({', '.join(a.aliases)})" if a.aliases else ""
        print(f"  {a.id:14} {a.family:14} {a.word}{extra}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    try:
        data = Path(args.file).read_bytes()
    except OSError as e:
        sys.exit(str(e))
    status = "approved" if args.approve else "candidate"
    with db.session() as s:
        try:
            row = sounds.add_by_name(
                s,
                args.name,
                args.action,
                data,
                args.source,
                args.licence,
                at=args.at,
                asset_id=args.asset,
                clip=args.clip,
                tags=args.tag,
                origin=args.origin,
                status=status,
                record_decision=args.approve,
            )
            s.commit()
            out = sounds.detail(s, row.id)
        except KeyError as e:
            sys.exit(str(e.args[0]))
        except ValueError as e:
            sys.exit(str(e))
    return _emit(out.model_dump(mode="json"), args.json, f"sound #{out.id}: {out.name} {out.action} [{out.status}]")


def cmd_search(args: argparse.Namespace) -> int:
    q = " ".join(args.words)
    with db.session() as s:
        try:
            got = sounds.page(
                s,
                q,
                action=args.action,
                family=args.family,
                status=None if args.status == "all" else args.status,
                limit=args.limit,
            )
        except ValueError as e:
            sys.exit(str(e))
    if args.json:
        return _emit(got.model_dump(mode="json"), True, "")
    if not got.items:
        print("  (none)")
        return 0
    for item in got.items:
        link = f"asset #{item.asset_id}" if item.asset_id is not None else "concept-wide"
        star = " *" if item.preferred else ""
        print(
            f"  #{item.id:<4} {item.status:10} {item.name:16} {item.action:12} {link:14} {item.duration_s:.2f}s{star}"
        )
    return 0


def cmd_decide(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            if args.op == "approve":
                out = sounds.approve(s, args.id, args.note)
            elif args.op == "reject":
                out = sounds.reject(s, args.id, args.reason, args.note)
            elif args.op == "reopen":
                out = sounds.reopen(s, args.id, args.note)
            else:
                out = sounds.prefer(s, args.id)
        except KeyError as e:
            sys.exit(str(e.args[0]))
        except ValueError as e:
            sys.exit(str(e))
    return _emit(
        out.model_dump(mode="json"),
        args.json,
        f"sound #{out.id}: {out.name} {out.action} [{out.status}]{' (preferred)' if out.preferred else ''}",
    )


def cmd_decisions(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            rows = sounds.decisions(s, args.id)
        except KeyError as e:
            sys.exit(str(e.args[0]))
    if args.json:
        return _emit([r.model_dump(mode="json") for r in rows], True, "")
    if not rows:
        print("  (none)")
        return 0
    for r in rows:
        why = f" [{r.reason}]" if r.reason else ""
        note = f" {r.note}" if r.note else ""
        print(f"  {r.created.isoformat()}  {r.status:10} {r.actor}{why}{note}")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            sounds.remove(s, args.id)
            s.commit()
        except KeyError as e:
            sys.exit(str(e.args[0]))
    print(f"removed sound #{args.id}")
    return 0


def cmd_request(args: argparse.Namespace) -> int:
    with db.session() as s:
        try:
            out = sounds.create_request(
                s,
                args.name,
                args.action,
                asset_id=args.asset,
                clip=args.clip,
                tags=args.tag,
                note=args.note,
            )
        except KeyError as e:
            sys.exit(str(e.args[0]))
        except ValueError as e:
            sys.exit(str(e))
    return _emit(out.model_dump(mode="json"), args.json, f"request #{out.id}: {out.name} {out.action} [{out.state}]")


def cmd_requests(args: argparse.Namespace) -> int:
    with db.session() as s:
        got = sounds.list_requests(s, limit=args.limit)
    if args.json:
        return _emit(got.model_dump(mode="json"), True, "")
    if not got.items:
        print("  (none)")
        return 0
    for r in got.items:
        print(f"  #{r.id:<4} {r.state:10} {r.name:16} {r.action:12} {r.note}")
    return 0


def add_commands(commands: Any) -> None:
    p = commands.add_parser("sound", help="concept-keyed sounds, review workflow and requests")
    sub = p.add_subparsers(dest="sound_cmd", required=True)

    act = sub.add_parser("actions", help="list sound actions from strata-taxonomy")
    act.add_argument("--family", default="")
    act.add_argument("--json", action="store_true")
    act.set_defaults(fn=cmd_actions)

    add = sub.add_parser("add", help="store a WAV sound (candidate by default)")
    add.add_argument("name")
    add.add_argument("action")
    add.add_argument("file")
    add.add_argument("--source", required=True)
    add.add_argument("--licence", required=True)
    add.add_argument("--at", type=float, default=0.0)
    add.add_argument("--asset", type=int, default=None)
    add.add_argument("--clip", default="")
    add.add_argument("--tag", action="append", default=[])
    add.add_argument("--origin", choices=sounds.ORIGINS, default="imported")
    add.add_argument("--approve", action="store_true")
    add.add_argument("--json", action="store_true")
    add.set_defaults(fn=cmd_add)

    sr = sub.add_parser("search", help="search sounds")
    sr.add_argument("words", nargs="*")
    sr.add_argument("--action", default="")
    sr.add_argument("--family", default="")
    sr.add_argument("--status", choices=("candidate", "approved", "rejected", "superseded", "all"), default="approved")
    sr.add_argument("--limit", type=int, default=60)
    sr.add_argument("--json", action="store_true")
    sr.set_defaults(fn=cmd_search)

    ap = sub.add_parser("approve", help="approve a waiting or superseded sound")
    ap.add_argument("id", type=int)
    ap.add_argument("--note", default="")
    ap.add_argument("--json", action="store_true")
    ap.set_defaults(fn=cmd_decide, op="approve")

    rj = sub.add_parser("reject", help="reject a waiting sound")
    rj.add_argument("id", type=int)
    rj.add_argument("--reason", choices=get_args(verdicts.Reason), default="")
    rj.add_argument("--note", default="")
    rj.add_argument("--json", action="store_true")
    rj.set_defaults(fn=cmd_decide, op="reject")

    ro = sub.add_parser("reopen", help="put a decided sound back to waiting")
    ro.add_argument("id", type=int)
    ro.add_argument("--note", default="")
    ro.add_argument("--json", action="store_true")
    ro.set_defaults(fn=cmd_decide, op="reopen")

    pf = sub.add_parser("prefer", help="prefer an approved sound within its concept, action, asset and clip")
    pf.add_argument("id", type=int)
    pf.add_argument("--json", action="store_true")
    pf.set_defaults(fn=cmd_decide, op="prefer")

    dc = sub.add_parser("decisions", help="show review decision history for a sound")
    dc.add_argument("id", type=int)
    dc.add_argument("--json", action="store_true")
    dc.set_defaults(fn=cmd_decisions)

    rm = sub.add_parser("remove", help="remove a sound row")
    rm.add_argument("id", type=int)
    rm.set_defaults(fn=cmd_remove)

    rq = sub.add_parser("request", help="ask for a sound")
    rq.add_argument("name")
    rq.add_argument("action")
    rq.add_argument("--asset", type=int, default=None)
    rq.add_argument("--clip", default="")
    rq.add_argument("--tag", action="append", default=[])
    rq.add_argument("--note", default="")
    rq.add_argument("--json", action="store_true")
    rq.set_defaults(fn=cmd_request)

    rqs = sub.add_parser("requests", help="list sound requests with live answers")
    rqs.add_argument("--limit", type=int, default=60)
    rqs.add_argument("--json", action="store_true")
    rqs.set_defaults(fn=cmd_requests)
