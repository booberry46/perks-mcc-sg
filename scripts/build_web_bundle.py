#!/usr/bin/env python3
"""Bundle the card rules + MCC ledger into web/data/bundle.json for the static app.

usage: .venv/bin/python scripts/build_web_bundle.py

Reads data/cards/*.yaml (except _dates.yaml), data/mcc/merchants.yaml, data/mcc/mcc.csv,
data/changes.yaml. Writes web/data/bundle.json (checked in; rerun after editing a card
YAML or the ledger) and rewrites the README "Rule changes" block.
Each card is normalised to one runtime shape:
  kind cashback: base_rate (decimal), bonus[].rate, bonus_cap (S$), min_spend
  kind points:   base_points, bonus[].extra_points, bonus_cap (points),
                 points_per_mile (3 pts = 1 mile -> 3.0), optional alt cashback tier
  CIMB tiered:   tiers[{min_retail, eligible_rate, other_rate}] + bonus[] with rate null
"""
from __future__ import annotations

import csv
import datetime
import json
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "web" / "data" / "bundle.json"

# Contributor tiers: shared by the README leaderboard and the web app
# (written into the bundle as contributor_tiers).
CONTRIBUTOR_TIERS = [
    {"at": 0, "name": "Armchair Explorer"},
    {"at": 1, "name": "Mile Curious"},
    {"at": 5, "name": "Mile Muncher"},
    {"at": 15, "name": "Lounge Lizard"},
    {"at": 50, "name": "Mile-a-naire"},
    {"at": 150, "name": "Frequent Floater"},
    {"at": 500, "name": "Chief Miles Officer"},
]
MEDALS = ["🥇", "🥈", "🥉"]

BATCH = DATA / "mcc" / "batch"
CHECK_MCC_CHECKED = "2026-12-31"


def _unescape(text: str) -> str:
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)


def load_check_mcc() -> dict:
    """check-mcc.sg batch files -> {checked, codes: {code: name}, merchants: "store\\tmcc\\ttype\\n..."}."""
    codes = {}
    codes_path = BATCH / "check-mcc-mcc-codes.txt"
    if codes_path.exists():
        for line in codes_path.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2 and parts[0].strip().isdigit():
                codes[f"{int(parts[0]):04d}"] = parts[1].strip()
    rows, seen = [], set()
    merchants_path = BATCH / "check-mcc-merchants.txt"
    if merchants_path.exists():
        for line in merchants_path.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 4 or not parts[1].strip().isdigit():
                continue
            row = (_unescape(parts[0]).strip(), f"{int(parts[1]):04d}", parts[3].strip())
            if row[0] and row not in seen:
                seen.add(row)
                rows.append(row)
    return {
        "checked": CHECK_MCC_CHECKED,
        "codes": codes,
        "merchants": "\n".join("\t".join(r) for r in rows),
    }


def contributors_md(contributors: list[dict]) -> str:
    if not contributors:
        return "- none yet — add `contributor: <name-or-handle>` to a ledger entry"
    unlocks = ", ".join(str(t["at"]) for t in CONTRIBUTOR_TIERS if t["at"] > 0)
    lines = [
        f"Medals {''.join(MEDALS)} go to the top 3. Tiers unlock at {unlocks} confirmed ledger entries.",
        "",
        "| Rank | Contributor | Tier | Progress | Entries |",
        "| :---: | --- | --- | --- | ---: |",
    ]
    for i, c in enumerate(contributors):
        n = c["entries"]
        cur, nxt = CONTRIBUTOR_TIERS[0], None
        for t in CONTRIBUTOR_TIERS:
            if n >= t["at"]:
                cur = t
            else:
                nxt = t
                break
        if nxt:
            pct = (n - cur["at"]) / (nxt["at"] - cur["at"])
            bar = "█" * round(pct * 10) + "░" * (10 - round(pct * 10))
            progress = f"{bar} {round(pct * 100)}% · {nxt['at'] - n} to {nxt['name']}"
        else:
            progress = "██████████ Max"
        rank = MEDALS[i] if i < len(MEDALS) else str(i + 1)
        lines.append(f"| {rank} | **{c['name']}** | {cur['name']} | {progress} | {n} |")
    return "\n".join(lines)


