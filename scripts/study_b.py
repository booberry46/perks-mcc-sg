#!/usr/bin/env python3
"""Tailored miles study for CUSTOMER_B on her 2026 Jun-Dec statements.

usage: .venv/bin/python scripts/study_b.py

Reads data/customers/CUSTOMER_B/sanitised/ only, plus the card rule files
(data/cards/*.yaml) and the confirmed-MCC ledger (data/mcc/merchants.yaml).
A descriptor with no ledger entry earns base rate on flat-rate cards (validated
against the Citi PremierMiles statements) and no bonus anywhere.

Rules cited in studies/customer-b-miles-2026-12.md; run prints the evidence.
"""
from __future__ import annotations

import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import audit
import statements
from study_miles import CITI_TRAVEL_MCCS, HSBC_EXCLUDED_NAMES

CUSTOMER = "CUSTOMER_B"
MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
FULL = MONTHS[:-1]          # six full calendar months
PARTIAL = MONTHS[-1]        # December: statements run to 8-15 Dec
PTS = 2.5                   # HSBC Reward Points / Citi ThankYou Points per mile
TRIP = {"MYR", "THB", "IDR", "VND"}


def fl(x: float) -> int:
    return math.floor(x + 1e-9)


def blocks(a: float) -> int:
    return int(a // 5)


@dataclass
class Txn:
    real: date
    month: str
    amt: float
    desc: str
    card: str
    fx: bool
    ccy: str | None
    mcc: str | None
    fee: bool
    src: str


def load_txns() -> list[Txn]:
    ledger = audit.load_ledger()
    entries = ledger.get("entries") or []
    out = []
    for t in statements.load(CUSTOMER):
        if t["real"] < date(2026, 6, 1):
            continue
        desc = re.sub(r"\s+", " ", t["desc"]).strip().upper()
        entry = audit._find_entry(desc, entries)
        mcc = f"{int(entry['mcc']):04d}" if entry else None
        card = {"Cashback credit card": "Trust Freedom",
                "Freedom credit card": "Trust Freedom"}.get(t["card"], t["card"])
        ccy = (t.get("fx_ccy") or "").upper() or None
        if ccy == "WON":
            ccy = "KRW"
        out.append(Txn(t["real"], t["real"].strftime("%Y-%m"), t["amount"], desc, card,
                       bool(t.get("fx")), ccy, mcc, False, t.get("source", "")))
    out.sort(key=lambda x: (x.month, x.real))
    return out


# ---------------------------------------------------------------- card rules

UOB_STD = audit._mcc_codes([
    "4829", "4900", "5199", "5960", "5965", "5993", "6012", "6050", "6051",
    "6211", "6300", "6513", "6529", "6530", "6534", "6540", "7349", "7511",
    "7523", "7995", "8062", "8211", "8220", "8241", "8244", "8249", "8299",
    "8398", "8651", "8661", "8699", "8999", "9211", "9222", "9223", "9311",
    "9399", "9402", "9405"])
UOB_NAMES = ["AXS", "AMAZE", "EZ LINK", "EZ-LINK", "FLASHPAY", "PAYPAL", "YOUTRIP",
             "IPAYMY", "RWS-LEVY", "SMOOVE PAY", "SINGPOST-SAM", "RAZERPAY",
             "NORWDS", "OANDA", "PLUS500", "SKRILL", "SAXO", "CITY INDEX", "TRANSIT"]
TRUST_MCCS = audit._mcc_codes([
    "4900", "6513", "7349", "4829", "5960", "6010", "6011", "6012", "6051",
    "6211", "6300", "6540", "7995", "8211", "8220", "8241", "8244", "8249",
    "8299", "8398", "8651", "8661", "9211", "9222", "9223", "9311", "9399",
    "9402", "9405", "7299", "7399", "8999"])
TRUST_NAMES = ["AXS", "SAM"]
DBS_WW_MCCS = audit._mcc_codes([
    "0763", "4784", "4829", "4900", "5047", "5199", "5960", "5993", "6010",
    "6011", "6012", "6051", "6050", "6211", "6300", "6381", "6399", "6513",
    "6529", "6530", "6534", "6540", "7261", "7276", "7311", "7322", "7339",
    "7349", "7372", "7375", "7393", "7399", "7511", "7523", "7995", "8062",
    "8111", "8211", "8299", "8398", "8651", "8661", "8699", "8911", "8931",
    "8999", "9211", "9405"])
DBS_NAMES = ["AMAZE", "AXS", "CARDUP", "EZ-LINK", "EZ LINK", "IPAYMY", "SAM",
             "SHOPEEPAY", "SMOOVPAY", "TRANSIT", "YOUTRIP"]
OCBC_N90_MCCS = audit._mcc_codes([
    "4784", "4829", "4900", "5047", "5199", "5960", "5993", "6010", "6012",
    "6051", "6211", "6300", "6513", "6540", "7349", "7523", "7995", "8062",
    "8211", "8220", "8241", "8244", "8249", "8299", "8398", "8651", "8661",
    "8675", "8699", "9211", "9222", "9223", "9311", "9399", "9402", "9405"])
OCBC_N90_NAMES = ["AXS", "SAM", "EZ-LINK", "EZ LINK", "TRANSIT LINK", "SHOPEEPAY"]
KF_MCCS = UOB_STD | {"6399", "8011", "8099"}

# Maybank XL Rewards Card: XL T&C eff. 1 Dec 2025 cl. 1.1 (10X categories: Dine,
# Shop, Travel, Play, Foreign Spend), cl. 3.1 (min S$500 Eligible Transactions per
# calendar month), cl. 3.3 (Bonus 10X capped at 10,000 TREATS Points per calendar
# month = S$1,110 of S$5 blocks at 45 bonus pts per block), cl. 4.1 (S$5 blocks per
# transaction, rounded down), cl. 4.6 exclusions (eNETS, government payments, ...);
# TREATS T&C eff. 9 Oct 2026 cl. 2.1(a) (5 pts per S$5 base = 1 pt per S$),
# cl. 2.2(a) MCC 9399 Government Services not eligible. 10X = 10 pts per S$ = 4 mpd
# (2.5 TREATS points per mile per product page; study citi-maybank.md).
XL_CAT_MCCS = audit._mcc_codes([
    "5811", "5812", "5814", "5462",
    "5262", "5310", "5311", "5331", "5399", "5621", "5631", "5651", "5655",
    "5661", "5691", "5699", "5941",
    "3000-3308", "4511", "4722", "7011",
    "4899", "5813", "5815", "7832", "7993", "7994"])
XL_EXCL_MCCS = audit._mcc_codes([
    "4829", "4900", "5960", "6010", "6011", "6012", "6050", "6051", "6211",
    "6300", "6381", "6399", "6529", "6530", "6534", "6540", "6543", "7349",
    "7511", "7523", "7995", "8398", "8651", "8661", "9211", "9222", "9223",
    "9311", "9399", "9402", "9405"])
XL_NAMES = ["ENETS", "NETS", "AXS", "SAM", "EZ-LINK", "EZ LINK", "FLASHPAY",
            "SIMPLYGO", "TRANSIT", "SKRILL", "SKR*", "RAZERPAY", "YOUTRIP",
            "OANDA", "PLUS500", "SGEBIZ", "SINGAPORE E-BUSINESS", "SINGTEL DASH"]

# UOB Preferred Visa (formerly Preferred Platinum Visa), T&C Ver 3.0 (10 Mar 2026):
# cl. 1(a)(ix) Selected Online Transactions MCC list; cl. 2(a) 10X online, 2(c) 10X
# mobile contactless, 2(e) base 1X; cl. 3(c) bonus UNI$ capped at 1,080 per category
# per calendar month (= 120 blocks of S$5 = S$600).
PREF_ONLINE_MCCS = audit._mcc_codes([
    "4816", "5262", "5306", "5309", "5310", "5311", "5331", "5399", "5611",
    "5621", "5631", "5641", "5651", "5661", "5691", "5699", "5732-5735",
    "5912", "5942", "5944-5949", "5964", "5966-5970", "5992", "5999",
    "5811", "5812", "5814", "5333", "5411", "5441", "5462", "5499", "8012",
    "9751", "7278", "7832", "7841", "7922", "7991", "7996", "7998-7999"])
PREF_TAP_REMOTE = set(CITI_TRAVEL_MCCS) | {"4121", "4899", "5818"}

CATS = {
    "dining": [5811, 5812, 5814, 5499],
    "fashion": [5311, 5611, 5621, 5631, 5651, 5655, 5661, 5691, 5699, 5948],
    "family": [5411, 5641],
    "transport": [4111, 4121, 4789, 5541, 5542],
    "beauty_wellness": [5912, 5977, 7230, 7231, 7298, 7297],
    "entertainment": [5813, 7832, 7922],
    "travel": ["3000-3350", "3351-3500", "3501-3999", 4511, 4722, 4723, 5962,
               7011, 7012, 7512],
}
CAT_MCCS = {k: audit._mcc_codes(v) for k, v in CATS.items()}


@dataclass
class Card:
    id: str
    name: str
    fee: float
    waived_y1: bool
    fx_fee: float | None
    caps: dict
    offer: object   # (txn, month_ctx) -> [(rate_mpd, cap_key | None)]
    earn: object    # (txns, month_ctx) -> miles


def ex_fn(mccs, names=()):
    def f(t):
        if t.mcc is not None and t.mcc in mccs:
            return True
        return bool(names) and audit._hits_merchant(t.desc, list(names)) is not None
    return f


def mk_cards() -> dict[str, Card]:
    pm = audit.load_card("citi-premiermiles")
    rw = audit.load_card("citi-rewards")
    hsbc = audit.load_card("hsbc-revolution")
    hsbc_elig = set()
    for cat in hsbc["eligible_transactions"]["categories"]:
        hsbc_elig |= audit._mcc_codes(cat["mccs"])
    rw_store = audit._mcc_codes(rw["eligible_transactions"]["mccs"]["list"])
    ex_pm = ex_fn(pm["_excluded_mccs"], pm["_excluded_merchants"])
    ex_rw = ex_fn(rw["_excluded_mccs"], rw["_excluded_merchants"])
    ex_hsbc = ex_fn(hsbc["_excluded_mccs"], HSBC_EXCLUDED_NAMES)
    ex_trust = ex_fn(TRUST_MCCS, TRUST_NAMES)
    ex_uob = ex_fn(UOB_STD, UOB_NAMES)
    ex_dbs = ex_fn(DBS_WW_MCCS, DBS_NAMES)
    ex_n90 = ex_fn(OCBC_N90_MCCS, OCBC_N90_NAMES)
    ex_kf = ex_fn(KF_MCCS, UOB_NAMES)
    ex_xl = ex_fn(XL_EXCL_MCCS, XL_NAMES)

    def by_month(ts):
        d = defaultdict(list)
        for t in ts:
            d[t.month].append(t)
        return d

    cards: dict[str, Card] = {}

    cards["trust"] = Card(
        "trust", "Trust Freedom (Miles mode)", 0.0, True, 0.0, {},
        lambda t, mc: [] if ex_trust(t) else [(1.3, None)],
        lambda ts, mc: sum(blocks(t.amt) * 6.5 for t in ts))

    cards["citi_pm"] = Card(
        "citi_pm", "Citi PremierMiles", 196.20, False, 0.0325, {},
        lambda t, mc: [] if ex_pm(t) else [(2.2 if t.fx else 1.2, None)],
        lambda ts, mc: sum(fl((2.2 if t.fx else 1.2) * t.amt) for t in ts))

    cards["hsbc_rev"] = Card(
        "hsbc_rev", "HSBC Revolution (Asia Miles)", 0.0, True, 0.0325, {"bonus": 1000},
        lambda t, mc: [] if ex_hsbc(t)
        else [(10 / PTS if t.mcc in hsbc_elig else 1 / PTS, "bonus" if t.mcc in hsbc_elig else None)],
        lambda ts, mc: sum((fl(sum(t.amt for t in mts))
                            + 9 * min(fl(sum(t.amt for t in mts if t.mcc in hsbc_elig)), 1000))
                           for mts in by_month(ts).values()) / PTS)

    def mk_rw(cid, name, online):
        def elig(t):
            return t.mcc in rw_store or (online and t.mcc is not None
                                         and int(t.mcc) not in CITI_TRAVEL_MCCS)

        def earn(ts, mc):
            pts = 0.0
            for mts in by_month(ts).values():
                pts += sum(fl(t.amt) for t in mts) + min(9 * sum(fl(t.amt) for t in mts if elig(t)), 9000)
            return pts / PTS
        return Card(cid, name, 196.20, True, 0.0325, {"bonus": 1000},
                    lambda t, mc: [] if ex_rw(t)
                    else [(4.0 if elig(t) else 0.4, "bonus" if elig(t) else None)], earn)

    cards["citi_rw_floor"] = mk_rw("citi_rw_floor", "Citi Rewards (store MCCs only)", False)
    cards["citi_rw_ceil"] = mk_rw("citi_rw_ceil", "Citi Rewards (all non-travel online)", True)

    def dbs_earn(ts, mc):
        miles = 0.0
        for mts in by_month(ts).values():
            lb = sum(blocks(t.amt) for t in mts if not t.fx)
            fb = sum(blocks(t.amt) for t in mts if t.fx)
            pts = lb + 3 * fb + min(9 * lb, 1800) + min(7 * fb, 1400)
            miles += 2 * pts
        return miles

    cards["dbs_ww"] = Card(
        "dbs_ww", "DBS Woman's World (online ceiling)", 196.20, False, 0.0325, {"online": 1000},
        lambda t, mc: [] if ex_dbs(t) else [(4.0, "online")], dbs_earn)

    def pref_earn(tap):
        def earn(ts, mc):
            miles = 0.0
            for mts in by_month(ts).values():
                base = sum(blocks(t.amt) for t in mts)
                onl = sum(blocks(t.amt) for t in mts
                          if t.mcc in PREF_ONLINE_MCCS and not ex_uob(t))
                bonus = 9 * min(onl, 120)
                if tap:
                    tch = sum(blocks(t.amt) for t in mts
                              if t.mcc is not None and t.mcc not in PREF_ONLINE_MCCS
                              and t.mcc not in PREF_TAP_REMOTE and not ex_uob(t))
                    bonus += 9 * min(tch, 120)
                miles += 2 * (base + bonus)
            return miles
        return earn

    def pref_offer(tap):
        def offer(t, mc):
            if ex_uob(t):
                return []
            if t.mcc in PREF_ONLINE_MCCS:
                return [(4.0, "onl")]
            if tap and t.mcc is not None and t.mcc not in PREF_TAP_REMOTE:
                return [(4.0, "tch")]
            return [(0.4, None)]
        return offer

    cards["pref_online"] = Card(
        "pref_online", "UOB Preferred Visa (online only)", 196.20, True, 0.0325,
        {"onl": 600}, pref_offer(False), pref_earn(False))
    cards["pref_tap"] = Card(
        "pref_tap", "UOB Preferred Visa (online + phone tap)", 196.20, True, 0.0325,
        {"onl": 600, "tch": 600}, pref_offer(True), pref_earn(True))

    def pref_both_earn(ts, mc):
        """Ceiling: an online-list MCC can be paid on a website (online bucket) or
        tapped in store with the phone (contactless bucket); list overflow can use
        spare contactless capacity."""
        miles = 0.0
        for mts in by_month(ts).values():
            base = sum(blocks(t.amt) for t in mts)
            onl = sum(blocks(t.amt) for t in mts if t.mcc in PREF_ONLINE_MCCS and not ex_uob(t))
            tch = sum(blocks(t.amt) for t in mts
                      if t.mcc is not None and t.mcc not in PREF_ONLINE_MCCS
                      and t.mcc not in PREF_TAP_REMOTE and not ex_uob(t))
            ob = min(onl, 120)
            tb = min(tch, 120)
            tb += min(max(onl - 120, 0), 120 - tb)
            miles += 2 * (base + 9 * (ob + tb))
        return miles

    def pref_both_offer(t, mc):
        if ex_uob(t):
            return []
        if t.mcc in PREF_ONLINE_MCCS:
            return [(4.0, "onl"), (4.0, "tch")]
        if t.mcc is not None and t.mcc not in PREF_TAP_REMOTE:
            return [(4.0, "tch")]
        return [(0.4, None)]

    cards["pref_both"] = Card(
        "pref_both", "UOB Preferred Visa (online + tap, both buckets)", 196.20, True, 0.0325,
        {"onl": 600, "tch": 600}, pref_both_offer, pref_both_earn)

    cards["ocbc_n90"] = Card(
        "ocbc_n90", "OCBC 90°N", 196.20, True, None, {},
        lambda t, mc: [] if (ex_n90(t) or t.mcc in ("4111", "4131"))
        else [(2.1 if t.fx else 1.3, None)],
        lambda ts, mc: sum(blocks(t.amt) * (10.5 if t.fx else 6.5) for t in ts))

    cards["hsbc_t1"] = Card(
        "hsbc_t1", "HSBC TravelOne", 196.20, False, 0.0325, {},
        lambda t, mc: [] if ex_hsbc(t) else [(2.4 if t.fx else 1.2, None)],
        lambda ts, mc: sum(fl((6 if t.fx else 3) * t.amt + 0.5) for t in ts) / PTS)

    cards["prvi"] = Card(
        "prvi", "UOB PRVI Miles", 261.60, True, 0.0325, {},
        lambda t, mc: [] if ex_uob(t)
        else [(3.0 if (t.fx and t.ccy in TRIP) else 2.4 if t.fx else 1.4, None)],
        lambda ts, mc: sum(2 * fl((3.0 if (t.fx and t.ccy in TRIP) else 2.4 if t.fx else 1.4) / 2 * t.amt)
                           for t in ts))

    cards["uob_kf"] = Card(
        "uob_kf", "KrisFlyer UOB (base; S$1,000 SIA gate not met)", 196.20, True, 0.0325, {},
        lambda t, mc: [] if ex_kf(t) else [(1.2, None)],
        lambda ts, mc: sum(blocks(t.amt) * 6 for t in ts))

    # UOB Visa Signature: overseas bucket needs >= S$1,000 FCY per statement period
    def vs_offer(t, mc):
        if ex_uob(t):
            return []
        if t.amt > 0 and t.fx and mc["fcy"] >= 1000:
            return [(4.0, "fcy")]
        return [(0.4, None)]

    def vs_earn(ts, mc):
        miles = 0.0
        for mts in by_month(ts).values():
            fx_amt = sum(t.amt for t in mts if t.fx)
            if fx_amt >= 1000:
                fx_uni = sum(fl(2.0 * t.amt) for t in mts if t.fx)
                loc_uni = sum(fl(0.2 * t.amt) for t in mts if not t.fx)
                miles += 2 * (min(fx_uni, 2400) + loc_uni)
            else:
                miles += 2 * sum(fl(0.2 * t.amt) for t in mts)
        return miles

    cards["uob_vs"] = Card("uob_vs", "UOB Visa Signature (overseas)", 218.0, True, 0.0325,
                           {"fcy": 1200}, vs_offer, vs_earn)

    def mk_ladys(cat="dining", savings=True, cid=None, name=None):
        cm = CAT_MCCS[cat]

        def offer(t, mc):
            if ex_uob(t):
                return []
            if t.amt > 0 and t.mcc in cm:
                return [(6.0 if savings else 4.0, "cat")]
            return [(0.4, None)]

        def earn(ts, mc):
            uni = 0.0
            for mts in by_month(ts).values():
                allb = sum(blocks(t.amt) for t in mts)
                cb = sum(blocks(t.amt) for t in mts if t.mcc in cm)
                uni += allb + min(9 * cb, 1800) + (min(5 * cb, 1000) if savings else 0)
            return 2 * uni
        return Card(cid or f"ladys_{cat}", name or f"UOB Lady's ({cat}{' +5X savings' if savings else ''})",
                    196.20, True, 0.0325, {"cat": 1000}, offer, earn)

    cards["ladys_dining"] = mk_ladys("dining", True)
    cards["ladys_dining_nosav"] = mk_ladys("dining", False)

    def mk_solitaire(c1, c2):
        m1, m2 = CAT_MCCS[c1], CAT_MCCS[c2]

        def offer(t, mc):
            if ex_uob(t):
                return []
            if t.amt > 0 and t.mcc in m1:
                return [(4.0, "cat1")]
            if t.amt > 0 and t.mcc in m2:
                return [(4.0, "cat2")]
            return [(0.4, None)]

        def earn(ts, mc):
            uni = 0.0
            for mts in by_month(ts).values():
                allb = sum(blocks(t.amt) for t in mts)
                b1 = sum(blocks(t.amt) for t in mts if t.mcc in m1)
                b2 = sum(blocks(t.amt) for t in mts if t.mcc in m2)
                uni += allb + min(9 * b1, 1350) + min(9 * b2, 1350)
            return 2 * uni
        return Card(f"sol_{c1}_{c2}", f"UOB Lady's Solitaire ({c1} + {c2})", 414.20, True, 0.0325,
                    {"cat1": 750, "cat2": 750}, offer, earn)

    # Maybank XL Rewards: 10X (4 mpd) on Dine/Shop/Travel/Play MCCs and any foreign
    # spend, bonus capped at 10,000 TREATS pts per calendar month; base 1X (0.4 mpd)
    # otherwise; min S$500 eligible per calendar month or bonus is lost (cl. 3.2).
    def xl_offer(t, mc):
        if ex_xl(t):
            return []
        if t.fx or (t.mcc is not None and t.mcc in XL_CAT_MCCS):
            return [(4.0, "bonus")]
        return [(0.4, None)]

    def xl_earn(ts, mc):
        miles = 0.0
        for mts in by_month(ts).values():
            elig = [t for t in mts if t.amt > 0 and not ex_xl(t)]
            b_all = sum(blocks(t.amt) for t in elig)
            b_cat = sum(blocks(t.amt) for t in elig
                        if t.fx or (t.mcc is not None and t.mcc in XL_CAT_MCCS))
            pts = 5 * b_all
            if sum(t.amt for t in elig) >= 500:
                pts += min(45 * b_cat, 10000)     # 9X bonus, 10,000 pts/month cap
            miles += pts / 2.5
        return miles

    cards["maybank_xl"] = Card(
        "maybank_xl", "Maybank XL Rewards", 87.20, True, 0.0325, {"bonus": 1110.0},
        xl_offer, xl_earn)

    cards["_mk_ladys"] = mk_ladys
    cards["_mk_solitaire"] = mk_solitaire
    return cards


# ---------------------------------------------------------------- allocation

def month_ctx(txns):
    ctx = defaultdict(lambda: {"fcy": 0.0})
    for t in txns:
        if t.amt > 0 and t.fx:
            ctx[t.month]["fcy"] += t.amt
    return ctx


def allocate(txns, cards, ctx):
    """Greedy: each charge goes to the card offering the highest rate while its
    monthly cap has room. A charge that straddles a cap is split: the capped
    part stays, the rest is re-offered to the next card. Exact earn rules are
    applied afterwards."""
    assigned = defaultdict(list)
    rem = {}
    cur = None
    for t0 in sorted(txns, key=lambda x: (x.month, x.real)):
        if t0.month != cur:
            cur = t0.month
            rem = {(c.id, k): v for c in cards for k, v in c.caps.items()}
        t = t0
        while True:
            opts = []
            for ci, c in enumerate(cards):
                for rate, key in c.offer(t, ctx[t.month]):
                    if key is not None and rem.get((c.id, key), 0) <= 0:
                        continue
                    opts.append((-rate, ci, c.id, key))
            if not opts:
                break
            opts.sort()
            neg, ci, cid, key = opts[0]
            if key is not None and rem[(cid, key)] < t.amt:
                part = replace(t, amt=rem[(cid, key)])
                assigned[cid].append(part)
                rem[(cid, key)] = 0
                t = replace(t, amt=t.amt - part.amt)
                continue
            assigned[cid].append(t)
            if key is not None:
                rem[(cid, key)] -= t.amt
            break
    return assigned


def run(txns, cards, ctx):
    a = allocate(txns, cards, ctx)
    per = {c.id: c.earn(a.get(c.id, []), None) for c in cards}
    used = {c.id: sum(t.amt for t in a.get(c.id, [])) for c in cards}
    return sum(per.values()), per, used


# ---------------------------------------------------------------- report

CITI_PRINTED = {
    "7. Jul_Citibank_miles.md": (536, 0),
    "8. Aug_Citibank.md": (959, 0),
    "9. Sep_Citibank.md": (8080, 492),
    "10. Oct_Citibank.md": (4646, 0),
    "11. Nov_Ciitibank.md": (4141, 0),
    "12. Dec_Citibank.md": (9655, 0),
}
LADYS_PRINTED = [350, 2137, 3009, 3056, 2888, 2388]      # Jul..Dec statements
LADYS_SAVINGS = [0, 0, 1000, 1000, 1000, 925]            # savings 5X line printed


def main():
    txns = load_txns()
    cards = mk_cards()
    ctx = month_ctx(txns)
    full = [t for t in txns if t.month in FULL]
    dec = [t for t in txns if t.month == PARTIAL]

    # ---- data
    print("== spend, Jun-Dec 2026 (sanitised statements; fees filtered by parser)")
    for m in MONTHS:
        ts = [t for t in txns if t.month == m]
        print(f"  {m}  spend {sum(t.amt for t in ts):9.2f}  n {len(ts):3d}  "
              f"refunds {sum(t.amt for t in ts if t.amt < 0):8.2f}  "
              f"FCY {sum(t.amt for t in ts if t.fx and t.amt > 0):8.2f}  "
              f"fcy>=1000: {'yes' if ctx[m]['fcy'] >= 1000 else 'no'}")
    tot = sum(t.amt for t in txns)
    conf = sum(t.amt for t in txns if t.mcc is not None)
    print(f"  total {tot:.2f}  confirmed-MCC {conf:.2f} ({conf / tot:.0%})  unconfirmed {tot - conf:.2f}")
    bycard = defaultdict(float)
    for t in txns:
        bycard[t.card] += t.amt
    print("  by card: " + "  ".join(f"{k} {v:.2f}" for k, v in sorted(bycard.items(), key=lambda x: -x[1])))
    byccy = defaultdict(float)
    for t in txns:
        if t.fx and t.amt > 0:
            byccy[t.ccy] += t.amt
    print("  FCY by currency: " + "  ".join(f"{k} {v:.2f}" for k, v in sorted(byccy.items(), key=lambda x: -x[1])))

    # ---- actual rewards printed on the statements
    print("\n== rewards printed on her statements (Jul-Dec 2026)")
    print("  Citi PremierMiles: earned " + "+".join(str(e + b) for e, b in CITI_PRINTED.values())
          + f" = {sum(e + b for e, b in CITI_PRINTED.values())} Citi Miles")
    print(f"  UOB Lady's: UNI$ {sum(LADYS_PRINTED)} = {2 * sum(LADYS_PRINTED)} miles (UNI$1 = 2 miles)")
    print(f"  Lady's savings 5X lines: {LADYS_SAVINGS} = {sum(LADYS_SAVINGS)} UNI$")
    print("  Trust Freedom cashback credits: S$122.26; UOB Absolute cashback credits: S$104.50; "
          "UOB One cash rebate: S$0.00")

    # ---- validation
    print("\n== validation: Citi PremierMiles model vs printed (earned + bonus)")
    bysrc = defaultdict(float)
    for t in txns:
        if t.card == "Citi PremierMiles":
            o = cards["citi_pm"].offer(t, None)
            if o:
                bysrc[t.src] += fl(o[0][0] * t.amt)
    ok = True
    for src, (earned, bonus) in CITI_PRINTED.items():
        printed = earned + bonus
        model = bysrc.get(src, 0.0)
        diff = model - printed
        ok &= abs(diff) <= max(10, 0.01 * printed)
        print(f"  {src:26s} printed {printed:6d}  model {model:7.0f}  diff {diff:+5.0f}  "
              f"{'ok' if abs(diff) <= max(10, 0.01 * printed) else 'FAIL'}")
    ct = sum(bysrc.values())
    ok &= abs(ct - 28509) <= 0.01 * 28509
    print(f"  total model {ct:.0f} vs statement balance 28509 ({ct / 28509 - 1:+.2%})")
    assert ok, "Citi PremierMiles model outside 1% of the printed miles"

    ladys = [t for t in txns if t.card == "LADY'S CARD"]
    base_blocks = sum(blocks(t.amt) for t in ladys)
    print(f"\n  Lady's base blocks from txns {base_blocks} (statement identity: "
          f"{sum(LADYS_PRINTED)} = {base_blocks} base + {sum(LADYS_PRINTED) - base_blocks - sum(LADYS_SAVINGS)} bonus "
          f"+ {sum(LADYS_SAVINGS)} savings)")
    assert base_blocks == 1608 and sum(LADYS_PRINTED) == 13828, "Lady's UNI$ identity broken"
    assert abs(sum(LADYS_SAVINGS) - 3925) == 0
    assert abs(tot - 53910.35) < 0.01

    # ---- standalone: one card for all spend
    print("\n== one card for everything (all her Jun-Dec spend; gross of refunds unless noted)")
    print(f"  {'card':45s} {'Jun-Nov':>9s} {'per mo':>8s} {'Dec':>8s} {'/S$':>6s} {'y1 fee':>7s} {'y2 fee':>7s} {'FX fee':>7s}")
    for cid in ["trust", "citi_pm", "hsbc_rev", "citi_rw_floor", "citi_rw_ceil", "dbs_ww",
                "ocbc_n90", "hsbc_t1", "prvi", "uob_kf", "uob_vs", "ladys_dining",
                "ladys_dining_nosav"]:
        c = cards[cid]
        fn, _, _ = run(full, [c], ctx)
        dn, _, _ = run(dec, [c], ctx)
        spend = sum(t.amt for t in full)
        print(f"  {c.name:45s} {fn:9.0f} {fn / 6:8.0f} {dn:8.0f} {fn / spend:6.2f} "
              f"{0 if c.waived_y1 else c.fee:7.2f} {c.fee:7.2f} "
              f"{('%.2f%%' % (100 * c.fx_fee)) if c.fx_fee is not None else 'n/a':>7s}")

    # ---- Lady's category choice
    print("\n== UOB Lady's category choice (all spend; stack = Lady's(cat) + HSBC Rev + Citi Rewards floor + Trust)")
    for cat in CATS:
        cm = CAT_MCCS[cat]
        conf_cat = sum(t.amt for t in full if t.mcc in cm)
        lad = cards["_mk_ladys"](cat, True)
        base = [lad, cards["hsbc_rev"], cards["citi_rw_floor"], cards["trust"]]
        tot_m, per, _ = run(full, base, ctx)
        print(f"  {cat:16s} confirmed spend in category S${conf_cat:9.2f}  stack miles {tot_m:8.0f}  "
              f"(Lady's alone {per[lad.id]:7.0f})")
    print("  per-month confirmed category spend (Jun..Dec):")
    for cat in CATS:
        cm = CAT_MCCS[cat]
        row = " ".join(f"{sum(t.amt for t in txns if t.month == m and t.mcc in cm):7.0f}" for m in MONTHS)
        print(f"  {cat:16s} {row}")

    # ---- Solitaire: dining + second category
    print("\n== UOB Lady's Solitaire: dining + second category (stack = Solitaire + HSBC Rev + Citi RW floor + Trust)")
    for cat in ["fashion", "family", "beauty_wellness", "transport", "travel", "entertainment"]:
        sol = cards["_mk_solitaire"]("dining", cat)
        tot_m, per, _ = run(full, [sol, cards["hsbc_rev"], cards["citi_rw_floor"], cards["trust"]], ctx)
        print(f"  dining + {cat:16s} stack miles {tot_m:8.0f}  (Solitaire alone {per[sol.id]:7.0f})")

    # ---- stacks
    print("\n== stacks (Jun-Nov 6 full months / Dec partial)")
    C = cards
    stacks = [
        ("concept: Lady's dining + Citi PM",
         [C["ladys_dining"], C["citi_pm"]]),
        ("Lady's dining + Trust miles",
         [C["ladys_dining"], C["trust"]]),
        ("Lady's dining + HSBC Rev + Trust",
         [C["ladys_dining"], C["hsbc_rev"], C["trust"]]),
        ("Lady's dining + HSBC Rev + Citi RW floor + Trust",
         [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_floor"], C["trust"]]),
        ("Lady's dining + HSBC Rev + Citi RW floor + Citi PM",
         [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_floor"], C["citi_pm"]]),
        ("Lady's dining + HSBC Rev + Citi RW floor + PRVI",
         [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_floor"], C["prvi"]]),
        ("Lady's dining + HSBC Rev + Citi RW floor + DBS WW + Trust",
         [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_floor"], C["dbs_ww"], C["trust"]]),
        ("Lady's dining + HSBC Rev + Citi RW ceil + DBS WW + VS + Trust (upper bound)",
         [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_ceil"], C["dbs_ww"], C["uob_vs"], C["trust"]]),
        ("Solitaire dining+fashion + HSBC Rev + Citi RW floor + Trust",
         [C["_mk_solitaire"]("dining", "fashion"), C["hsbc_rev"], C["citi_rw_floor"], C["trust"]]),
        ("Solitaire dining+fashion + HSBC Rev + Citi RW ceil + DBS WW + VS + Trust (upper bound)",
         [C["_mk_solitaire"]("dining", "fashion"), C["hsbc_rev"], C["citi_rw_ceil"], C["dbs_ww"], C["uob_vs"], C["trust"]]),
    ]
    base_duo = None
    for name, cs in stacks:
        fn, per, used = run(full, cs, ctx)
        dn, _, _ = run(dec, cs, ctx)
        fee1 = sum(0 if c.waived_y1 else c.fee for c in cs)
        fee2 = sum(c.fee for c in cs)
        if base_duo is None:
            base_duo = fn
        print(f"  {name}")
        print(f"      Jun-Nov {fn:9.0f}  per mo {fn / 6:7.0f}  Dec {dn:8.0f}  y1 fee {fee1:6.2f}  y2 fee {fee2:6.2f}")
        print("      " + "  ".join(f"{c.name.split(' (')[0]}:{per[c.id]:.0f} (S${used[c.id]:,.0f})" for c in cs))

    # ---- UOB Preferred Visa
    print("\n== UOB Preferred Visa (formerly Preferred Platinum Visa) — T&C Ver 3.0, 10 Mar 2026")
    print("  one card for all her spend:")
    for cid in ["pref_online", "pref_tap", "pref_both"]:
        c = cards[cid]
        fn, _, _ = run(full, [c], ctx)
        dn, _, _ = run(dec, [c], ctx)
        print(f"  {c.name:44s} Jun-Nov {fn:8.0f}  per mo {fn / 6:6.0f}  Dec {dn:7.0f}")
    print("  stacks (fees assumed waived; Citi Rewards ceiling stack for reference: 84,232):")
    pref_stacks = [
        ("Lady's dining + Preferred (online only) + Trust", [C["ladys_dining"], C["pref_online"], C["trust"]]),
        ("Lady's dining + Preferred (online + phone tap) + Trust", [C["ladys_dining"], C["pref_tap"], C["trust"]]),
        ("Lady's dining + Preferred (both buckets flexible) + Trust", [C["ladys_dining"], C["pref_both"], C["trust"]]),
        ("Lady's dining + Preferred (both buckets flexible)", [C["ladys_dining"], C["pref_both"]]),
        ("Lady's dining + Preferred (online + phone tap)", [C["ladys_dining"], C["pref_tap"]]),
        ("Lady's dining + Preferred (online only)", [C["ladys_dining"], C["pref_online"]]),
        ("Lady's dining + Citi RW ceil + Trust", [C["ladys_dining"], C["citi_rw_ceil"], C["trust"]]),
        ("concept: Lady's dining + Citi PM", [C["ladys_dining"], C["citi_pm"]]),
    ]
    for name, cs in pref_stacks:
        fn, per, used = run(full, cs, ctx)
        dn, _, _ = run(dec, cs, ctx)
        print(f"  {name}")
        print(f"      Jun-Nov {fn:9.0f}  per mo {fn / 6:7.0f}  Dec {dn:8.0f}")
        print("      " + "  ".join(f"{c.name.split(' (')[0]}:{per[c.id]:.0f} (S${used[c.id]:,.0f})" for c in cs))


    print("\n== stacks without HSBC Revolution (existing apps: UOB + Citi + Trust)")
    no_hsbc = [
        ("concept: Lady's dining + Citi PM", [C["ladys_dining"], C["citi_pm"]]),
        ("Lady's dining + Trust miles", [C["ladys_dining"], C["trust"]]),
        ("Lady's dining + Citi RW floor + Trust", [C["ladys_dining"], C["citi_rw_floor"], C["trust"]]),
        ("Lady's dining + Citi RW ceil + Trust", [C["ladys_dining"], C["citi_rw_ceil"], C["trust"]]),
        ("Lady's dining + Citi RW floor + Citi PM", [C["ladys_dining"], C["citi_rw_floor"], C["citi_pm"]]),
        ("Lady's dining + PRVI (UOB catch-all)", [C["ladys_dining"], C["prvi"]]),
        ("Lady's dining + Citi RW floor + PRVI", [C["ladys_dining"], C["citi_rw_floor"], C["prvi"]]),
        ("Lady's dining + Citi RW floor + PRVI + Trust", [C["ladys_dining"], C["citi_rw_floor"], C["prvi"], C["trust"]]),
        ("Lady's dining + DBS WW + Trust (new app: DBS)", [C["ladys_dining"], C["dbs_ww"], C["trust"]]),
        ("Lady's dining + Citi RW floor + DBS WW + Trust (new app: DBS)",
         [C["ladys_dining"], C["citi_rw_floor"], C["dbs_ww"], C["trust"]]),
        ("Lady's dining + Citi RW ceil + DBS WW + Trust (new app: DBS)",
         [C["ladys_dining"], C["citi_rw_ceil"], C["dbs_ww"], C["trust"]]),
    ]
    for name, cs in no_hsbc:
        fn, per, used = run(full, cs, ctx)
        dn, _, _ = run(dec, cs, ctx)
        fee1 = sum(0 if c.waived_y1 else c.fee for c in cs)
        fee2 = sum(c.fee for c in cs)
        print(f"  {name}")
        print(f"      Jun-Nov {fn:9.0f}  per mo {fn / 6:7.0f}  Dec {dn:8.0f}  y1 fee {fee1:6.2f}  y2 fee {fee2:6.2f}")
        print("      " + "  ".join(f"{c.name.split(' (')[0]}:{per[c.id]:.0f} (S${used[c.id]:,.0f})" for c in cs))

    # ---- confirmed setup (customer decision 2026-12-27): Lady's + UOB Preferred + HSBC Rev + Trust (FX)
    print("\n== CONFIRMED SETUP: Lady's dining + UOB Preferred + HSBC Revolution + Trust Freedom (FX); fees assumed waived")
    confirmed = [
        ("Preferred online only", [C["ladys_dining"], C["pref_online"], C["hsbc_rev"], C["trust"]]),
        ("Preferred online + phone tap", [C["ladys_dining"], C["pref_tap"], C["hsbc_rev"], C["trust"]]),
        ("Preferred both buckets flexible", [C["ladys_dining"], C["pref_both"], C["hsbc_rev"], C["trust"]]),
    ]
    for name, cs in confirmed:
        fn, per, used = run(full, cs, ctx)
        dn, pd, _ = run(dec, cs, ctx)
        print(f"  {name}")
        print(f"      Jun-Nov {fn:9.0f}  per mo {fn / 6:7.0f}  Dec {dn:8.0f}")
        print("      " + "  ".join(f"{c.name.split(' (')[0]}:{per[c.id]:.0f} (S${used[c.id]:,.0f})" for c in cs))
        print("      Dec " + "  ".join(f"{c.name.split(' (')[0]}:{pd[c.id]:.0f}" for c in cs))
    # compare: confirmed setup vs the HSBC + Citi Rewards stack, and 4-card all-in
    for name, cs in [
        ("alt: Lady's + HSBC Rev + Citi RW ceil + Trust", [C["ladys_dining"], C["hsbc_rev"], C["citi_rw_ceil"], C["trust"]]),
        ("confirmed + Citi RW ceil (5 cards, upper bound)", [C["ladys_dining"], C["pref_both"], C["hsbc_rev"], C["citi_rw_ceil"], C["trust"]]),
        ("confirmed without HSBC Rev", [C["ladys_dining"], C["pref_both"], C["trust"]]),
        ("confirmed without Preferred (Lady's + HSBC Rev + Trust)", [C["ladys_dining"], C["hsbc_rev"], C["trust"]]),
    ]:
        fn, per, used = run(full, cs, ctx)
        dn, _, _ = run(dec, cs, ctx)
        print(f"  {name}: Jun-Nov {fn:.0f}  per mo {fn / 6:.0f}  Dec {dn:.0f}   " +
              "  ".join(f"{c.name.split(' (')[0]}:{per[c.id]:.0f} (S${used[c.id]:,.0f})" for c in cs))
    # spend routed to each card in the confirmed setup, split local vs foreign currency
    fn, per, used = run(full, confirmed[2][1], ctx)
    asg = allocate(full, confirmed[2][1], ctx)
    print("  routing in confirmed setup (flexible buckets): spend S$ per card, local / foreign currency")
    for cid in ["ladys_dining", "pref_both", "hsbc_rev", "trust"]:
        loc = sum(t.amt for t in asg[cid] if not t.fx)
        fx = sum(t.amt for t in asg[cid] if t.fx)
        print(f"    {cards[cid].name:44s} S${used[cid]:9,.2f}  local S${loc:9,.2f}  FX S${fx:8,.2f}")
    # FX-only routing: every FCY charge on the card preferred in confirmed setup
    fcy_conf = [t for t in full if t.fx and t.amt > 0]
    for cid in ["trust", "hsbc_rev", "pref_both"]:
        m, _, _ = run(fcy_conf, [cards[cid]], ctx)
        print(f"  FCY only on {cards[cid].name:40s} Jun-Nov S${fcy_conf and sum(t.amt for t in fcy_conf):,.2f} -> {m:.0f} miles")
    # fee-free assumption note
    print("  fees: list fees S$196.20 x 3 cards; all assumed waived each year per customer")

    # ---- effective yield detail for the confirmed setup (flexible buckets)
    cs = confirmed[2][1]
    tot_m, per_c, used_c = run(full, cs, ctx)
    spend_full = sum(t.amt for t in full)
    print("\n== confirmed setup: effective yield (Jun-Nov 2026, fees assumed waived)")
    print(f"  {'card':46s} {'spend S$':>10s} {'miles':>8s} {'mpd':>6s}")
    for c in cs:
        print(f"  {c.name:46s} {used_c[c.id]:10,.2f} {per_c[c.id]:8,.0f} {per_c[c.id] / used_c[c.id]:6.2f}")
    print(f"  {'TOTAL':46s} {spend_full:10,.2f} {tot_m:8,.0f} {tot_m / spend_full:6.2f}")
    dec_cs = confirmed[2][1]
    dm, _, _ = run(dec, dec_cs, ctx)
    dec_spend = sum(t.amt for t in dec)
    print(f"  Dec (partial, Korea trip) spend S${dec_spend:,.2f} -> {dm:.0f} miles = {dm / dec_spend:.2f} mpd")
    realised = 28509 + 2 * 13828
    print(f"  realised on her current cards (printed Jul-Dec rewards: Citi PM 28,509 + Lady's 27,656 "
          f"= {realised:,} miles) over Jun-Dec spend S$53,910.35 = {realised / 53910.35:.2f} mpd")
    print("  by spending category (Jun-Nov): spend, cap-aware marginal miles = stack(total) - stack(without category), yield")
    DINING = {5811, 5812, 5814, 5499}
    GROC = {5411, 5441, 5462, 5333}
    TRAVEL_B = set(CITI_TRAVEL_MCCS) | {"4722", "4723", "7011", "7012", "7512", "4511", "5962"}
    TRANS_B = {"4111", "4121", "4789", "7399", "5541", "5542"}
    HEALTH_B = {"8011", "8021", "8043", "8099", "8062", "5047"}

    def bucket(t):
        if t.mcc is None:
            return "unconfirmed MCC (no MCC shown)"
        m = int(t.mcc)
        if not any(c.offer(t, {}) for c in cs):
            return "excluded MCC (no miles on any card)"
        if m in DINING:
            return "dining"
        if m in GROC:
            return "groceries & bakery"
        if f"{m:04d}" in TRAVEL_B:
            return "travel & airlines"
        if f"{m:04d}" in TRANS_B:
            return "transport"
        if f"{m:04d}" in HEALTH_B:
            return "health & pharmacy"
        return "other retail & online"

    groups = defaultdict(list)
    for t in full:
        groups[bucket(t)].append(t)
    ys = []
    for name, ts in groups.items():
        mw, _, _ = run([t for t in full if bucket(t) != name], cs, ctx)
        marg = tot_m - mw
        sp = sum(t.amt for t in ts)
        ys.append((sp, name, len(ts), marg, marg / sp))
    print(f"  {'category':38s} {'n':>4s} {'spend S$':>10s} {'miles':>8s} {'mpd':>6s}  share")
    for sp, name, n, marg, y in sorted(ys, reverse=True):
        print(f"  {name:38s} {n:4d} {sp:10,.2f} {marg:8,.0f} {y:6.2f}  {sp / spend_full:5.1%}")
    # card mix per bucket: where the allocator actually sent it
    asg = allocate(full, cs, ctx)
    mix = defaultdict(lambda: defaultdict(float))
    for cid, parts in asg.items():
        for t in parts:
            mix[bucket(t)][cid] += t.amt
    print("  card mix per category (S$ assigned):")
    for sp, name, n, marg, y in sorted(ys, reverse=True):
        print(f"    {name:38s} " + "  ".join(f"{c.id}:{mix[name][c.id]:8,.2f}" for c in cs if mix[name][c.id]))

    # ---- Maybank XL Rewards (customer decision 2026-12-28): People's Association course fee
    print("\n== MAYBANK XL REWARDS (customer decision 2026-12-28): People's Association course fee, MCC 9399")
    pa = [t for t in txns if "PEOPLES ASSOCIATION" in t.desc]
    print(f"  PA charges: n={len(pa)}  MCC {sorted({t.mcc for t in pa})}  net S${sum(t.amt for t in pa):,.2f} "
          f"(charges S${sum(t.amt for t in pa if t.amt > 0):,.2f}, refunds S${sum(t.amt for t in pa if t.amt < 0):,.2f})")
    for t in pa:
        print(f"    {t.month}  {t.real}  S${t.amt:8.2f}  {t.card:18s} {t.desc}")
    m_xl_pa, _, _ = run(pa, [cards["maybank_xl"]], ctx)
    m_conf_pa, _, _ = run(pa, confirmed[2][1], ctx)
    print(f"  PA charges on Maybank XL: {m_xl_pa:.0f} miles (excluded: XL cl. 4.6(a) eNETS, (b) government; TREATS cl. 2.2(a) MCC 9399)")
    print(f"  PA charges on confirmed stack: {m_conf_pa:.0f} miles (9399 excluded on Citi PM, UOB, HSBC, Trust too)")
    cs5 = confirmed[2][1] + [cards["maybank_xl"]]
    f5, per5, used5 = run(full, cs5, ctx)
    d5, per5d, used5d = run(dec, cs5, ctx)
    print(f"  confirmed + Maybank XL (5th card, overflow only): Jun-Nov {f5:.0f} (+{f5 - tot_m:.0f} vs confirmed)  "
          f"per mo {f5 / 6:.0f}  Dec {d5:.0f}")
    print(f"    XL Jun-Nov {per5['maybank_xl']:.0f} mi on S${used5['maybank_xl']:,.2f}  Dec {per5d['maybank_xl']:.0f} mi on S${used5d['maybank_xl']:,.2f}")
    asg5 = allocate(full, cs5, ctx)
    for mth in FULL:
        xs = [t for t in asg5["maybank_xl"] if t.month == mth]
        print(f"    XL {mth}: S${sum(t.amt for t in xs):8,.2f}  {len(xs)} txns")

    # ---- FX
    fcy = [t for t in txns if t.fx and t.amt > 0]
    fcy_amt = sum(t.amt for t in fcy)
    fcy_full = sum(t.amt for t in fcy if t.month in FULL)
    print(f"\n== foreign-currency spend (positive FCY charges Jun-Dec S${fcy_amt:,.2f}; "
          f"Jun-Nov S${fcy_full:,.2f}; Dec S${fcy_amt - fcy_full:,.2f})")
    print("  all FCY spend on one card: miles, FX fee cost, extra vs Trust miles (actual), break-even vs Trust")
    t_ref, _, _ = run(fcy, [cards["trust"]], ctx)
    for cid in ["trust", "citi_pm", "hsbc_rev", "maybank_xl", "prvi", "uob_vs", "dbs_ww", "ocbc_n90", "hsbc_t1", "uob_kf"]:
        c = cards[cid]
        m_all, _, _ = run(fcy, [c], ctx)
        cost = (c.fx_fee or 0) * fcy_amt
        extra = m_all - t_ref
        be = f"{cost * 100 / extra:.2f} c/mi" if extra > 0 and c.fx_fee else "-"
        print(f"  {c.name:45s} miles {m_all:9.0f}  fee S${cost:7.2f}  extra vs Trust {extra:8.0f}  break-even {be}")

    # ---- break-even table
    print("\n== break-even cents per mile")
    rows = [
        ("Trust Freedom (Miles mode)", 1.3, 1.3, 0.0, 0.0),
        ("Citi PremierMiles", 1.2, 2.2, 196.20, 0.0325),
        ("HSBC Revolution (Asia Miles)", 4.0, 4.0, 0.0, 0.0325),
        ("Maybank XL Rewards (10X categories)", 4.0, 4.0, 87.20, 0.0325),
        ("HSBC Revolution (KrisFlyer 3.33)", 3.33, 3.33, 0.0, 0.0325),
        ("Citi Rewards (store MCCs)", 4.0, 4.0, 196.20, 0.0325),
        ("DBS Woman's World (online ceiling)", 4.0, 4.0, 196.20, 0.0325),
        ("UOB Lady's + savings 5X (category)", 6.0, 6.0, 196.20, 0.0325),
        ("UOB Lady's without savings", 4.0, 4.0, 196.20, 0.0325),
        ("UOB Lady's Solitaire (category)", 4.0, 4.0, 414.20, 0.0325),
        ("UOB Visa Signature (overseas)", 0.4, 4.0, 218.0, 0.0325),
        ("UOB PRVI Miles local / FX", 1.4, 2.4, 261.60, 0.0325),
        ("OCBC 90°N", 1.3, 2.1, 196.20, None),
        ("HSBC TravelOne", 1.2, 2.4, 196.20, 0.0325),
        ("KrisFlyer UOB (base)", 1.2, 1.2, 196.20, 0.0325),
    ]
    print(f"  {'card':42s} {'mpd local':>9s} {'mpd FX':>7s} {'local vs 1.7% cb':>17s} {'FX vs Trust':>12s} {'fee':>8s}")
    for name, loc, fxr, fee, fxf in rows:
        be_cb = 1.7 / loc
        be_fx = f"{fxf * 100 / (fxr - 1.3):.2f} c" if (fxf is not None and fxr > 1.3) else "-"
        print(f"  {name:42s} {loc:9.2f} {fxr:7.2f} {be_cb:14.2f} c {be_fx:>12s} {fee:8.2f}")

    # ---- stack vs cashback card
    print("\n== stack break-even vs UOB Absolute 1.7% cashback (she holds it)")
    spend_full = sum(t.amt for t in full)
    cb = 0.017 * spend_full
    for name, cs in [stacks[0], stacks[3], stacks[6]]:
        fn, _, _ = run(full, cs, ctx)
        fee2 = sum(c.fee for c in cs)
        print(f"  {name}: 6-mo cashback alt S${cb:.2f}; stack miles {fn:.0f}; "
              f"break-even (year 2 fee) {(cb + fee2 / 2) / fn * 100:.2f} c/mi; "
              f"break-even (year 1) {cb / fn * 100:.2f} c/mi")

    print("\nOK")


if __name__ == "__main__":
    main()
