#!/usr/bin/env python3
"""Evaluate the customer's confirmed spend against SG market cards (Dec 2026).

usage: python scripts/market_compare.py [customer] [--from 2026-01 --to 2026-11]

Spend: data/customers/<customer>/sanitised statements (OCBC 365), classified by
audit.classify. Only confirmed bonus/base transactions count as rewarding spend.
Unconfirmed rows (no confirmed MCC; includes the S$196.20 annual fee and FX
fees) are shown separately. Two min-spend readings are printed for every card:
  strict  - only confirmed spend counts toward a minimum-spend threshold
  relaxed - unconfirmed rows also count toward the threshold (rewards still
            computed on confirmed spend only)
Card rules: studies/market-2026-12/*.md + data/cards/*.yaml (snapshots
fetched 2026-12-26).

Miles are NOT assigned a cent value: the script prints miles and break-even
valuations against the 4-card Revolution stack instead.
"""
from __future__ import annotations

import argparse
import collections
import sys
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import audit  # noqa: E402
import study_miles as sm  # noqa: E402

RELAXED = False

# ---------------------------------------------------------------- spend table

def load_spend(customer: str, lo: str, hi: str):
    card = audit.load_card("ocbc-365")
    ledger = audit.load_ledger()
    months = {}
    for k, rows in sorted(sm.load_txns(customer).items()):
        if not (lo <= k <= hi):
            continue
        mcc, mer, excl = collections.defaultdict(float), collections.defaultdict(float), collections.defaultdict(float)
        unconf = 0.0
        n = 0
        for dt, amt, desc in rows:
            r = audit.classify(desc, card, ledger, on=dt)
            name = r.get("merchant") or desc[:36]
            if r["kind"] == "unconfirmed" or r.get("mcc") is None:
                unconf += amt
                continue
            key = int(r["mcc"])
            if r["kind"] == "excluded":
                excl[key] += amt
                mer[name] += amt
                continue
            mcc[key] += amt
            mer[name] += amt
            n += 1
        months[k] = {"mcc": dict(mcc), "mer": dict(mer), "excl": dict(excl), "unconf": round(unconf, 2), "n": n}
    return months


def pool(v):
    return v["unconf"] if RELAXED else 0.0


def msum(mm, spec) -> float:
    """Sum spend for MCC spec (iterable of ints and 'a-b' range strings)."""
    out = 0.0
    for k, v in mm.items():
        for s in spec:
            if isinstance(s, int):
                if k == s:
                    out += v
                    break
            else:
                a, b = (int(x) for x in str(s).split("-"))
                if a <= k <= b:
                    out += v
                    break
    return out


def names(mer: dict, keys) -> float:
    out = 0.0
    for k, v in mer.items():
        kl = k.lower()
        if any(x.lower() in kl for x in keys):
            out += v
    return out


def total(months, key="mcc"):
    return sum(sum(m[key].values()) for m in months.values())


def elig(mm, excl_set) -> float:
    return sum(a for m, a in mm.items() if m not in excl_set)


# ------------------------------------------------------------- shared rules

EXCL_365 = {4784, 4829, 5047, 5199, 5960, 5993, 6010, 6012, 6051, 6211, 6300, 6513, 6540, 7349, 7523, 7995,
            8062, 8211, 8220, 8241, 8244, 8249, 8299, 8398, 8651, 8661, 8675, 8699, 9211, 9222, 9223, 9311,
            9399, 9402, 9405}
DBS_EXCL = {4784, 4829, 4900, 5047, 5199, 5960, 5993, 6010, 6011, 6012, 6050, 6051, 6211, 6300, 6381, 6399,
            6513, 6529, 6530, 6534, 6540, 7349, 7511, 7523, 7995, 8062, 8211, 8220, 8241, 8244, 8249, 8299,
            8398, 8651, 8661, 8699, 8999, 9211, 9222, 9223, 9311, 9399, 9402, 9405}
UOB_EXCL = {6300, 9399, 8398, 8699, 4829, 5199, 5960, 5965, 5993, 6012, 6050, 6051, 6211, 6513, 6529, 6530,
            6534, 6540, 7349, 7511, 7523, 7995, 8062, 8211, 8220, 8241, 8244, 8249, 8299, 8661, 8651, 8999,
            9211, 9222, 9223, 9311, 9402, 9405}
DCS_EXCL = {4784, 4829, 4900, 5199, 5960, 6010, 6011, 6012, 6050, 6051, 6211, 6300, 6513, 6540, 7349, 7523,
            7800, 7801, 7802, 7995, 8062, 8211, 8220, 8241, 8244, 8249, 8299, 8398, 8651, 8661, 9211, 9222,
            9223, 9311, 9399, 9402, 9405, 9406, 4111}  # 4111 treated as transit (desc SIMPLYGO*/TRANSIT*/EZ-LINK*)
HSBC_ELIG = ["3000-3350", 4511, "3351-3500", "3501-3999", 7011, 4411, 4816, 5045, 5262, 5309, 5310, 5311, 5331,
             5399, 5611, 5621, 5631, 5641, 5651, 5655, 5661, 5691, 5699, 5732, 5733, 5734, 5735, 5912, 5942, 5944,
             5945, 5946, 5947, 5948, 5949, "5964-5969", 5970, 5992, 5999, 5441, 5462, 5811, 5812, 5813, 4121, 7997]
HSBC_NOT_ELIG = {5411, 5541, 5542, 4111, 4112, 4812, 4814, 4899, 5499, 5814, 5815, 7512, 7399, 8011, 4722, 8043,
                 4299, 7832, 7922}   # 5912 is in cl. 7 row 26 (Drug Stores): 10x eligible


def _in_hsbc(m):
    if m in HSBC_NOT_ELIG:
        return False
    for s in HSBC_ELIG:
        if isinstance(s, int):
            if m == s:
                return True
        else:
            a, b = (int(x) for x in str(s).split("-"))
            if a <= m <= b:
                return True
    return False


# -------------------------------------------------------------- card models
# each returns dict(cash=, [miles=], note=) over the loaded months

