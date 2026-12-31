#!/usr/bin/env python3
"""Print dated T&C / promotion events that are due, plus stale T&C snapshots.

usage: python scripts/review_due.py [--days 60]

Reads data/cards/_dates.yaml (dated changes and promotions found in the T&C
review) and data/sources/*/*/meta.json (snapshot fetched dates). Run it after
scripts/refresh.py to see (a) a source whose hash changed and (b) any dated
event that lands inside the window.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATES = ROOT / "data" / "cards" / "_dates.yaml"
SOURCES = ROOT / "data" / "sources"
STALE_DAYS = 120


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=60, help="window for upcoming events")
    args = parser.parse_args()
    today = dt.date.today()
    horizon = today + dt.timedelta(days=args.days)

    cfg = yaml.safe_load(DATES.read_text(encoding="utf-8")) or {}
    events = cfg.get("events") or []
    print(f"today {today} | review cadence: {cfg.get('cadence', 'monthly')} | "
          f"last review: {cfg.get('last_review', '?')} | next review: {cfg.get('next_review', '?')}")
    due, soon, later = [], [], []
    for e in events:
        d = dt.date.fromisoformat(str(e["date"]))
        if d < today:
            continue
        (due if d <= horizon else later).append((d, e))
    if due:
        print(f"\nDUE within {args.days} days ({today} .. {horizon}):")
        for d, e in sorted(due, key=lambda x: x[0]):
            print(f"  {d}  {e.get('card', ''):<22} {e.get('what', '')}")
            if e.get("source"):
                print(f"          source: {e['source']}")
    else:
        print(f"\nno dated event inside {args.days} days")
    if later:
        print("\nnext dated events after the window:")
        for d, e in sorted(later, key=lambda x: x[0])[:5]:
            print(f"  {d}  {e.get('card', ''):<22} {e.get('what', '')}")

    stale = []
    for meta_path in sorted(SOURCES.glob("*/*/meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        fetched = meta.get("fetched")
        if not fetched:
            continue
        age = (today - dt.date.fromisoformat(fetched)).days
        if age >= STALE_DAYS:
            stale.append((age, str(meta_path.parent.relative_to(ROOT)), meta.get("url", "")))
    if stale:
        print(f"\nSTALE snapshots (fetched >= {STALE_DAYS} days ago) - re-verify by running scripts/refresh.py:")
        for age, label, url in sorted(stale, reverse=True):
            print(f"  {age:>4}d  {label}  {url}")
    else:
        print(f"\nall snapshots fetched within {STALE_DAYS} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
