#!/usr/bin/env python3
"""Leakage sizing: rewards actually credited vs best achievable routing (perks-sg).

usage: .venv/bin/python scripts/study_leakage.py CUSTOMER_A

Actual = credits printed on the sanitised statements:
  OCBC    CASH REBATE lines (all 12 statement files)
  Citi    'earned this month' column of the CASH BACK SUMMARY table (+ unclaimed balance)
  Amex/Trust/DBS: not extracted (flattened columns / no rewards / 2 statements) - flagged in the study.
Modelled optimum = scripts/market_compare.py stacks (11 full months 2026-01..2026-11).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import market_compare as mc  # noqa: E402

SAN = ROOT / "data/customers/CUSTOMER_A/sanitised"


def actual_credits() -> dict:
    ocbc = 0.0
    ocbc_n = 0
    for f in sorted(SAN.glob("*OCBC.md")):
        for amt in re.findall(r"(\d+\.\d{2})\s*CASH REBATE", f.read_text(encoding="utf-8")):
            ocbc += float(amt)
            ocbc_n += 1
    citi_earned = 0.0
    citi_avail = 0.0
    for f in sorted(SAN.glob("*CITI.md")):
        t = f.read_text(encoding="utf-8")
        i = t.find("YOUR CASH BACK SUMMARY")
        if i < 0:
            continue
        row = re.search(
            r"\n([\d,]+\.\d{2}) ([\d,]+\.\d{2}) ([\d,]+\.\d{2}) ([\d,]+\.\d{2})"
            r" ([\d,]+\.\d{2}) ([\d,]+\.\d{2}) ([\d,]+\.\d{2})\n", "\n" + t[i : i + 600]
        )
        if row:
            citi_earned += float(row.group(2).replace(",", ""))
            citi_avail = float(row.group(7).replace(",", ""))
    return {"ocbc": ocbc, "ocbc_n": ocbc_n, "citi": citi_earned, "citi_avail": citi_avail}


def main() -> int:
    a = actual_credits()
    # pin the extraction so a format change fails loudly
    assert a["ocbc_n"] == 21 and abs(a["ocbc"] - 337.47) < 0.01, a
    assert abs(a["citi"] - 4.60) < 0.01 and abs(a["citi_avail"] - 11.74) < 0.01, a

    M = mc.load_spend("CUSTOMER_A", "2026-01", "2026-11")
    n = len(M)
    _, held = mc.eval_both(mc.combo_365_amex, M)   # 365 -> Amex TCB (cards held)
    _, dcs = mc.eval_both(mc.combo_365_dcs, M)     # 365 -> DCS UP (best market cashback stack)
    _, rev = mc.eval_both(mc.stack_current, M)     # 365 -> HSBC Revolution -> Amex TCB

    actual = a["ocbc"] + a["citi"]
    print(f"CUSTOMER_A | modelled months {n} (2026-01..2026-11) | credits = 12 OCBC + 10 Citi statements")
    print(f"actual credited        S${actual:8.2f}  (OCBC {a['ocbc']:.2f} + Citi {a['citi']:.2f}); "
          f"Citi unclaimed S${a['citi_avail']:.2f}")
    print(f"held-wallet optimum    S${held['cash']:8.2f}  ({held['cash'] / n:.2f}/mo)")
    print(f"best cashback stack    S${dcs['cash']:8.2f}  ({dcs['cash'] / n:.2f}/mo)  [adds DCS UP]")
    print(f"Revolution stack       S${rev['cash']:8.2f} + {rev['miles']:,.0f} mi  "
          f"(miles at 1.5-2 c/mi = S${rev['miles'] * 0.015:.0f}-{rev['miles'] * 0.02:.0f})")
    for label, opt in (("held-wallet", held["cash"]), ("best-cashback", dcs["cash"]),
                       ("Revolution @1.5c", rev["cash"] + rev["miles"] * 0.015),
                       ("Revolution @2.0c", rev["cash"] + rev["miles"] * 0.02)):
        gap = opt - actual
        print(f"gap vs {label:<18} S${gap:8.2f}/yr  (S${gap / 12:.2f}/mo)  capture {actual / opt:.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