def cash_ocbc365(M):
    cash = 0.0
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        e = elig(mm, EXCL_365)
        tot = sum(mm.values())
        bonus = msum(mm, [5811, 5812, 5814, 5411, 4011, 4111, 4112, 4121, 4131, 5541, 5542])
        wat = names(mer, ["Watsons"]) if 5912 in mm else 0.0
        if e + pool(v) >= 800:
            cash += min(0.06 * bonus + 0.03 * wat, 160.0) + 0.0025 * (tot - bonus - wat)
        else:
            cash += 0.0025 * tot
    return {"cash": cash}


def _route_365(v):
    """Route one month through OCBC 365: 6% categories + Watsons + utilities 4900,
    plus the smallest filler (HSBC-ineligible rows first) needed to reach the
    S$800 min spend. Telco is NOT parked on 365 unless it is the filler: it earns
    more on DCS 2%. If the threshold cannot be met, nothing goes on 365.
    Returns (cash365, rest rows left for the other cards)."""
    mm, mer = v["mcc"], v["mer"]
    rows = dict(mm)
    b365 = {m: a for m, a in rows.items() if m in (5811, 5812, 5814, 5411, 4011, 4111, 4112, 4121, 4131,
                                                    5541, 5542)}
    wat = names(mer, ["Watsons"]) if 5912 in rows else 0.0
    rest = {m: a for m, a in rows.items() if m not in b365 and m != 4900}
    if 5912 in rest:
        rest[5912] = max(0.0, rest[5912] - wat)
    e = elig(mm, EXCL_365)
    if e + pool(v) < 800:
        return 0.0, dict(mm)
    base = sum(b365.values()) + wat + rows.get(4900, 0)
    need = max(0.0, 800.0 - base)
    filler = 0.0
    for m in sorted(rest, key=lambda m: (10 if _in_hsbc(m) else 0, m)):
        if need <= 0:
            break
        take = min(rest[m], need)
        filler += take
        need -= take
        rest[m] -= take
    c = min(0.06 * sum(b365.values()) + 0.03 * wat, 160.0) + 0.0025 * (rows.get(4900, 0) + filler)
    return c, rest


def stack_current(M):
    """Current 4 cards: 365 (bonus + utilities 4900 + smallest filler to S$800) ->
    HSBC Revolution 10x on eligible -> Amex TCB 1.5% on the rest (excl. transit)."""
    cash365 = cash_amex = pts = 0.0
    for k, v in M.items():
        c, rest = _route_365(v)
        cash365 += c
        h_pts = 0.0
        for m, a in list(rest.items()):
            if a > 0 and _in_hsbc(m):
                h_pts += 10 * a
                rest[m] = 0.0
        # cap: 9,000 bonus points/month -> total 10,000 pts at S$1,000 eligible
        pts += min(h_pts, 10 * 1000.0)
        cash_amex += 0.015 * sum(a for m, a in rest.items() if a > 0 and m != 4111)
    return {"cash": cash365 + cash_amex, "cash365": cash365, "cash_amex": cash_amex, "points": pts,
            "miles": pts / 3.0}


def combo_365_dcs(M):
    """OCBC 365 route, then DCS Ultimate Platinum MC 2% on the rest (DCS exclusions)."""
    cash = 0.0
    for k, v in M.items():
        c, rest = _route_365(v)
        cash += c + 0.02 * min(sum(a for m, a in rest.items() if a > 0 and m not in DCS_EXCL), 10000.0)
    return {"cash": cash}


def combo_365_amex(M):
    """OCBC 365 route, then Amex TCB 1.5% on the rest (excl. transit). No miles card."""
    cash = 0.0
    for k, v in M.items():
        c, rest = _route_365(v)
        cash += c + 0.015 * sum(a for m, a in rest.items() if a > 0 and m != 4111)
    return {"cash": cash}


def combo_365_rev_dcs(M):
    """OCBC 365 -> HSBC Revolution 10x eligible -> DCS UP MC 2% on the rest."""
    cash = pts = 0.0
    for k, v in M.items():
        c, rest = _route_365(v)
        cash += c
        h = 0.0
        for m, a in list(rest.items()):
            if a > 0 and _in_hsbc(m):
                h += 10 * a
                rest[m] = 0.0
        pts += min(h, 10 * 1000.0)
        cash += 0.02 * sum(a for m, a in rest.items() if a > 0 and m not in DCS_EXCL)
    return {"cash": cash, "points": pts, "miles": pts / 3.0}


# ---- OCBC 365 + HSBC Revolution only: 365 takes the S$800 minimum, Revolution takes the rest
REVO_EXCL = {4829, 4900, 5199, 5960, 6010, 6011, 6012, 6050, 6051, 6211, 6300, 6513, 6529, 6530, 6532, 6533,
             6534, 6536, 6537, 6538, 6540, 6555, 7299, 7349, 7399, 7511, 7523, 7801, 7995, 8062, 8211, 8220,
             8241, 8244, 8249, 8299, 8398, 8651, 8661, 8999, 9211, 9222, 9223, 9311, 9399, 9402, 9405, 9754}
# break-even if the S$1 moves from 365 to Revolution (cash lost / miles gained):
#   4900 utilities          0.25% -> 0 pts        keep free
#   groceries/fast food/transit/petrol 6% vs 1x  18 c/mi  keep
#   dining/taxi 5811/5812/4121 6% vs 10x         1.80 c/mi keep
#   Watsons 3% vs 10x                            0.90 c/mi
#   1x-only spend 0.25% vs 1x                   0.75 c/mi
#   other 10x spend 0.25% vs 10x                 0.075 c/mi divert first
REVO_KEEP = {5411, 5814, 4011, 4111, 4112, 4131, 5541, 5542}
REVO_DINING = {5811, 5812, 4121}


def revo_points(mm):
    """HSBC Revolution points for one month: 10 pts/S$1 on eligible MCCs, 1 pt/S$1 on other
    qualifying, 0 on cl. 4.2 exclusions. Eligible total rounded down to S$1; bonus cap 9,000/mo."""
    e10 = sum(a for m, a in mm.items() if a > 0 and _in_hsbc(m))
    e1 = sum(a for m, a in mm.items() if a > 0 and not _in_hsbc(m) and m not in REVO_EXCL)
    e10, e1 = int(e10 + 1e-9), int(e1 + 1e-9)
    return e10 + e1 + min(9 * e10, 9000)


