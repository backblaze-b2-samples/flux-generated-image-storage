"""Command-line access to the whole lifecycle, through the same service layer as the API.

Run from services/api with the venv (the model stack is needed for `generate`):

  .venv/bin/python scripts/flux_store.py generate --users a,b,c --prompts-file prompts.txt --per-user 4
  .venv/bin/python scripts/flux_store.py age [--user U] [--as-of ISO] [--older-than-days N] [--apply]
  .venv/bin/python scripts/flux_store.py lookup U IMAGE_ID
  .venv/bin/python scripts/flux_store.py link U IMAGE_ID [--ttl SECONDS]
  .venv/bin/python scripts/flux_store.py erase U [--apply]
  .venv/bin/python scripts/flux_store.py report

`age` and `erase` are dry runs unless `--apply` is given. Do not run this CLI
against users a live API process is writing at the same time: each process is
its own manifest writer (docs/RELIABILITY.md).
"""

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from _bootstrap import out, out_json

from app.config.models import DEFAULT_RESOLUTION, MAX_BATCH, RESOLUTIONS
from app.service.container import Services, get_services
from app.types.images import GenerateImagesRequest


def _prompts(path: str) -> list[str]:
    lines = [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines()]
    prompts = [line for line in lines if line and not line.startswith("#")]
    if not prompts:
        raise SystemExit(f"No prompts in {path}")
    return prompts


def cmd_generate(s: Services, args: argparse.Namespace) -> None:
    users = [u.strip() for u in args.users.split(",") if u.strip()]
    prompts = _prompts(args.prompts_file)
    started = time.monotonic()
    jobs = []
    turn = 0
    for user in users:
        remaining = args.per_user
        while remaining > 0:
            count = min(MAX_BATCH, remaining)
            req = GenerateImagesRequest(
                user=user, prompt=prompts[turn % len(prompts)], num_images=count,
                resolution=args.resolution, num_inference_steps=args.steps, seed=args.seed,
            )
            jobs.append(s.submit_generation(req))
            remaining -= count
            turn += 1
    s.jobs.wait_idle()
    elapsed = time.monotonic() - started
    finished = [s.jobs.get(j.job_id) for j in jobs]
    failed = [j for j in finished if j is None or j.status != "succeeded"]
    images = sum(len(j.image_ids) for j in finished if j)
    by_user: dict[str, list[str]] = {}
    for j in finished:
        if j:
            by_user.setdefault(j.user, []).extend(j.image_ids)
    out_json({
        "jobs": len(jobs), "failed": [j.error for j in failed if j], "images": images,
        "seconds": round(elapsed, 1),
        "images_per_minute": round(images / elapsed * 60, 2) if elapsed else None,
        "image_ids": by_user,
    })
    if failed:
        sys.exit(1)


def cmd_age(s: Services, args: argparse.Namespace) -> None:
    as_of = datetime.fromisoformat(args.as_of) if args.as_of else None
    result = s.aging.age(args.user, args.older_than_days, as_of, dry_run=not args.apply)
    out_json(result.model_dump(mode="json"))


def cmd_lookup(s: Services, args: argparse.Namespace) -> None:
    out_json(s.images.get(args.user, args.image_id).model_dump(mode="json"))


def cmd_link(s: Services, args: argparse.Namespace) -> None:
    out_json(s.links.link(args.user, args.image_id, args.ttl).model_dump(mode="json"))


def cmd_erase(s: Services, args: argparse.Namespace) -> None:
    out_json(s.erase.erase(args.user, dry_run=not args.apply).model_dump(mode="json"))


def cmd_report(s: Services, _args: argparse.Namespace) -> None:
    users = s.users.summaries()
    records = s.images.list_images()
    per_image = [r.generation_seconds for r in records if r.generation_seconds]
    mean = sum(per_image) / len(per_image) if per_image else None
    out_json({
        "users": [u.model_dump(mode="json") for u in users],
        "images": len(records),
        "bytes_stored_per_user": {u.user: u.bytes_stored for u in users},
        "images_per_minute": round(60 / mean, 2) if mean else None,
    })


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="FLUX generated image storage lifecycle CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate", help="generate images for one or more users")
    g.add_argument("--users", required=True, help="comma-separated user ids")
    g.add_argument("--prompts-file", required=True, help="one prompt per line")
    g.add_argument("--per-user", type=int, default=2)
    g.add_argument("--resolution", default=DEFAULT_RESOLUTION, choices=[r.name for r in RESOLUTIONS])
    g.add_argument("--steps", type=int, default=4, choices=[1, 2, 3, 4])
    g.add_argument("--seed", type=int, default=None)
    a = sub.add_parser("age", help="archive outputs older than N days (dry run by default)")
    a.add_argument("--user")
    a.add_argument("--as-of", help="ISO date-time clock override, e.g. 2026-12-31T00:00:00+00:00")
    a.add_argument("--older-than-days", type=int)
    a.add_argument("--apply", action="store_true")
    lookup = sub.add_parser("lookup", help="resolve an image to its current key")
    link = sub.add_parser("link", help="mint a short-lived delivery link")
    for p in (lookup, link):
        p.add_argument("user")
        p.add_argument("image_id")
    link.add_argument("--ttl", type=int)
    e = sub.add_parser("erase", help="erase every version of a user's data (dry run by default)")
    e.add_argument("user")
    e.add_argument("--apply", action="store_true")
    sub.add_parser("report", help="images per minute and bytes stored per user")
    return parser


COMMANDS = {
    "generate": cmd_generate, "age": cmd_age, "lookup": cmd_lookup,
    "link": cmd_link, "erase": cmd_erase, "report": cmd_report,
}


def main() -> None:
    args = build_parser().parse_args()
    try:
        COMMANDS[args.command](get_services(), args)
    except Exception as e:  # surface service errors as one line, not a traceback
        out(f"error: {getattr(e, 'detail', None) or e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
