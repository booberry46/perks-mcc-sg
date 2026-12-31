#!/usr/bin/env python3
"""Python side of the audit.js parity check against audit.py (OCBC 365 card).

usage: audit_parity.py <ocbc statement .md>
Emits JSON: {classify: [...], months: {YYYY-MM: estimate}} using audit.py's own
load_card/load_ledger/classify and the do_audit month formula (shifted dates).
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import audit  # noqa: E402

TXN = audit.TXN
SYNTHETIC = [
    ("ANNUAL FEE", "2026-07-01"),
    ("CCY CONVERSION FEE FOR: 92.31 SGD", "2026-07-01"),
    ("AXS PTE LTD", "2026-07-01"),
    ("WATSONS NEX", "2026-07-01"),
    ("WATSONS NEX", "2027-05-01"),
    ("KOUFU", "2026-07-01"),            # ledger bonus mcc if present, else real ledger result
    ("UNKNOWN SHOP XYZ", "2026-07-01"),
    ("7-ELEVEN", "2026-07-01"),
    ("GRAB *TRIP", "2026-07-01"),
    ("SP DIGITAL BANK", "2026-07-01"),
]


def date_num(year, anchor, day, month):
    cand = date(year, month, day)
    if cand > anchor + timedelta(days=45):
        cand = date(year - 1, month, day)
    return cand


def main(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    text = "\n".join(lines)
    ym = re.search(r"\b(20\d{2})\b", text)
    year = int(ym.group(1)) if ym else 2026
    max_month = 1
    for line in lines:
        m = TXN.match(line)
        if m:
            max_month = max(max_month, int(m.group(2)))
    anchor = date(year, max_month, 15)

    card = audit.load_card("ocbc-365")
    ledger = audit.load_ledger()

    sections = audit.statement_card_sections(lines)
    target = next(s for s in sections if s[0] == str(card["name"]).upper())
    _, start, end = target

    rows = []
    for line in lines[start:end]:
        m = TXN.match(line)
        if not m:
            continue
        dd, mm, amt, desc = int(m[1]), int(m[2]), float(m[3].replace(",", "")), m[4].strip()
        rows.append((date_num(year, anchor, dd, mm), amt, desc))

    samples = [(d, "2026-07-01") for _, _, d in rows] + SYNTHETIC
    seen = set()
    classify_out = []
    for desc, on in samples:
        key = (desc, on)
        if key in seen:
            continue
        seen.add(key)
        r = audit.classify(desc, card, ledger, on=date.fromisoformat(on))
        classify_out.append({
            "desc": desc, "on": on,
            "kind": r["kind"], "reason": r.get("reason"), "mcc": r.get("mcc"),
            "category": r.get("category"), "rate": r.get("rate"),
        })

    months = defaultdict(lambda: {"cat": defaultdict(float), "base": 0.0})
    for d, amt, desc in rows:
        r = audit.classify(desc, card, ledger, on=d)
        mk = d.strftime("%Y-%m")
        if r["kind"] == "bonus":
            months[mk]["cat"][(r["category"], r["rate"])] += amt
        elif r["kind"] == "base":
            months[mk]["base"] += amt

    min_spend = float((card.get("min_spend") or {}).get("amount", 0))
    cap = float((card.get("cap") or {}).get("amount", 0) or 0)
    base_rate = float(card.get("base_rate", 0))
    est = {}
    for mk in sorted(months):
        cat_spend = months[mk]["cat"]
        base_spend = months[mk]["base"]
        eligible = sum(cat_spend.values()) + base_spend
        met = eligible >= min_spend if min_spend else True
        if met:
            bonus_cb = sum(s * r for (c, r), s in cat_spend.items())
            bonus_cb = min(bonus_cb, cap) if cap else bonus_cb
            value = bonus_cb + base_spend * base_rate
        else:
            value = eligible * base_rate
        est[mk] = round(value, 2)

    print(json.dumps({"classify": classify_out, "months": est}))


if __name__ == "__main__":
    main(sys.argv[1])