SPLIT_ORDER = {
    # buckets for 365, highest break-even first; the 800 minimum is filled in this order
    "keep": ["zeroRev", "keep6", "dining", "wat", "1xrest", "5912rest", "other10x"],
    # same, but 1x-only spend fills 365 so dining/taxi + Watsons earn 10x on Revolution
    "miles": ["zeroRev", "keep6", "1xrest", "dining", "wat", "5912rest", "other10x"],
}


def _bucket(m, is_wat):
    if m in EXCL_365:
        return None            # earns nothing on 365 and does not count toward its S$800
    if m in REVO_EXCL:
        return "zeroRev"       # 365 base 0.25%, Revolution 0
    if m in REVO_KEEP:
        return "keep6"
    if m in REVO_DINING:
        return "dining"
    if m == 5912:
        return "wat" if is_wat else "5912rest"
    if not _in_hsbc(m):
        return "1xrest"
    return "other10x"


def combo_365_revo_split(M, mode="keep"):
    """Two-card OCBC 365 + HSBC Revolution plan. mode:
    'cash'  - 365 takes every 6%/3% category + 4900 + filler (stack_current's 365 route, no Amex)
    'keep'  - 365 takes the S$800 minimum only, best break-even spend first; rest -> Revolution
    'miles' - same minimum, but dining/taxi + Watsons go to Revolution; 1x-only spend fills 365
    'revo'  - Revolution only, no 365."""
    cash = pts = 0.0
    order = SPLIT_ORDER.get(mode)
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        if mode == "revo":
            pts += revo_points(mm)
            continue
        if mode == "cash":
            c, rest = _route_365(v)
            cash += c
            pts += revo_points(rest)
            continue
        if elig(mm, EXCL_365) + pool(v) < 800:
            pts += revo_points(mm)
            continue
        wat = min(mm.get(5912, 0.0), names(mer, ["Watsons"]))
        pieces = []   # (rank, bucket, mcc, amount)
        for m, a in mm.items():
            if m == 5912:
                for nm, amt in (("wat", wat), ("5912rest", a - wat)):
                    pieces.append((order.index(nm), nm, m, amt))
            else:
                bk = _bucket(m, False)
                if bk is not None:
                    pieces.append((order.index(bk), bk, m, a))
        need, b6, wat365, other = 800.0, 0.0, 0.0, 0.0
        rest = dict(mm)
        for r, nm, m, a in sorted(pieces):
            t = min(a, need)
            if t <= 0:
                continue
            need -= t
            rest[m] -= t
            if nm in ("keep6", "dining"):
                b6 += t
            elif nm == "wat":
                wat365 += t
            else:
                other += t
        cash += min(0.06 * b6 + 0.03 * wat365, 160.0) + 0.0025 * other
        pts += revo_points(rest)
    return {"cash": cash, "points": pts, "miles": pts / 3.0}


FF_CATS = {
    "automotive": ([5541, 5542, 5552, 5532, 5533, 5599, 7531, 7535, 7538, 8699], []),
    "dining": ([5812, 5814], ["Foodpanda", "Deliveroo"]),
    "kids_pets": ([742, 5995], ["Popular", "Toys", "Yamaha", "Mothercare", "Kiddy"]),
    "telco_streaming": ([4812, 4814, 4899], ["Netflix", "Disney"]),
    "online": ([5611, 5262, 5309, 5310, 5311, 5331, 5399, 5621, 5631, 5641, 5651, 5661, 5691, 5699, 5948], []),
    "beauty_wellness": ([7297, 7298, 7230], ["Watsons"]),
    "commute": ([4111, 4112, 4121, 4131, 4789], []),
    "entertainment": ([5813, 7832, 7922, 7929], []),
    "groceries": ([5411], []),
    "sports": ([5655, 5940, 5941, 7032, 7941, 7992, 7997], []),
}
FF_EXCL = {4900, 6300, 9399, 8398} | EXCL_365


def _ff_cat_spend(mm, mer, cat):
    mccs, nms = FF_CATS[cat]
    s = msum(mm, mccs)
    if nms:
        s += names(mer, nms)
    return s


def cash_maybank_ff(M, cats=None):
    """Maybank F&F: pick 5 categories; Tier 1 6% (min S$800 eligible, cap S$20/cat),
    Tier 2 8% (min S$1,600, cap S$30/cat; groceries stay 6%); 0.22% base."""
    def run(cs):
        cash = 0.0
        for k, v in M.items():
            mm, mer = v["mcc"], v["mer"]
            e = elig(mm, FF_EXCL)
            tier = 2 if e + pool(v) >= 1600 else (1 if e + pool(v) >= 800 else 0)
            if tier == 0:
                cash += 0.0022 * e
                continue
            rate = 0.08 if tier == 2 else 0.06
            cap = 30.0 if tier == 2 else 20.0
            cb = 0.0
            for c in cs:
                s = _ff_cat_spend(mm, mer, c)
                r = 0.06 if c == "groceries" else rate
                cb += min(r * s, cap)
            cat_total = sum(_ff_cat_spend(mm, mer, c) for c in cs)
            cb += 0.0022 * max(0.0, e - cat_total)
            cash += cb
        return cash

    if cats is not None:
        return {"cash": run(cats), "cats": cats}
    best = max((run(c), c) for c in combinations(FF_CATS, 5))
    return {"cash": best[0], "cats": best[1]}


def cash_citi_cashback(M):
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        e = elig(mm, {4900, 6300, 9399, 8398})
        if e + pool(v) < 800:
            cash += 0.002 * e
            continue
        cb = 0.002 * e
        cb += 0.058 * msum(mm, [5811, 5812, 5814]) + 0.058 * msum(mm, [5411])
        cb += 0.078 * msum(mm, [5541, 5542]) + 0.078 * msum(mm, [4121])
        cash += min(cb, 80.0)
    return {"cash": cash}


def cash_hsbc_live_plus(M):
    bonus_mcc = [5811, 5812, 5462, 5814, 5262, 5309, 5310, 5311, 5331, 5611, 5621, 5631, 5641, 5651, 5655, 5661,
                 5691, 5699, 5941, 5948, 4899, 5735, 5815, 7832]
    # petrol: Caltex/Shell only; user's petrol is Esso -> not counted
    quarters = collections.defaultdict(float)
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        e = elig(mm, {4900, 6300, 9399, 8398})
        if e + pool(v) < 600:
            cash += 0.003 * e
            continue
        b = msum(mm, bonus_mcc)
        q = f"{k[:4]}-Q{(int(k[5:7]) - 1) // 3 + 1}"
        quarters[q] += 0.05 * b
        cash += 0.003 * (e - b)
    for q, b in quarters.items():
        cash += min(b, 250.0)
    return {"cash": cash}