def expand_mccs(items) -> list[str]:
    codes = []
    for item in items or []:
        text = str(item)
        if "-" in text:
            lo, hi = text.split("-", 1)
            codes.extend(f"{n:04d}" for n in range(int(lo), int(hi) + 1))
        else:
            codes.append(f"{int(item):04d}")
    return codes


def norm_bonus(category, value_key, value, mccs=(), merchants=(), valid_until=None,
               outside_cap=False, condition=None, cap=None, tier_rates=None,
               bonus_rate=None) -> dict:
    out = {
        "category": category,
        "rate": value if value_key == "rate" else None,
        "extra_points": value if value_key == "extra_points" else None,
        "mccs": expand_mccs(mccs),
        "merchants": [str(m).upper() for m in (merchants or [])],
        "valid_until": str(valid_until) if valid_until is not None else None,
        "outside_cap": outside_cap,
        "condition": condition,
    }
    if cap is not None:
        out["cap"] = [float(x) if x is not None else None for x in cap] if isinstance(cap, list) else float(cap)
    if tier_rates is not None:
        out["tier_rates"] = [float(x) for x in tier_rates]
    if bonus_rate is not None:
        out["bonus_rate"] = float(bonus_rate)
    return out


def norm_exclusions(card: dict) -> dict:
    excl = card.get("exclusions") or {}
    return {
        "excluded_mccs": expand_mccs(excl.get("mccs") or []),
        "excluded_merchants": [str(m).upper() for m in excl.get("merchants") or []],
    }


def as_dict(value) -> dict:
    """Card YAMLs write `cap: none` / `min_spend: none` as prose; treat non-mappings as empty."""
    return value if isinstance(value, dict) else {}


