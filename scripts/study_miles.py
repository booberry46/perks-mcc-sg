#!/usr/bin/env python3
"""Compare miles cards on a customer's confirmed OCBC 365 spend.

usage: python3 scripts/study_miles.py [CUSTOMER_A]

Reads sanitised statements only, classifies with the confirmed-MCC ledger
(fail-closed: unconfirmed and fee lines are left out), and prints points/miles
for HSBC Revolution, Citi Rewards (floor and ceiling) and Citi PremierMiles.
Channel (contactless / online) is not on statements: both are upper bounds.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import audit

HSBC_EXCLUDED_NAMES = [
    "PAYPAL", "SKRILL", "SKR", "CARDUP", "SMOOVPAY", "IPAYMY", "GOOGLE ADS",
    "FACEBOOK ADS", "FB ADS", "AMAZON WEB SERVICES", "AWS", "EZ-LINK", "EZ-LINK",
    "TRANSITLINK", "TRANSIT LINK", "NETS FLASHPAY", "YOUTRIP", "AXS", "SAM",
]
CITI_TRAVEL_MCCS = audit._mcc_codes(
    ["3000-3350", "3351-3500", "3501-3999", 4111, 4112, 4789, 4411, 4511,
     4722, 4723, 5962, 7011, 7012, 7512]
)


def load_txns(customer: str):
    card = audit.load_card("ocbc-365")
    offset = audit.load_offset(customer)
    months = defaultdict(list)
    for src in sorted((ROOT / "data/customers" / customer / "sanitised").glob("*.md")):
        m = re.match(r"(\d{4})(\d{2})(\d{2})", src.stem)
        if not m:
            continue
        real_stmt = date(int(m[1]), int(m[2]), int(m[3]))
        shifted = real_stmt + timedelta(days=offset)
        lines = src.read_text(encoding="utf-8").splitlines()
        sections = audit.statement_card_sections(lines)
        target = next((s for s in sections if s[0] == str(card["name"]).upper()), None)
        if target is None:
            continue
        _, start, end = target
        for line in lines[start:end]:
            mt = audit.TXN.match(line)
            if not mt:
                continue
            dd, mm, amt, desc = int(mt[1]), int(mt[2]), float(mt[3].replace(",", "")), mt[4]
            cand = date(shifted.year, mm, dd)
            if cand > shifted + timedelta(days=45):
                cand = cand.replace(year=shifted.year - 1)
            real = cand - timedelta(days=offset)
            months[f"{real.year}-{real.month:02d}"].append((real, amt, desc.strip()))
    return months


def has_name(desc: str, names) -> bool:
    return audit._hits_merchant(desc.upper(), [n.upper() for n in names]) is not None


def main(argv):
    customer = argv[1] if len(argv) > 1 else "CUSTOMER_A"
    ocbc = audit.load_card("ocbc-365")
    ledger = audit.load_ledger()
    hsbc = audit.load_card("hsbc-revolution")
    rw = audit.load_card("citi-rewards")
    pm = audit.load_card("citi-premiermiles")

    hsbc_ex = hsbc["_excluded_mccs"]
    hsbc_elig = set()
    for c in hsbc["eligible_transactions"]["categories"]:
        hsbc_elig |= audit._mcc_codes(c["mccs"])
    rw_store = audit._mcc_codes(rw["eligible_transactions"]["mccs"]["list"])
    rw_ex = rw["_excluded_mccs"]
    rw_ex_names = rw["_excluded_merchants"]
    pm_ex = pm["_excluded_mccs"]
    pm_ex_names = pm["_excluded_merchants"]

    months = load_txns(customer)
    buckets = defaultdict(float)          # 365 bucket -> S$
    totals = defaultdict(float)
    hsbc_pts = 0
    rw_floor = rw_ceil = 0
    pm_miles = 0
    hsbc_base_pts = 0
    month_rows = []

    for mk in sorted(months):
        h_elig = h_qual = 0.0
        rw_floor_m = rw_ceil_m = rw_base_m = 0
        for real, amt, desc in months[mk]:
            if int(mk[:4]) != 2026 or int(mk[5:]) == 12:
                continue  # full calendar months only
            r = audit.classify(desc, ocbc, ledger, on=real)
            if r["kind"] == "unconfirmed":
                buckets["unconfirmed"] += amt
                continue
            if r.get("reason") == "fee/charge":
                buckets["fees"] += amt
                continue
            if r["kind"] == "excluded":
                buckets["excluded_365"] += amt
            elif r["kind"] == "bonus":
                buckets["bonus_365"] += amt
            elif r.get("mcc") == "4900":
                buckets["utilities_4900"] += amt
            else:
                buckets["base_365"] += amt
            buckets["confirmed"] += amt
            mcc = r.get("mcc") or ""
            in_365 = r["kind"] in ("bonus", "base")

            # HSBC Revolution
            h_excl = mcc in hsbc_ex or has_name(desc, HSBC_EXCLUDED_NAMES)
            if not h_excl:
                h_qual += amt
                if mcc in hsbc_elig:
                    h_elig += amt
            # Citi Rewards
            rw_excl = mcc in rw_ex or has_name(desc, rw_ex_names)
            if not rw_excl:
                base = int(amt)
                rw_base_m += base
                if mcc in rw_store:
                    rw_floor_m += base * 9
                if mcc in rw_store or mcc not in CITI_TRAVEL_MCCS:
                    rw_ceil_m += base * 9  # ceiling: assume every non-travel charge is online retail
            # PremierMiles
            if mcc not in pm_ex and not has_name(desc, pm_ex_names):
                pm_miles += int(1.2 * amt)
            if in_365:
                pass
        if int(mk[:4]) != 2026 or int(mk[5:]) == 12:
            continue
        h_elig_f = int(h_elig)
        h_qual_f = int(h_qual)
        h_pts_m = h_qual_f + h_elig_f * 9  # cl. 7.1: 1 base + 9 bonus per S$1 eligible
        hsbc_pts += h_pts_m
        hsbc_base_pts += h_qual_f
        rw_floor += (rw_base_m + min(rw_floor_m, 9000))
        rw_ceil += (rw_base_m + min(rw_ceil_m, 9000))
        month_rows.append((mk, h_qual, h_elig, h_pts_m, rw_base_m, min(rw_floor_m, 9000),
                           min(rw_ceil_m, 9000)))

    print(f"customer {customer}: 2026 Jan-Nov, confirmed only")
    for k in ("bonus_365", "base_365", "utilities_4900", "excluded_365", "fees", "unconfirmed", "confirmed"):
        print(f"  {k:<16} S${buckets[k]:10.2f}")
    print(f"\nHSBC Revolution:  qualifying S${sum(r[1] for r in month_rows):.2f}  "
          f"eligible S${sum(r[2] for r in month_rows):.2f}  points {hsbc_pts}  "
          f"KF {hsbc_pts // 3}  Asia Miles {int(hsbc_pts / 2.5)}")
    print(f"Citi Rewards:     floor points {rw_floor} = {int(rw_floor / 2.5)} miles; "
          f"ceiling points {rw_ceil} = {int(rw_ceil / 2.5)} miles")
    print(f"Citi PremierMiles: {pm_miles} Citi Miles")
    print("\nmonth      hsbc_qual hsbc_elig hsbc_pts  rw_base rw_floor_bonus rw_ceil_bonus")
    for mk, hq, he, hp, rb, rf, rc in month_rows:
        print(f"{mk}  {hq:9.2f} {he:9.2f} {hp:8d} {rb:8d} {rf:13d} {rc:13d}")

    # Allocation: OCBC 365 first.
    # 365 gets all bonus spend (6% / 3%) + utilities (0.25% on 365, 0 elsewhere)
    # + base spend only enough to reach the S$800 min spend. Filler is taken from
    # base spend that earns least elsewhere (not HSBC-eligible, not Citi store).
    # Excess goes to the next card: CIMB World Mastercard or a miles card.
    cimb = audit.load_card("cimb-world-mastercard")
    cimb_elig = set()
    for cat in cimb.get("eligible_categories") or []:
        cimb_elig |= audit._mcc_codes(cat.get("mccs") or [])

    excess_total = 0.0
    cb_total = 0.0
    ex = defaultdict(float)
    print("\nmonth      365_bonus  365_util  filler  365_tot  gap800  excess  cimb_tier  cimb_cb")
    for mk in sorted(months):
        if int(mk[:4]) != 2026 or int(mk[5:]) == 12:
            continue
        bonus, util, base_rows = [], [], []
        for real, amt, desc in months[mk]:
            r = audit.classify(desc, ocbc, ledger, on=real)
            if r["kind"] == "unconfirmed" or r.get("reason") == "fee/charge":
                continue
            if r["kind"] == "excluded":
                continue
            if r["kind"] == "bonus":
                bonus.append((amt, r["rate"]))
            elif r.get("mcc") == "4900":
                util.append(amt)
            else:
                base_rows.append((amt, desc, r.get("mcc") or ""))
        b_sum, u_sum = sum(a for a, _ in bonus), sum(util)
        r_sum = sum(a for a, _, _ in base_rows)
        need = max(0.0, 800 - (b_sum + u_sum))
        filler = min(r_sum, need)
        total_365 = b_sum + u_sum + filler
        gap = max(0.0, 800 - (b_sum + u_sum + r_sum))
        excess_amt = r_sum - filler
        excess_total += excess_amt
        cb_total += min(sum(a * rate for a, rate in bonus), 160) + (u_sum + filler) * 0.0025

        # filler from the lowest-value base rows first
        def elsewhere(row):
            amt, desc, mcc = row
            h = 0 if (mcc in hsbc_ex or has_name(desc, HSBC_EXCLUDED_NAMES)) else (10 if mcc in hsbc_elig else 1)
            return h
        ordered = sorted(base_rows, key=elsewhere)
        rem = filler
        excess_rows = []
        for row in ordered:
            amt, desc, mcc = row
            if rem > 0:
                take = min(amt, rem)
                rem -= take
                left = amt - take
            else:
                left = amt
            if left > 0:
                excess_rows.append((left, desc, mcc))

        h_qual_m = h_elig_m = 0.0
        rw_base_m = rw_floor_m = rw_ceil_m = 0
        cimb_elig_m = cimb_other_m = 0.0
        for amt, desc, mcc in excess_rows:
            if mcc not in hsbc_ex and not has_name(desc, HSBC_EXCLUDED_NAMES):
                h_qual_m += amt
                if mcc in hsbc_elig:
                    h_elig_m += amt
            if mcc not in rw_ex and not has_name(desc, rw_ex_names):
                base = int(amt)
                rw_base_m += base
                if mcc in rw_store:
                    rw_floor_m += base * 9
                if mcc in rw_store or mcc not in CITI_TRAVEL_MCCS:
                    rw_ceil_m += base * 9
            if mcc not in pm_ex and not has_name(desc, pm_ex_names):
                ex["pm"] += int(1.2 * amt)
            if mcc in cimb_elig:
                cimb_elig_m += amt
            else:
                cimb_other_m += amt
        ex["spend"] += excess_amt
        ex["hsbc_pts"] += int(h_qual_m) + 9 * int(h_elig_m)
        ex["hsbc_elig"] += h_elig_m
        ex["rw_floor"] += rw_base_m + min(rw_floor_m, 9000)
        ex["rw_ceil"] += rw_base_m + min(rw_ceil_m, 9000)
        posted = cimb_elig_m + cimb_other_m
        if posted >= 1000:
            tier, e_rate, o_rate = ">=1000", 0.02, 0.01
        elif posted >= 500:
            tier, e_rate, o_rate = ">=500", 0.01, 0.01
        else:
            tier, e_rate, o_rate = "<500", 0.01, 0.0
        cimb_cb = cimb_elig_m * e_rate + cimb_other_m * o_rate
        ex["cimb_cb"] += cimb_cb
        ex["cimb_gate_months"] += 1 if posted >= 500 else 0
        print(f"{mk}  {b_sum:10.2f} {u_sum:10.2f} {filler:7.2f} {total_365:8.2f} {gap:7.2f} "
              f"{excess_amt:7.2f}  {tier:>8}  {cimb_cb:7.2f}")

    print(f"\n365 cashback (confirmed, min spend assumed met) S${cb_total:.2f}")
    print(f"excess S${ex['spend']:.2f}: HSBC {ex['hsbc_pts']:.0f} pts (eligible S${ex['hsbc_elig']:.2f}; "
          f"KF {ex['hsbc_pts'] / 3:.0f}, AM {ex['hsbc_pts'] / 2.5:.0f}); "
          f"Citi Rewards floor {ex['rw_floor']:.0f} pts = {ex['rw_floor'] / 2.5:.0f} mi, "
          f"ceiling {ex['rw_ceil']:.0f} pts = {ex['rw_ceil'] / 2.5:.0f} mi; "
          f"PremierMiles {ex['pm']:.0f} mi; "
          f"CIMB S${ex['cimb_cb']:.2f} (gate >=S$500 in {ex['cimb_gate_months']:.0f} months)")


if __name__ == "__main__":
    main(sys.argv)