def cash_uob_one(M):
    """UOB One: quarterly flat by tier (each statement month >=10 txns, S$600-<1000:
    S$60; 1000-<2000: S$100; >=2000: S$200) + selected merchants 5%/5%/6.67%
    (Grab, McDonald's, Shopee, SimplyGo), SP 1%, grocery MCC 5411 NIL/2.67%/4.67%."""
    quarters = collections.defaultdict(dict)
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        e = elig(mm, UOB_EXCL)
        t = 3 if e + pool(v) >= 2000 else (2 if e + pool(v) >= 1000 else (1 if e + pool(v) >= 600 else 0))
        quarters[f"Q{(int(k[5:7]) - 1) // 3 + 1}"][k] = t
    cash = 0.0
    for q, mt in quarters.items():
        t = min(mt.values())
        if t == 0:
            continue
        flat = {1: 60.0, 2: 100.0, 3: 200.0}[t]
        # incomplete quarter (Q4: Oct-Nov only): whole flat counted, assuming the
        # missing month lands in the same tier (noted in NOTES)
        cash += flat
        sel = {1: 0.05, 2: 0.05, 3: 0.0667}[t]
        groc = {1: 0.0, 2: 0.0267, 3: 0.0467}[t]
        for k in mt:
            v = M[k]
            mm, mer = v["mcc"], v["mer"]
            cash += sel * (names(mer, ["Mcdonalds", "HanBaoBao", "Shopee", "Grab"]) + names(mer, ["Simplygo"]))
            cash += 0.01 * names(mer, ["SP Digital", "SP Services", "Singapore Power"])
            cash += groc * msum(mm, [5411])
    return {"cash": cash}


def cash_dbs_live_fresh(M):
    shop = [4225, 5021, 5045, 5065, 5094, 5111, 5137, 5139, 5193, 5200, 5262, 5309, 5310, 5311, 5331, 5399, 5531,
            5611, 5621, 5631, 5641, 5651, 5655, 5661, 5681, 5691, 5697, 5698, 5699, 5712, 5713, 5714, 5718, 5719,
            5722, 5732, 5734, 5931, 5932, 5933, 5937, 5943, 5944, 5947, 5948, 5950, 5973, 5977, 5978, 5992, 5996,
            5997, 5999, 7230, 7251, 7273, 7277, 7278, 7297, 7298, 7299, 7321, 7361, 7392, 8351, 9751]
    transp = [4011, 4111, 4112, 4121, 4131, 4214, 4215, 4789]
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        e = elig(mm, DBS_EXCL)
        if e + pool(v) < 800:
            cash += 0.003 * e
            continue
        cb = 0.003 * e + min(0.057 * msum(mm, shop), 50.0) + min(0.057 * msum(mm, transp), 20.0)
        cash += cb
    return {"cash": cash}


def cash_dbs_chromo(M):
    """DBS Chromo (age 21-29 at application; after 30 the card pays 1.7% flat)."""
    cats = {
        "dining": [5441, 5462, 5499, 5812, 5814],
        "travel": ["3000-3308", "3501-3839", 3998, 4411, 4511, 4582, 4722, 4723, 5962, 7011, 7012, 7033],
        "shopping": [5045, 5193, 5262, 5309, 5310, 5311, 5399, 5621, 5631, 5655, 5661, 5681, 5691, 5699, 5732,
                     5734, 5941, 5944, 5947, 5948, 5992, 5999],
        "transport": [4011, 4111, 4112, 4121, 4131, 4214, 4215, 4789],
        "entertainment": [4812, 4814, 4816, 4821, 4899, 5733, 5735, 5815, 5816, 5817, 5818, 5945, 5998, 7032,
                          7832, 7841, 7911, 7922, 7929, 7932, 7933, 7941, 7991, 7992, 7993, 7994, 7996, 7998, 7999],
        "wellness": [5411, 5912, 5977, 5997, 7230, 7231, 7297, 7298, 7997, 8031, 8041, 8049],
    }
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        e = elig(mm, DBS_EXCL)
        if e + pool(v) < 500:
            cash += 0.01 * e
            continue
        sums = {c: msum(mm, spec) for c, spec in cats.items()}
        top2 = sorted(sums.values(), reverse=True)[:2]
        cb = 0.01 * e + sum(min(0.04 * s, 30.0) for s in top2)
        cash += min(cb, 150.0)
    return {"cash": cash}


def cash_trust_freedom(M):
    """Trust Freedom unlimited mode: 1.5% local / 0.5% foreign."""
    return {"cash": 0.015 * sum(sum(v["mcc"].values()) for v in M.values())}


def cash_trust_freedom_q(M, mode="5"):
    """Trust Freedom bonus-cashback mode: 1% base + bonus (5% or 15%) on the chosen
    category (dining [5462,5499,5811,5812,5814]); min S$500/mo (5%) or S$2,000/mo
    (15%); bonus capped S$30/qtr (5%) or S$250/qtr (15%)."""
    rate = 0.05 if mode == "5" else 0.15
    need = 500 if mode == "5" else 2000
    qcap = 30.0 if mode == "5" else 250.0
    base = bonus = 0.0
    by_q = collections.defaultdict(float)
    for k, v in M.items():
        mm = v["mcc"]
        tot = sum(mm.values())
        d = msum(mm, [5462, 5499, 5811, 5812, 5814])
        base += 0.01 * tot
        if tot + pool(v) >= need:
            q = f"{k[:4]}-Q{(int(k[5:7]) - 1) // 3 + 1}"
            by_q[q] += rate * d
    for q, b in by_q.items():
        bonus += min(b, qcap)
    return {"cash": base + bonus}


def cash_uob_absolute(M):
    sel = {7911, 8211, 8220, 8241, 8244, 8249, 8299, 9311, 9399, 9402, 5047, 5122, 5912, 5975, 8011, 8021, 8041,
           8042, 8043, 8049, 8062, 8071, 8099, 4900, 8398, 6513}
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        cash += 0.003 * msum(mm, list(sel)) + 0.017 * sum(a for m, a in mm.items() if m not in sel)
    return {"cash": cash}