def norm_card(card: dict) -> dict:
    cid = card["card"]
    out = {
        "id": cid,
        "name": card.get("name", cid),
        "issuer": card.get("issuer"),
        "kind": "cashback",
        "unit": "S$",
        "period": card.get("period", "calendar_month"),
        "base_rate": float(card.get("base_rate", 0) or 0),
        "base_points": None,
        "points_per_mile": None,
        "alt": None,
        "bonus_cap": None,
        "min_spend": float(as_dict(card.get("min_spend")).get("amount", 0) or 0) or None,
        "rounding": "none",
        "bonus": [],
        "tiers": None,
        **norm_exclusions(card),
        "source": (card.get("source") or {}).get("product_url"),
        "tnc_version": (card.get("source") or {}).get("tnc_version"),
    }
    if card.get("condition"):
        out["condition"] = str(card["condition"])
    for key in ("cap_period", "tier_period"):
        if card.get(key):
            out[key] = str(card[key])
    for key in ("top_categories", "choice_categories"):
        if card.get(key):
            out[key] = int(card[key])
    if card.get("base_on_all"):
        out["base_on_all"] = True

    if card.get("tiers"):
        # Tiered cashback (CIMB World, Maybank F&F, UOB One): eligible categories earn the tier rate.
        out["base_rate"] = None
        tiers_cap = as_dict(card.get("cap"))
        out["bonus_cap"] = float(tiers_cap["amount"]) if tiers_cap.get("amount") else None
        tiers_cap_period = str(tiers_cap.get("period", "month")).lower()
        if "quarter" in tiers_cap_period:
            out["cap_period"] = "quarter"
        elif "12" in tiers_cap_period or "year" in tiers_cap_period:
            out["cap_period"] = "period"
        out["tiers"] = [
            {
                "min_retail": float(t["when_retail_posted_at_least"]),
                "eligible_rate": float(t.get("eligible_rate", 0) or 0),
                "other_rate": float(t.get("other_rate", 0) or 0),
                **({"quarterly_flat": float(t["quarterly_flat"])} if t.get("quarterly_flat") is not None else {}),
            }
            for t in sorted(card["tiers"], key=lambda t: -float(t["when_retail_posted_at_least"]))
        ]
        for cat in card.get("eligible_categories") or []:
            out["bonus"].append(norm_bonus(cat["name"], "rate", cat.get("rate") and float(cat["rate"]),
                                           cat.get("mccs"), cat.get("merchants"),
                                           condition=cat.get("condition"), cap=cat.get("cap"),
                                           tier_rates=cat.get("tier_rates")))
        return out

    if card.get("kind") == "points":
        earn = card.get("earn") or {}
        if "base_points_per_dollar" in earn:
            base = float(earn["base_points_per_dollar"])
            eligible = float(earn["eligible_points_per_dollar"])
            red = as_dict(card.get("redemption"))
            eff = red.get("effective_miles_per_dollar") or {}
            # Best headline conversion: KrisFlyer where both exist (matches the study).
            per_mile = 3.0 if "eligible_krisflyer" in eff else 2.5
            out.update({
                "kind": "points",
                "unit": "points",
                "base_rate": None,
                "base_points": base,
                "points_per_mile": per_mile,
                "alt": {"label": "Asia Miles", "points_per_mile": 2.5} if per_mile == 3.0 else None,
                "rounding": "month_floor" if "per calendar month" in str(earn.get("rounding", "")) else "txn_floor",
            })
            cap = as_dict(card.get("cap"))
            for key in ("bonus_points_per_calendar_month", "bonus_points_per_statement_month"):
                if key in cap:
                    out["bonus_cap"] = float(cap[key])
            categories = (card.get("eligible_transactions") or {}).get("categories") or []
            for cat in categories:
                out["bonus"].append(norm_bonus(
                    cat["name"], "extra_points", eligible - base, cat.get("mccs"),
                    condition=(card.get("eligible_transactions") or {}).get("channel", {}).get("note")))
            mcc_block = (card.get("eligible_transactions") or {}).get("mccs") or {}
            if mcc_block.get("list"):
                out["bonus"].append(norm_bonus(
                    "shopping", "extra_points", eligible - base, mcc_block["list"],
                    condition=str(mcc_block.get("note", ""))))
        else:
            # Direct-miles cards (and Citi PremierMiles): earn is stored in effective
            # miles per S$, so the runtime shape is one "point" per mile.
            base = float(earn.get("local_miles_per_dollar", earn.get("base_miles_per_dollar", 1.2)))
            out.update({
                "kind": "points",
                "unit": "miles",
                "base_rate": None,
                "base_points": base,
                "points_per_mile": 1.0,
                "rounding": "month_floor" if "per calendar month" in str(earn.get("rounding", "")) else "txn_floor",
            })
            cap = as_dict(card.get("cap"))
            for key in ("bonus_miles_per_calendar_month", "bonus_miles_per_statement_month"):
                if key in cap:
                    out["bonus_cap"] = float(cap[key])
            if earn.get("local_mccs"):
                # Base rate only on listed MCCs (Maybank Horizon Local Spend); others earn other_miles.
                out["base_mccs"] = expand_mccs(earn["local_mccs"])
                out["other_base_points"] = float(earn.get("other_miles_per_dollar", base))
            if earn.get("status_rates"):
                out["status_rates"] = [{
                    "id": str(t["id"]),
                    "label": str(t.get("label") or t["id"]),
                    "local": float(t.get("local_miles_per_dollar", base)),
                    "overseas": float(t["overseas_miles_per_dollar"]) if t.get("overseas_miles_per_dollar") is not None else None,
                    "overseas_dining": float(t["overseas_dining_miles_per_dollar"]) if t.get("overseas_dining_miles_per_dollar") is not None else None,
                } for t in earn["status_rates"]]
            for cat in earn.get("categories") or []:
                extra = float(cat.get("miles_per_dollar", 0)) - base
                if extra > 0:
                    out["bonus"].append(norm_bonus(
                        cat["name"], "extra_points", extra, cat.get("mccs"), cat.get("merchants"),
                        condition=cat.get("condition") or cat.get("note")))
        return out

    # Cashback card in the bonus_categories shape (OCBC 365 and the other cashback cards).
    # cat.rate is the lookup headline rate; cat.tier_rates (when present) are the
    # per-tier rates the evaluator scores, aligned to the card's tiers (high to low).
    cap = as_dict(card.get("cap"))
    out["bonus_cap"] = float(cap["amount"]) if cap.get("amount") else None
    cap_period = str(cap.get("period", "month")).lower()
    if "quarter" in cap_period:
        out["cap_period"] = "quarter"
    elif "12" in cap_period or "year" in cap_period:
        out["cap_period"] = "period"
    for cat in card.get("bonus_categories") or []:
        out["bonus"].append(norm_bonus(
            cat["name"], "rate", float(cat["rate"]), cat.get("mccs"),
            cat.get("merchants"), cat.get("valid_until"),
            condition=cat.get("condition"), cap=cat.get("cap"),
            tier_rates=cat.get("tier_rates"), bonus_rate=cat.get("bonus_rate")))
    ad = card.get("ad_platform") or {}
    if ad.get("merchants"):
        out["bonus"].append(norm_bonus(
            "ad_platform", "rate", float(ad.get("full_payment_rate", 0)), [],
            ad.get("merchants"), outside_cap=True,
            condition="1% full payment / 0.5% instalment; outside the 2A cap (cl. 2C/2D)"))
    return out


