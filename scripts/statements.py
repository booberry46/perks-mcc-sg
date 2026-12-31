#!/usr/bin/env python3
"""Parse sanitised credit-card statements from Citi, Trust and UOB formats.

Reads data/customers/<customer>/sanitised/*.md only. Dates in the sanitised
text are shifted; the customer's offset from raw/offset.json maps them back to
real calendar dates, exactly as audit.py does for OCBC statements.

Each transaction is a dict: real date, bank, card, descriptor, amount (S$,
positive for purchases; credits/payments are skipped).
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
import sys
sys.path.insert(0, str(ROOT))

MONTHS = {m: i for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}

CITI_STMT = re.compile(r"Statement Date ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
CITI_TXN = re.compile(
    r"^\s*(\d{2}) ([A-Z]{3}) (.+?)\s+(\(?[\d,]+\.\d{2}\)?)\s*$")
UOB_STMT = re.compile(r"Statement Date\s+(\d{2})\s+([A-Z]{3})\s+(\d{4})")
UOB_TXN = re.compile(r"^(\d{2}) ([A-Z]{3}) (\d{2}) ([A-Z]{3})\s+(.*)$")
UOB_AMT = re.compile(r"^\s*(-?[\d,]+\.\d{2})\s*(CR|DR)?\s*$")
UOB_CARDS = ("UOB ABSOLUTE CASHBACK AMEX", "UOB ONE CARD", "LADY'S CARD")
TRUST_CYCLE = re.compile(
    r"Statement cycle .*? - (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})")
TRUST_TXN = re.compile(r"^(\d{2}) ([A-Z][a-z]{2}) (\d{2}) ([A-Z][a-z]{2})(.*)$")
TRUST_RATE = re.compile(r"1 [A-Z]{3} = [\d.]+ SGD")
# amount order on the row is "Amount in FCY  Amount in SGD"
TRUST_FX_INLINE = re.compile(
    r"1 [A-Z]{3} = [\d.]+ SGD\s+[\d,]+\.\d{2} [A-Z]{3}\s+([+-]?[\d,]+\.\d{2})")
TRUST_CARD_LABELS = ("Cashback credit card", "Freedom credit card",
                     "Link credit card")


def _num(text: str) -> float:
    return float(text.replace(",", ""))


# Credits that are not spend: payments, cashback and fee reversals. Merchant
# refunds are kept, as a negative amount, because they reverse miles earned.
# "PAYMENT" alone would skip a merchant refund such as
# "KOPITIAM FP APP PAYMENTS", so name the payment rails.
_NON_SPEND = re.compile(
    r"(?i)FAST (?:INCOMING|CREDIT) PAYMENT|CREDIT CARD PAYMENT|CCRD"
    r"|PAYMENT AT AXS|PAYMENT THANK|CASHBACK|FEE|REVERSAL|INTEREST")
_FEE = re.compile(r"(?i)\bFEE\b|MEMBERSHIP|ANNUAL|OVER LIMIT")


def _norm_card(card: str) -> str:
    up = card.upper()
    if up.startswith("CITI PREMIERMILES"):
        return "Citi PremierMiles"
    return card


def _date(stmt_year: int, stmt_date: date, day: int, mon: str) -> date:
    """Year for a day-month printed without one: nearest before the statement."""
    m = MONTHS.get(mon.upper())
    if m is None:
        raise ValueError(f"bad month {mon!r}")
    cand = date(stmt_year, m, day)
    if cand > stmt_date + timedelta(days=45):
        cand = cand.replace(year=stmt_year - 1)
    return cand


def parse_citi(lines: list[str], stmt_date: date) -> list[dict]:
    out: list[dict] = []
    in_sec, card = False, ""
    last = None
    for line in lines:
        s = line.strip()
        if "TRANSACTIONS FOR" in s:
            in_sec, card = True, s.split("TRANSACTIONS FOR", 1)[1].strip()
            last = None
            continue
        if s.startswith("GRAND TOTAL"):
            in_sec, last = False, None
            continue
        if not in_sec:
            continue
        m = CITI_TXN.match(line)
        if m:
            dd, mon, desc, amt = m.groups()
            desc = desc.strip()
            credit = amt.startswith("(")
            last = None
            if credit and _NON_SPEND.search(desc):
                continue
            if not credit and _FEE.search(desc):
                continue
            value = _num(amt.strip("()"))
            txn = _date(stmt_date.year, stmt_date, int(dd), mon)
            last = {"card": _norm_card(card), "date": txn,
                    "amount": -value if credit else value, "desc": desc,
                    "fx": False, "fx_ccy": None}
            out.append(last)
            continue
        # "FOREIGN AMOUNT WON 528,500.00" sits on the row below a foreign charge
        fm = re.match(r"FOREIGN AMOUNT ([A-Z]{3})\b", s)
        if fm and last is not None:
            last["fx"] = True
            last["fx_ccy"] = fm.group(1)
    return out


def parse_uob(lines: list[str], stmt_date: date) -> list[dict]:
    out: list[dict] = []
    cur = None
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        if s in UOB_CARDS:
            cur = s
            i += 1
            continue
        m = UOB_TXN.match(s)
        if cur and m:
            _post_d, post_m, d, mon, rest = m.groups()
            desc = rest.strip()
            amt_line = None
            if i + 1 < n and "Ref No" in lines[i + 1]:
                if i + 2 < n and UOB_AMT.match(lines[i + 2]):
                    amt_line = lines[i + 2]
                    i += 3
                else:
                    i += 1
                    continue
            else:
                am = UOB_AMT.search(desc)
                if not am:
                    i += 1
                    continue
                amt_line = desc
                desc = desc[:am.start()].strip()
                i += 1
            am = UOB_AMT.match(amt_line.strip())
            if am:
                credit = am.group(2) == "CR"
                if (credit and _NON_SPEND.search(desc)) or (
                        not credit and _FEE.search(desc)):
                    continue
                value = _num(am.group(1))
                txn = _date(stmt_date.year, stmt_date, int(d), mon)
                out.append({"card": cur, "date": txn,
                            "amount": -value if credit else value,
                            "desc": desc, "fx": False, "fx_ccy": None})
            continue
        i += 1
    return out


def parse_trust(lines: list[str], stmt_date: date) -> list[dict]:
    out: list[dict] = []
    cur = "Cashback credit card"
    i, n = 0, len(lines)
    while i < n:
        s = lines[i].strip()
        if s in TRUST_CARD_LABELS:
            cur = s
            i += 1
            continue
        m = TRUST_TXN.match(s)
        if not m:
            i += 1
            continue
        dd, mon, _pdd, _pmon, rest = m.groups()
        rest = rest.strip()
        # a block row has nothing after the two dates
        block = [rest] if rest else []
        j = i + 1
        if not rest:
            while j < n and not TRUST_TXN.match(lines[j].strip()):
                block.append(lines[j].strip())
                j += 1
        i = j
        text = " ".join(block)
        if not text or text.startswith("Previous balance"):
            continue
        if "Total outstanding balance" in text:
            continue
        amount = None
        credit = False
        # FX row: rate ... SGD; SGD amount is the figure after "SGD" when the
        # whole row is on one line, else the last figure of the final line.
        fx = TRUST_FX_INLINE.search(text)
        if fx:
            raw = fx.group(1)
            credit = raw.startswith(("+", "-"))
            amount = abs(_num(raw))
            desc = text[:fx.start()].strip()
        elif TRUST_RATE.search(text):
            last = block[-1].strip()
            parts = re.findall(r"[+-]?[\d,]+\.\d{2}", last)
            if not parts:
                continue
            amount = abs(_num(parts[-1]))
            credit = parts[-1].startswith("-") or last.startswith("+")
            desc = " ".join(b for b in block if not TRUST_RATE.fullmatch(b.strip())
                            and not re.fullmatch(r"[A-Z]{2,3}", b.strip()))
            desc = re.sub(r"[+-]?[\d,]+\.\d{2} [A-Z]{3} [+-]?[\d,]+\.\d{2}$", "", desc).strip()
        else:
            m2 = re.search(r"([+-]?[\d,]+\.\d{2})\s*$", text)
            if not m2:
                continue
            raw = m2.group(1)
            credit = raw.startswith("+") or raw.startswith("-")
            amount = abs(_num(raw))
            desc = text[:m2.start()].strip()
        if amount is None:
            continue
        if credit and _NON_SPEND.search(desc):
            continue
        if not credit and _FEE.search(desc):
            continue
        txn = _date(stmt_date.year, stmt_date, int(dd), mon)
        rate = re.search(r"1 ([A-Z]{3}) = [\d.]+ SGD", text)
        out.append({"card": cur, "date": txn,
                    "amount": -amount if credit else amount, "desc": desc,
                    "fx": bool(fx or rate),
                    "fx_ccy": (rate.group(1) if rate else
                               re.search(r"([A-Z]{3})\s+[+-]?[\d,]+\.\d{2}$", text).group(1)
                               if re.search(r"([A-Z]{3})\s+[+-]?[\d,]+\.\d{2}$", text) else None)})
    return out


def statement_date(lines: list[str]) -> date:
    text = "\n".join(lines)
    m = CITI_STMT.search(text)
    if m:
        return date(int(m.group(3)), MONTHS[m.group(1).upper()[:3]], int(m.group(2)))
    m = UOB_STMT.search(text)
    if m:
        return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)))
    m = TRUST_CYCLE.search(text)
    if m:
        return date(int(m.group(3)), MONTHS[m.group(2).upper()], int(m.group(1)))
    raise ValueError("no statement date found")


def parse_file(path: Path, offset_days: int) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    stmt = statement_date(lines)
    text = "\n".join(lines)
    if "Citibank Singapore Ltd" in text:
        bank, txns = "citi", parse_citi(lines, stmt)
    elif "United Overseas Bank Limited" in text:
        bank, txns = "uob", parse_uob(lines, stmt)
    elif "Trust Bank Singapore Limited" in text:
        bank, txns = "trust", parse_trust(lines, stmt)
    else:
        return []
    for t in txns:
        t["real"] = t["date"] - timedelta(days=offset_days)
        t["bank"] = bank
        t["source"] = path.name
    return txns


def load(customer: str) -> list[dict]:
    import audit
    offset = audit.load_offset(customer)
    out: list[dict] = []
    seen: set[str] = set()
    import hashlib
    for path in sorted((DATA / "customers" / customer / "sanitised").glob("*.md")):
        # a duplicate source PDF (same statement) yields an identical san file
        digest = hashlib.md5(path.read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        out.extend(parse_file(path, offset))
    return sorted(out, key=lambda t: t["real"])


if __name__ == "__main__":
    import sys
    from collections import defaultdict
    cust = sys.argv[1] if len(sys.argv) > 1 else "CUSTOMER_B"
    txns = load(cust)
    by = defaultdict(lambda: [0, 0.0])
    for t in txns:
        k = (t["real"].strftime("%Y-%m"), t["bank"], t["card"])
        by[k][0] += 1
        by[k][1] += t["amount"]
    for k in sorted(by):
        print(k, by[k][0], f"S${by[k][1]:.2f}")
    print("total", len(txns), f"S${sum(t['amount'] for t in txns):.2f}")