def cash_flat(M, rate):
    return {"cash": rate * sum(sum(v["mcc"].values()) for v in M.values())}


def cash_amex_tcb(M):
    return {"cash": sum(0.015 * (sum(v["mcc"].values()) - msum(v["mcc"], [4111])) for v in M.values())}


def cash_uob_unionpay(M):
    """2% cashback, cap S$50/calendar month; excludes utilities, government, charity,
    insurance, hospitals (8011/8062), transit (BUS/MRT*, TRANSIT*), parking."""
    excl = {4900, 9399, 8398, 6300, 8011, 8062, 4111, 7523, 8699, 8999, 5965, 5993}
    return {"cash": sum(min(0.02 * elig(v["mcc"], excl), 50.0) for v in M.values())}


def cash_dcs_up(M):
    """DCS Ultimate Platinum (MC; UnionPay base is the same): 2% on every Card
    Transaction to S$10,000 spend/month, cap S$200/calendar month; exclusions cl. 9
    (utilities 4900, government 9399, insurance 6300, charity 8398, transit 4111)."""
    return {"cash": sum(min(0.02 * min(elig(v["mcc"], DCS_EXCL), 10000.0), 200.0) for v in M.values())}


def cash_cimb_vs(M):
    """CIMB Visa Signature: 0.2% base + 9.8% extra in 5 categories (Beauty &
    Wellness, Online Shopping, Grocery, Pets/Vet, Cruise), min S$800 posted,
    cap S$100/month and S$20/category; cl. 4.1 excludes utilities/government/
    insurance/charity."""
    cats = {
        "beauty": [5912, 7297, 7298, 7230, 7231, 5977],
        "online": [5611, 5621, 5631, 5641, 5651, 5655, 5661, 5691, 5699, 5732, 5311],
        "grocery": [5411],
        "pets": [5995, 742],
        "cruise": [4411],
    }
    cash = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        e = elig(mm, {4900, 6300, 9399, 8398})
        if e + pool(v) < 800:
            cash += 0.002 * e
            continue
        bonus = 0.0
        for c, mccs in cats.items():
            bonus += min(0.098 * msum(mm, mccs), 20.0)
        cash += 0.002 * e + min(bonus, 100.0)
    return {"cash": cash}


def cash_cimb_vi(M):
    """CIMB Visa Infinite: 1% base retail (excl. utilities/government/insurance/charity);
    +1% travel/overseas needs S$2,000 posted/month (not met on confirmed spend)."""
    return {"cash": sum(0.01 * elig(v["mcc"], {4900, 6300, 9399, 8398}) for v in M.values())}


def cash_posb_everyday(M):
    """POSB Everyday: 0.3% base + SimplyGo 10% (cap S$20/mo) + dining 5% (5811-5813
    offline only; 5814 fast food excluded) + online shopping 5% (cap S$20) +
    Popular 5% (cap S$20) + Sheng Siong 5% (cap S$20); min S$800 for bonus tiers."""
    cash = 0.0
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        e = elig(mm, DBS_EXCL)
        if e + pool(v) < 800:
            cash += 0.003 * e
            continue
        sg = msum(mm, [4111])
        dine = msum(mm, [5811, 5812, 5813])
        online = names(mer, ["Lazada", "Shopee", "Tiktok", "Iherb"]) - msum(mm, [5811, 5812, 5813, 5411])
        popular = names(mer, ["Popular"])
        ss = names(mer, ["Sheng Siong"])
        cb = 0.003 * e
        cb += min(0.097 * sg, 20.0) + min(0.047 * dine, 20.0) + min(0.047 * max(0.0, online), 20.0)
        cb += min(0.047 * popular, 20.0) + min(0.047 * ss, 20.0)
        cash += cb
    return {"cash": cash}


def cash_citi_smrt(M):
    """Citi SMRT: 5% total on groceries 5411, SimplyGo 4111, taxis 4121 and online
    (Lazada/iHerb/TikTok/Netflix/Spotify here); min S$500/month; SMRT$600 per 12
    months (~S$50/month cap); 0.3% base on the rest."""
    cash = 0.0
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        e = elig(mm, {4900, 6300, 9399, 8398})
        if e + pool(v) < 500:
            cash += 0.003 * e
            continue
        online = names(mer, ["Lazada", "Iherb", "Tiktok", "Netflix", "Spotify"])
        q = msum(mm, [5411]) + msum(mm, [4111]) + msum(mm, [4121]) + online
        cash += min(0.047 * q, 50.0) + 0.003 * (e - q)
    return {"cash": cash}


def cash_uob_evol(M):
    """UOB EVOL: 10% named gym/telco/streaming (Netflix, Spotify only here; Zym,
    Whizcomms, Eight are not named) cap S$20/mo + 10% local online and mobile
    contactless (assumes mobile contactless for in-store rows) cap S$30/mo +
    0.3% other; min S$800 Qualifying Spend excluding utilities/insurance/govt."""
    cash = 0.0
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        e = elig(mm, {4900, 6300, 9399, 8398} | EXCL_365)
        if e + pool(v) < 800:
            cash += 0.003 * e
            continue
        named = names(mer, ["Netflix", "Spotify"])
        # named bucket (cap S$20/mo), then all other eligible spend assumed
        # local online / mobile contactless (cap S$30/mo), remainder 0.3%
        cb_sel = min(0.10 * named, 20.0)
        rem = e - named
        cb_online = min(0.10 * rem, 30.0)
        cash += cb_sel + cb_online + 0.003 * max(0.0, rem - 300.0)
    return {"cash": cash}


def cash_dbs_yuu(M):
    """Conditional: 13% at yuu merchants + SimplyGo needs S$800 + 4 participating
    merchants/month (only 7-Eleven / Cold Storage show up in the ledger)."""
    cash = 0.0
    for k, v in M.items():
        mm, mer = v["mcc"], v["mer"]
        yuu = names(mer, ["7-Eleven", "Cold Storage"])
        sg = names(mer, ["Simplygo"])
        tot = sum(mm.values())
        cash += 0.13 * yuu + 0.13 * sg + 0.0025 * (tot - yuu - sg)
    return {"cash": cash}


# ------------------------------------------------------------------ miles

def miles_flat(M, mpd):
    return {"miles": mpd * sum(sum(v["mcc"].values()) for v in M.values()), "cash": 0.0}