def github_repo() -> str | None:
    """owner/repo from the git origin remote, or PERKS_REPO env; None when unset."""
    url = os.environ.get("PERKS_REPO", "")
    if not url:
        try:
            url = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                                 capture_output=True, text=True).stdout.strip()
        except OSError:
            url = ""
    m = re.search(r"github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def main() -> int:
    cards = []
    for path in sorted((DATA / "cards").glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        cards.append(norm_card(yaml.safe_load(path.read_text(encoding="utf-8"))))

    ledger = yaml.safe_load((DATA / "mcc" / "merchants.yaml").read_text(encoding="utf-8"))
    entries = [
        {k: (str(v) if k == "mcc" else v) for k, v in e.items() if k in ("match", "mcc", "merchant", "confidence", "status", "contributor", "exact", "path")}
        for e in ledger.get("entries") or []
    ]
    for e in entries:
        e["mcc"] = f"{int(e['mcc']):04d}"

    tally = {}
    for e in entries:
        who = e.get("contributor")
        if who:
            tally[who] = tally.get(who, 0) + 1
    contributors = [{"name": n, "entries": c} for n, c in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))]

    mcc_names = {}
    with open(DATA / "mcc" / "mcc.csv", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            mcc_names[f"{int(row['code']):04d}"] = row["description"]

    changes = (yaml.safe_load((DATA / "changes.yaml").read_text(encoding="utf-8")) or {}).get("entries") or []
    changes = sorted(({**c, "date": str(c["date"])} for c in changes), key=lambda c: c["date"], reverse=True)

    bundle = {
        "generated": datetime.date.today().isoformat(),
        "ledger": {"checked": str(ledger.get("checked")), "source": ledger.get("source"), "entries": entries},
        "changes": changes,
        "contributors": contributors,
        "contributor_tiers": CONTRIBUTOR_TIERS,
        "repo": github_repo(),
        "mcc_names": mcc_names,
        "check_mcc": load_check_mcc(),
        "cards": cards,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(bundle, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    readme = ROOT / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        start, end = "<!-- changes:start -->", "<!-- changes:end -->"
        if start in text and end in text:
            lines = [f"- {c['date']} — {c['card']} — {c['summary']} ({c['source_url']})" for c in changes]
            block = "\n".join(lines) if lines else "- none recorded yet"
            head, rest = text.split(start, 1)
            _, tail = rest.split(end, 1)
            readme.write_text(f"{head}{start}\n{block}\n{end}{tail}", encoding="utf-8")
        cs, ce = "<!-- contributors:start -->", "<!-- contributors:end -->"
        if cs in text and ce in text:
            block = contributors_md(contributors)
            head, rest = text.split(cs, 1)
            _, tail = rest.split(ce, 1)
            readme.write_text(f"{head}{cs}\n{block}\n{ce}{tail}", encoding="utf-8")

    print(f"wrote {OUT.relative_to(ROOT)}: {len(cards)} cards, {len(entries)} ledger entries, {len(mcc_names)} MCC names, {len(changes)} changes, {len(contributors)} contributors")
    for c in cards:
        print(f"  {c['id']:<24} {c['kind']:<9} bonus={len(c['bonus'])} excl_mcc={len(c['excluded_mccs'])} cap={c['bonus_cap']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
