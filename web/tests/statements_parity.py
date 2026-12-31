#!/usr/bin/env python3
"""Python side of the statements.js parity check: parse the given sanitised
statement files and print JSON [{file, bank, stmtDate, txns}] in shifted dates."""
from __future__ import annotations

import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import statements as st  # noqa: E402

TXN = re.compile(r"^\s+(\d{2})/(\d{2})\s+(-?[\d,]+\.\d{2})(?:-\d{4})?\s*(.*)$")


def _date_num(year, anchor, day, month):
    cand = date(year, month, day)
    if cand > anchor + timedelta(days=45):
        cand = date(year - 1, month, day)
    return cand


def _sections(lines):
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


def parse_ocbc(lines, text):
    ym = re.search(r"\b(20\d{2})\b", text)
    year = int(ym.group(1)) if ym else 2026
    seen = set()
    for line in lines:
        m = TXN.match(line)
        if m:
            seen.add(int(m.group(2)))
    max_month = max(seen) if seen else 1
    anchor_month = 1 if (1 in seen and 12 in seen) else max_month
    anchor = date(year, anchor_month, 15)
    sections = _sections(lines)
    out = []
    for i, line in enumerate(lines):
        m = TXN.match(line)
        if not m:
            continue
        dd, mm, amt, desc = m.groups()
        sec = next((s for s in sections if s[1] <= i < s[2]), None)
        out.append({
            "card": sec[0] if sec else None,
            "date": _date_num(year, anchor, int(dd), int(mm)).isoformat(),
            "amount": float(amt.replace(",", "")),
            "desc": desc.strip(), "fx": False, "fx_ccy": None,
        })
    return out


def main(paths):
    result = []
    for p in paths:
        path = Path(p)
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if "Citibank Singapore Ltd" in text:
            bank = "citi"
        elif "United Overseas Bank Limited" in text:
            bank = "uob"
        elif "Trust Bank Singapore Limited" in text:
            bank = "trust"
        elif re.search(r"^\s*OCBC\b.*CREDIT CARD\s*$", text, re.M):
            bank = "ocbc"
        else:
            bank = None
        if bank is None:
            result.append({"file": p, "bank": None, "stmtDate": None, "txns": []})
            continue
        if bank == "ocbc":
            result.append({"file": p, "bank": bank, "stmtDate": None,
                           "txns": parse_ocbc(lines, text)})
            continue
        sd = st.statement_date(lines)
        txns = {"citi": st.parse_citi, "uob": st.parse_uob, "trust": st.parse_trust}[bank](lines, sd)
        result.append({
            "file": p, "bank": bank, "stmtDate": sd.isoformat(),
            "txns": [{**t, "date": t["date"].isoformat()} for t in txns],
        })
    print(json.dumps(result))


if __name__ == "__main__":
    main(sys.argv[1:])