def miles_amex_kf(M):
    """Amex KrisFlyer: base 1.3 mpd from 1 Nov 2026 (was 1.1); SIA/Grab bonus not in spend."""
    return {"miles": sum((1.3 if k >= "2026-11" else 1.1) * sum(v["mcc"].values()) for k, v in M.items()),
            "cash": 0.0}


def miles_amex_kf_ascend(M):
    """Amex KrisFlyer Ascend: base 1.5 mpd from 1 Nov 2026 (was 1.2)."""
    return {"miles": sum((1.5 if k >= "2026-11" else 1.2) * sum(v["mcc"].values()) for k, v in M.items()),
            "cash": 0.0}


def miles_maybank_xl(M):
    cats = [5811, 5812, 5814, 5462, 5262, 5310, 5311, 5331, 5399, 5621, 5631, 5651, 5655, 5661, 5691, 5699, 5941,
            4722, 4511, 7011, "3000-3308", 4899, 5813, 5815, 7832, 7993, 7994]
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        tot = sum(mm.values())
        s = msum(mm, cats)
        pts = min(9 * s, 10000.0) + 1 * tot  # 9X bonus cap 10,000 pts/month; 2.5 pts = 1 mile
        miles += pts / 2.5
    return {"miles": miles, "cash": 0.0}


def miles_uob_ladys(M):
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        d = min(msum(mm, [5811, 5812, 5814, 5499]), 1000.0)
        miles += 4.0 * d + 0.4 * (sum(mm.values()) - d)
    return {"miles": miles, "cash": 0.0}


def miles_sc_rewards_plus(M):
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        d = msum(mm, [5811, 5812, 5813, 5814])
        miles += 2.0 * d + 0.4 * (sum(mm.values()) - d)
    return {"miles": miles, "cash": 0.0}


def miles_hsbc_travelone(M):
    return {"miles": 2.0 * sum(sum(v["mcc"].values()) for v in M.values()), "cash": 0.0}


def miles_womans_world(M):
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        online = min(names(v["mer"], ["Lazada", "Iherb", "Tiktok", "Netflix", "Spotify"]), 1000.0)
        miles += 4.0 * online + 0.4 * (sum(mm.values()) - online)
    return {"miles": miles, "cash": 0.0}


def miles_ocbc_rewards(M):
    shop = [5309, 5311, 5611, 5621, 5631, 5641, 5651, 5655, 5661, 5691, 5699, 5941, 5948]
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        s = msum(mm, shop)
        ocbcs = min(9 * s, 10000.0) + 1 * (sum(mm.values()) - s)  # 25,000 OCBC$ = 10,000 KF mi
        miles += ocbcs * 0.4
    return {"miles": miles, "cash": 0.0}


def miles_krisflyer_uob(M):
    # 2.4 mpd dining/online/transport only with S$1,000 SIA spend/yr -> not applicable: 1.2 base
    return {"miles": 1.2 * sum(sum(v["mcc"].values()) for v in M.values()), "cash": 0.0}


def miles_hsbc_revolution_solo(M):
    """HSBC Revolution alone: 1 base + 9 bonus pts/S$ on eligible MCCs (assumes
    contactless or online for in-store rows); bonus cap 9,000 pts/month; 3 pts = 1 KF mile."""
    pts = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        s = sum(a for m, a in mm.items() if _in_hsbc(m))
        pts += min(9 * s, 9000.0) + 1 * sum(mm.values())
    return {"miles": pts / 3.0, "cash": 0.0}


def miles_uob_visa_signature(M):
    """CONDITIONAL: assumes every transaction is Visa payWave/mobile contactless
    (not verifiable from statements). 4 mpd on contactless + petrol (excl SPC/Shell:
    user's Esso qualifies), cap UNI$2,400/month (S$1,200 spend at 4 mpd), min
    S$1,000/statement month; base 0.4 mpd."""
    miles = 0.0
    for k, v in M.items():
        mm = v["mcc"]
        tot = sum(mm.values())
        if tot + pool(v) < 1000:
            miles += 0.4 * tot
            continue
        bonus_spend = min(tot, 1200.0)  # 2,400 UNI$ = 4,800 miles = S$1,200 at 4 mpd
        miles += 4.0 * bonus_spend + 0.4 * (tot - bonus_spend)
    return {"miles": miles, "cash": 0.0}


# Annual fees: (principal, ongoing fee after spend-based auto-waiver at this spend,
# first year waived?). Spend-based waivers assume the card carries all S$13.3k/11mo.
FEES = {
    "ocbc-365": (196.20, 0.0, True),          # auto-waive at S$10,000/yr (met)
    "maybank-fnf": (196.20, 0.0, True),       # 3 yrs waived; auto-waive S$12,000/yr (met)
    "citi-cash-back": (196.20, 196.20, False),
    "hsbc-live-plus": (196.20, 0.0, True),    # auto-waive S$12,500/yr (met)
    "uob-one": (196.20, 196.20, True),
    "dbs-live-fresh": (196.20, 196.20, True),
    "dbs-chromo": (196.20, 0.0, True),        # waived 5 years
    "trust-freedom": (0.0, 0.0, True),
    "uob-evol": (0.0, 0.0, True),
    "uob-absolute": (196.20, 196.20, True),
    "uob-unionpay": (0.0, 0.0, True),
    "citi-cash-back+": (196.20, 196.20, False),
    "ocbc-infinity": (196.20, 0.0, True),     # auto-waive S$10,000/yr (met)
    "sc-simply-cash": (196.20, 196.20, True),
    "amex-tcb": (174.40, 174.40, True),
    "hsbc-advance": (196.20, 0.0, True),      # auto-waive S$12,500/yr (met)
    "citi-smrt": (196.20, 196.20, True),
    "dbs-yuu": (196.20, 196.20, True),
    "posb-everyday": (196.20, 196.20, True),
    "dcs-up-mc": (120.00, 0.0, True),         # S$10/mo waived with 8 txns or S$800/mo (met)
    "dcs-up-up": (120.00, 0.0, True),
    "cimb-vs": (0.0, 0.0, True),
    "cimb-vi": (0.0, 0.0, True),
    "hsbc-travelone": (196.20, 196.20, False),  # auto-waive S$25,000/yr (not met)
    "maybank-xl": (87.20, 0.0, True),         # 2 yrs waived; auto-waive S$6,000/yr (met)
    "uob-ladys": (196.20, 196.20, True),
    "sc-rewards+": (196.20, 196.20, True),
    "ocbc-rewards": (196.20, 0.0, True),      # auto-waive S$10,000/yr (met)
    "dbs-womans-world": (196.20, 196.20, False),
    "krisflyer-uob": (196.20, 196.20, True),
    "ocbc-90n": (196.20, 0.0, True),          # auto-waive S$10,000/yr (met)
    "dbs-altitude": (196.20, 196.20, True),
    "uob-visa-signature": (218.00, 218.00, True),
    "amex-kf": (179.85, 179.85, True),
    "amex-kf-ascend": (397.85, 397.85, False),
    "hsbc-revolution": (0.0, 0.0, True),      # product page: annual fee waived
    "hsbc-revolution-solo": (0.0, 0.0, True),
    "maybank-horizon": (196.20, 196.20, True),
}

