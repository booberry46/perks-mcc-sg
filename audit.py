#!/usr/bin/env python3
"""Fail-closed MCC audit of a sanitised card statement against a card rule file.

Usage: ./audit.sh CUSTOMER data/customers/CUSTOMER/sanitised/<file>.md [--card ocbc-365]

Reads:
  data/cards/<card>.yaml                  card rules (bonus MCCs, exclusions, min spend, cap)
  data/mcc/merchants.yaml                 descriptor -> confirmed MCC ledger
  data/customers/<CUSTOMER>/raw/offset.json   date-offset key only (no raw statement)

Policy: a descriptor is classified only when it matches the confirmed MCC ledger
(merchants.yaml) or is a fee line. Anything else is UNCONFIRMED and the run exits 1,
mirroring sanitise.py. Exit codes: 0 all classified, 1 unconfirmed, 2 error.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CARDS = DATA / "cards"
LEDGER = DATA / "mcc" / "merchants.yaml"

TXN = re.compile(r"^\s+(\d{2})/(\d{2})\s+(-?[\d,]+\.\d{2})(?:-\d{4})?\s*(.*)$")
FEE_DESCRIPTORS = (
    "CCY CONVERSION FEE",
    "ANNUAL FEE",
    "LATE PAYMENT",
    "FINANCE CHARGE",
    "INTEREST CHARGE",
    "CASH ADVANCE",
    "BALANCE TRANSFER",
)


def _mcc_codes(items) -> set[str]:
    codes = set()
    for item in items:
        text = str(item)
        if "-" in text:
            lo, hi = text.split("-", 1)
            codes.update(f"{n:04d}" for n in range(int(lo), int(hi) + 1))
        else:
            codes.add(f"{int(item):04d}")
    return codes


def load_card(card_id: str) -> dict:
    card = yaml.safe_load((CARDS / f"{card_id}.yaml").read_text(encoding="utf-8"))
    card["_bonus"] = {}          # mcc -> (category, rate)
    card["_bonus_merchants"] = []  # (name, merchants, rate, valid_until)
    for cat in card.get("bonus_categories") or []:
        for mcc in cat.get("mccs") or []:
            card["_bonus"][f"{int(mcc):04d}"] = (cat["name"], float(cat["rate"]))
        if cat.get("merchants"):
            card["_bonus_merchants"].append(
                (cat["name"], [str(m).upper() for m in cat["merchants"]],
                 float(cat["rate"]), cat.get("valid_until"))
            )
    excl = card.get("exclusions") or {}
    card["_excluded_mccs"] = _mcc_codes(excl.get("mccs") or [])
    card["_excluded_merchants"] = [str(m).upper() for m in excl.get("merchants") or []]
    return card


def load_ledger() -> dict:
    return yaml.safe_load(LEDGER.read_text(encoding="utf-8"))


def _hits_merchant(desc: str, names: list[str]) -> str | None:
    for name in names:
        pat = r"(?<![A-Z0-9])" + re.escape(name) + r"(?![A-Z0-9])"
        if re.search(pat, desc):
            return name
    return None


def _find_entry(desc: str, entries: list[dict]) -> dict | None:
    best, best_len = None, 0
    for e in entries:
        m = str(e["match"]).upper()
        hit = desc == m if e.get("exact") else m in desc
        if hit and len(m) > best_len:
            best, best_len = e, len(m)
    return best


def classify(desc: str, card: dict, ledger: dict, on: date | None = None) -> dict:
    """Return {kind: bonus|base|excluded|unconfirmed, ...} for one descriptor."""
    d = re.sub(r"\s+", " ", desc).strip().upper()
    if any(f in d for f in FEE_DESCRIPTORS):
        return {"kind": "excluded", "reason": "fee/charge"}
    exm = _hits_merchant(d, card["_excluded_merchants"])
    if exm:
        return {"kind": "excluded", "reason": f"excluded merchant {exm}"}
    entry = _find_entry(d, ledger.get("entries") or [])
    if entry is None:
        return {"kind": "unconfirmed", "reason": "no confirmed MCC for descriptor"}
    mcc = f"{int(entry['mcc']):04d}"
    base = {"mcc": mcc, "merchant": entry.get("merchant"),
            "confidence": entry.get("confidence"), "match": entry.get("match")}
    if mcc in card["_excluded_mccs"]:
        return {**base, "kind": "excluded", "reason": f"MCC {mcc} excluded"}
    for name, merchants, rate, until in card["_bonus_merchants"]:
        if until is not None and not isinstance(until, date):
            until = date.fromisoformat(str(until))
        if any(m.rstrip("*") in d for m in merchants) and (until is None or on is None or on <= until):
            return {**base, "kind": "bonus", "category": name, "rate": rate}
    if mcc in card["_bonus"]:
        cat, rate = card["_bonus"][mcc]
        return {**base, "kind": "bonus", "category": cat, "rate": rate}
    return {**base, "kind": "base", "rate": float(card["base_rate"])}


def load_offset(customer: str) -> int:
    path = DATA / "customers" / customer / "raw" / "offset.json"
    return int(json.loads(path.read_text(encoding="utf-8"))["date_offset_days"])


def statement_card_sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """Locate card sections: (title, start, end) where end is the SUBTOTAL line index."""
    found = []
    for i, line in enumerate(lines):
        title = line.strip()
        if not title or not title.isupper() or "CREDIT CARD" not in title:
            continue
        for j in range(i + 1, len(lines)):
            if "SUBTOTAL" in lines[j]:
                found.append((title, i + 1, j))
                break
    return found


def resolve_card(lines, card_ids, requested: str | None) -> str:
    if requested:
        return requested
    hits = []
    for cid in card_ids:
        name = str(load_card(cid).get("name", "")).upper()
        if any(l.strip() == name for l in lines):
            hits.append(cid)
    if len(hits) == 1:
        return hits[0]
    raise SystemExit(f"could not pick a card (matches {hits}); pass --card")


def do_audit(customer: str, sources: list[Path], card_id: str, fmt: str = "text") -> int:
    card = load_card(card_id)
    ledger = load_ledger()
    offset = load_offset(customer)

    months = defaultdict(list)
    unconfirmed_total = 0  # filled after classifying below
    print(f"card: {card_id} ({card.get('name')})")
    for source in sources:
        text = source.read_text(encoding="utf-8")
        lines = text.splitlines()

        m = re.match(r"(\d{4})(\d{2})(\d{2})", source.stem)
        if not m:
            print(f"error: {source.name} has no YYYYMMDD statement date in its name", file=sys.stderr)
            return 2
        real_stmt = date(int(m[1]), int(m[2]), int(m[3]))
        shifted_stmt = real_stmt + timedelta(days=offset)

        sections = statement_card_sections(lines)
        target = next((s for s in sections if s[0] == str(card["name"]).upper()), None)
        if target is None:
            print(f"error: section '{str(card['name']).upper()}' not found", file=sys.stderr)
            return 2
        title, start, end = target

        print(f"statement: {source.name}  real statement date {real_stmt}  offset {offset:+d}d")
        for s_title, _, _ in sections:
            if s_title != title:
                print(f"skipped section (no rules selected): {s_title}")

        for line in lines[start:end]:
            mt = TXN.match(line)
            if not mt:
                continue
            dd, mm, amt, desc = int(mt[1]), int(mt[2]), float(mt[3].replace(",", "")), mt[4]
            cand = date(shifted_stmt.year, mm, dd)
            if cand > shifted_stmt + timedelta(days=45):
                cand = cand.replace(year=shifted_stmt.year - 1)
            real = cand - timedelta(days=offset)
            months[f"{real.year}-{real.month:02d}"].append((real, amt, desc.strip()))

    min_spend = float((card.get("min_spend") or {}).get("amount", 0))
    cap = float((card.get("cap") or {}).get("amount", 0) or 0)
    base_rate = float(card.get("base_rate", 0))

    unconfirmed_total = 0

    for mk in sorted(months):
        cat_spend = defaultdict(float)   # (category, rate) -> spend
        base_spend = 0.0
        excluded_spend = defaultdict(float)
        unconf = []
        limited = set()
        for real, amt, desc in months[mk]:
            r = classify(desc, card, ledger, on=real)
            if r["kind"] == "bonus":
                cat_spend[(r["category"], r["rate"])] += amt
            elif r["kind"] == "base":
                base_spend += amt
            elif r["kind"] == "excluded":
                excluded_spend[r["reason"]] += amt
            else:
                unconf.append((real, amt, desc))
            if r.get("confidence") == "limited" and r["kind"] in ("bonus", "base"):
                limited.add(desc)

        eligible = sum(cat_spend.values()) + base_spend
        print(f"\n== calendar month {mk} ==")
        for (cat, rate), spend in sorted(cat_spend.items()):
            print(f"  bonus {rate*100:g}% {cat:<14} S${spend:9.2f}")
        print(f"  base  {base_rate*100:g}% (other)        S${base_spend:9.2f}")
        for reason, spend in sorted(excluded_spend.items()):
            print(f"  excluded: {reason:<38} S${spend:9.2f}")
        if unconf:
            print(f"  UNCONFIRMED ({len(unconf)} tx, S${sum(a for _, a, _ in unconf):.2f})")
            for real, amt, desc in unconf:
                print(f"    {real}  S${amt:8.2f}  {desc}")
            unconfirmed_total += len(unconf)
        gap = max(0.0, min_spend - eligible) if min_spend else 0.0
        met = eligible >= min_spend if min_spend else True
        if met:
            bonus_cb = sum(s * r for (c, r), s in cat_spend.items())
            bonus_cb = min(bonus_cb, cap) if cap else bonus_cb
            est = bonus_cb + base_spend * base_rate
        else:
            est = eligible * base_rate
        print(f"  eligible (confirmed)  S${eligible:9.2f}   min spend S${min_spend:.0f} -> "
              f"{'MET' if met else 'NOT MET'}, gap S${gap:.2f}")
        print(f"  cashback estimate     S${est:5.2f}")
        if limited:
            print(f"  verified with limited confidence: {', '.join(sorted(limited))}")

    if unconfirmed_total:
        print(f"\nRESULT: exit 1 - {unconfirmed_total} unconfirmed transactions (fail-closed).")
        return 1
    print("\nRESULT: exit 0 - every transaction mapped to a confirmed MCC.")
    return 0


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    card_id = None
    for i, a in enumerate(argv):
        if a == "--card" and i + 1 < len(argv):
            card_id = argv[i + 1]
            args = [x for x in args if x != card_id]
    if len(args) < 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    customer, srcs = args[0], args[1:]
    try:
        sources = [Path(s).resolve() for s in srcs]
        if not card_id:
            lines = sources[0].read_text(encoding="utf-8").splitlines()
            card_id = resolve_card(lines, [p.stem for p in CARDS.glob("*.yaml")], None)
        return do_audit(customer, sources, card_id)
    except (OSError, ValueError, KeyError) as error:
        print(f"audit error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