CASH_CARDS = [
    ("ocbc-365", cash_ocbc365),
    ("maybank-fnf (best 5 cat)", cash_maybank_ff),
    ("citi-cash-back", cash_citi_cashback),
    ("hsbc-live-plus", cash_hsbc_live_plus),
    ("uob-one", cash_uob_one),
    ("dbs-live-fresh", cash_dbs_live_fresh),
    ("dbs-chromo (top-2 4%; age 21-29)", cash_dbs_chromo),
    ("trust-freedom (unlimited 1.5%)", cash_trust_freedom),
    ("trust-freedom (5% bonus, qtr cap)", lambda m: cash_trust_freedom_q(m, "5")),
    ("trust-freedom (15% bonus, qtr cap)", lambda m: cash_trust_freedom_q(m, "15")),
    ("uob-evol (assumes mobile contactless)", cash_uob_evol),
    ("uob-absolute 1.7%", cash_uob_absolute),
    ("uob-unionpay 2% (excl. utilities etc.)", cash_uob_unionpay),
    ("dcs-ultimate-platinum 2%", cash_dcs_up),
    ("cimb-visa-signature", cash_cimb_vs),
    ("cimb-visa-infinite 1%", cash_cimb_vi),
    ("citi-cash-back+ 1.6%", lambda m: cash_flat(m, 0.016)),
    ("ocbc-infinity 1.6%", lambda m: cash_flat(m, 0.016)),
    ("sc-simply-cash 1.5%", lambda m: cash_flat(m, 0.015)),
    ("amex-tcb 1.5% (excl. transit)", cash_amex_tcb),
    ("hsbc-advance 1.5%", lambda m: cash_flat(m, 0.015)),
    ("citi-smrt", cash_citi_smrt),
    ("posb-everyday", cash_posb_everyday),
    ("dbs-yuu (conditional)", cash_dbs_yuu),
]

MILES_CARDS = [
    ("hsbc-travelone 2 mpd flat", "hsbc-travelone", miles_hsbc_travelone),
    ("maybank-xl 10X cats (cap S$1,111/mo)", "maybank-xl", miles_maybank_xl),
    ("uob-ladys 4 mpd dining+5499", "uob-ladys", miles_uob_ladys),
    ("dbs-womans-world 4 mpd online", "dbs-womans-world", miles_womans_world),
    ("amex-kf-ascend 1.2->1.5 (1 Nov)", "amex-kf-ascend", miles_amex_kf_ascend),
    ("amex-kf 1.1->1.3 (1 Nov)", "amex-kf", miles_amex_kf),
    ("krisflyer-uob 1.2 base (no SIA spend)", "krisflyer-uob", miles_krisflyer_uob),
    ("ocbc-90n 1.3 flat", "ocbc-90n", lambda m: miles_flat(m, 1.3)),
    ("dbs-altitude 1.3 flat", "dbs-altitude", lambda m: miles_flat(m, 1.3)),
    ("uob-visa-signature 4 mpd CONTACTLESS (cond.)", "uob-visa-signature", miles_uob_visa_signature),
    ("sc-rewards+ 2 mpd dining / 0.4", "sc-rewards+", miles_sc_rewards_plus),
    ("ocbc-rewards 9 OCBC$ shop / 1", "ocbc-rewards", miles_ocbc_rewards),
    ("hsbc-revolution solo 10x eligible (cond.)", "hsbc-revolution-solo", miles_hsbc_revolution_solo),
]


def eval_both(fn, M):
    global RELAXED
    RELAXED = False
    a = fn(M)
    RELAXED = True
    b = fn(M)
    RELAXED = False
    return a, b


# ------------------------------------------------------------------ reporting

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("customer", nargs="?", default="CUSTOMER_A")
    ap.add_argument("--from", dest="lo", default="2026-01")
    ap.add_argument("--to", dest="hi", default="2026-11")
    a = ap.parse_args()
    M = load_spend(a.customer, a.lo, a.hi)
    n = len(M)
    tot = total(M)
    unconf = sum(v["unconf"] for v in M.values())
    print(f"customer {a.customer} | {a.lo}..{a.hi} | {n} months | confirmed spend S${tot:,.2f} "
          f"(S${tot / n:,.2f}/mo)")
    print(f"excluded S${total(M, 'excl'):,.2f} | unconfirmed S${unconf:,.2f} "
          f"(incl. S$196.20 annual fee Jul 2026 + ~S$10 FX fees + no-MCC merchant rows)")
    print("min-spend readings: strict = confirmed only; relaxed = + unconfirmed rows count toward thresholds")

    # ---- cashback cards
    rows = []
    for name, fn in CASH_CARDS:
        (sa, sb) = eval_both(fn, M)
        key = name.split(" ")[0]
        fee = FEES.get(key, (0.0, 0.0, True))
        rows.append((name, sa["cash"], sb["cash"], fee[1]))
    print("\nCASHBACK - single card, all confirmed spend, 11 months (relaxed net = after ongoing annual fee)")
    print(f"{'card':<42} {'strict S$':>9} {'S$/mo':>7} {'relax S$':>9} {'S$/mo':>7} {'fee/yr':>7} {'net/mo':>7}")
    for name, s, r, fee in sorted(rows, key=lambda x: -x[2]):
        print(f"{name:<42} {s:9,.2f} {s / n:7.2f} {r:9,.2f} {r / n:7.2f} {fee:7,.0f} {r / n - fee / 12:7.2f}")

    # ---- combos
    st_s, st_r = eval_both(stack_current, M)
    c1_s, c1_r = eval_both(combo_365_dcs, M)
    c2_s, c2_r = eval_both(combo_365_rev_dcs, M)
    c3_s, c3_r = eval_both(combo_365_amex, M)
    print("\nSTACKS / COMBOS (11 months)")
    print(f"  if Revolution applied: 365 -> Revolution -> Amex TCB  strict S${st_s['cash']:,.2f} + {st_s['miles']:,.0f} mi"
          f" | relaxed S${st_r['cash']:,.2f} + {st_r['miles']:,.0f} mi"
          f" (365 S${st_r['cash365']:,.2f} + Amex S${st_r['cash_amex']:,.2f}, HSBC pts {st_r['points']:,.0f})")
    print(f"  held only: 365 -> Amex TCB 1.5% rest (no miles)  strict S${c3_s['cash']:,.2f} ({c3_s['cash'] / n:,.2f}/mo)"
          f" | relaxed S${c3_r['cash']:,.2f} ({c3_r['cash'] / n:,.2f}/mo)")
    print(f"  365 -> DCS UP MC 2% on rest                   strict S${c1_s['cash']:,.2f} ({c1_s['cash'] / n:,.2f}/mo)"
          f" | relaxed S${c1_r['cash']:,.2f} ({c1_r['cash'] / n:,.2f}/mo)")
    print(f"  365 -> HSBC Revolution -> DCS UP MC 2% rest    strict S${c2_s['cash']:,.2f} + {c2_s['miles']:,.0f} mi"
          f" | relaxed S${c2_r['cash']:,.2f} + {c2_r['miles']:,.0f} mi")
    print(f"  break-evens vs Revolution stack (relaxed):"
          f" HSBC Revolution miles cost S${c3_r['cash'] - st_r['cash']:,.2f} for {st_r['miles']:,.0f} mi"
          f" = {(c3_r['cash'] - st_r['cash']) / st_r['miles'] * 100:.2f} c/mi;"
          f" DCS filler alone gains S${c2_r['cash'] - st_r['cash']:,.2f} ({c2_r['miles']:,.0f} mi kept);"
          f" DCS-only stack gains S${c1_r['cash'] - st_r['cash']:,.2f} for {st_r['miles']:,.0f} mi"
          f" = {(c1_r['cash'] - st_r['cash']) / st_r['miles'] * 100:.2f} c/mi")

    # ---- 365 + Revolution only: how much should 365 take?
    global RELAXED
    RELAXED = True
    p_cash = combo_365_revo_split(M, "cash")
    p_keep = combo_365_revo_split(M, "keep")
    p_mi = combo_365_revo_split(M, "miles")
    p_revo = combo_365_revo_split(M, "revo")
    RELAXED = False
    print("\nOCBC 365 + HSBC REVOLUTION ONLY (relaxed thresholds; both fees waived; 11 months)")
    for label, p in (("cash : 365 takes all 6%/3% cats + 4900 + filler", p_cash),
                     ("keep : 365 takes the S$800 minimum, best-value spend first", p_keep),
                     ("miles: 365 takes the S$800 minimum; dining/taxi + Watsons -> Revo", p_mi),
                     ("revo : Revolution only, no 365", p_revo)):
        print(f"  {label:<66} S${p['cash']:,.2f} ({p['cash'] / n:,.2f}/mo) + {p['points']:,.0f} pts"
              f" = {p['miles']:,.0f} mi ({p['miles'] / n:,.0f}/mo)")
    for label, a, b in (("keep vs cash", p_keep, p_cash), ("miles vs keep", p_mi, p_keep),
                        ("revo vs miles", p_revo, p_mi)):
        dmi = b["miles"] - a["miles"]
        print(f"  {label:<12} cash {b['cash'] - a['cash']:+,.2f} for {dmi:+,.0f} mi"
              f" = {(a['cash'] - b['cash']) / dmi * 100:.2f} c/mi" if dmi else f"  {label}: no miles difference")
    print("  3-yr scale: cash x 36/11, miles x 36/11")

    # ---- miles cards
    print("\nMILES - single card (local confirmed spend; fees appled to break-even)")
    print("break-even c/mile = KF-mile value at which the card matches the relaxed Revolution stack "
          f"(S${st_r['cash'] / n:,.2f}/mo + {st_r['miles'] / n:,.0f} KF mi/mo); "
          "lower = easier to beat the stack")
    print(f"{'card':<46} {'11-mo mi':>9} {'mi/mo':>6} {'fee/yr':>7} {'gross c/mi':>10} {'+fee c/mi':>10}")
    stack_cash_11 = st_r["cash"]
    stack_mi = st_r["miles"]
    for name, key, fn in MILES_CARDS:
        res = fn(M)
        mi = res["miles"]
        fee = FEES[key][1]
        if mi > stack_mi:
            be_g = (stack_cash_11 - 0.0) / (mi - stack_mi) * 100
            be_f = (stack_cash_11 + fee * n / 12) / (mi - stack_mi) * 100
            print(f"{name:<46} {mi:9,.0f} {mi / n:6,.0f} {fee:7,.0f} {be_g:10.2f} {be_f:10.2f}")
        else:
            print(f"{name:<46} {mi:9,.0f} {mi / n:6,.0f} {fee:7,.0f} {'n/a':>10} {'n/a':>10}")

    print("\nNOTES")
    print("  - 365 annual fee S$196.20 posted Jul 2026 (excluded from rewards); auto-waiver at S$10,000 spend/yr is met")
    print("    on 2026 spend (S$13.3k confirmed) but no waiver credit appears in the statements -> confirm with OCBC.")
    print("  - dbs-chromo requires age 21-29 at application; at 30+ it pays 1.7% flat (S$20.07/mo strict).")
    print("  - dbs-live-fresh closed to new applications from 7 Sep 2026 (existing cardholders unaffected).")
    print("  - uob-one Q4 2026 (Oct-Nov) counted at the tier of Oct/Nov (tier 2 = S$100); assumes Dec >= S$1,000.")
    print("  - uob-evol / uob-visa-signature / hsbc-revolution-solo assume mobile contactless or online for in-store rows.")
    print("  - amex-platinum (MR pts, 1.25/S$1) omitted: no miles conversion in the T&C snapshot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
