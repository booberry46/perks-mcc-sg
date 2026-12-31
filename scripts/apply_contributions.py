#!/usr/bin/env python3
"""Apply MCC contributions from one GitHub issue to data/mcc/merchants.yaml.

Usage: apply_contributions.py <issue.json>

<issue.json> is the GitHub issue object (from `gh api repos/.../issues/N` or the
event payload). The gate: a contribution is written to the ledger only when the
issue author is OWNER/MEMBER/COLLABORATOR, or a maintainer has added the
`mcc-ok` label. Everyone else is parked with a comment asking for approval.

Prints one JSON object {"status", "comment"} on stdout. status is one of:
  applied         new entries appended to the ledger
  nochange        nothing new: every confirm is already in the ledger
  needs_approval  untrusted author, no `mcc-ok` label yet
  invalid         the JSON block is missing or has bad rows (comment says which)
"""
import csv
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "data/mcc/merchants.yaml"
MCC_CSV = ROOT / "data/mcc/mcc.csv"
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
LABEL = "mcc-ok"
MAX_ITEMS = 200

DESC_MIN, DESC_MAX = 3, 80
NAME_RE = re.compile(r"[^A-Za-z0-9 _.-]")
ATTACH_RE = re.compile(r"https://github\.com/user-attachments/files/\d+/[^\s)\]>\"'?]+\.json")


def load_codes(path=MCC_CSV) -> set[str]:
    with open(path, newline="", encoding="utf-8") as f:
        return {str(r["code"]).strip() for r in csv.DictReader(f)}


def _records_from(data, source: str):
    if not isinstance(data, list):
        return None, f"{source} must be a list of records"
    if not 1 <= len(data) <= MAX_ITEMS:
        return None, f"expected 1–{MAX_ITEMS} records, got {len(data)}"
    return data, None


def _fetch_attachment(url: str) -> str:
    headers = {"User-Agent": "perks-mcc-sg-bot", "Accept": "application/json"}
    token = os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")


def parse_block(body: str, fetch=None):
    body = body or ""
    m = re.search(r"```json\s*\n(.*?)```", body, re.S)
    if m:
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError as e:
            return None, f"```json block is not valid JSON ({e.msg} at char {e.pos})"
        return _records_from(data, "```json block")
    a = ATTACH_RE.search(body)
    if not a:
        return None, "no ```json block or attached .json file in the issue body"
    url = a.group(0)
    try:
        raw = (fetch or _fetch_attachment)(url)
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, f"attached file {url.rsplit('/', 1)[-1]} is not valid JSON ({e})"
    except Exception as e:
        return None, f"could not read attached file {url.rsplit('/', 1)[-1]} ({e})"
    return _records_from(data, "attached file")


def clean_name(value, fallback) -> str:
    def scrub(s):
        return " ".join(NAME_RE.sub("", str(s or "")).split())[:40]
    name = scrub(value)
    if not name or set(name) <= {"-"}:
        name = scrub(fallback)
    return name or "anonymous"


def validate(records, codes: set[str], author: str, issue_no: int):
    good, errors, notes = [], [], []
    for i, r in enumerate(records, 1):
        if not isinstance(r, dict):
            errors.append(f"row {i}: not an object")
            continue
        action = str(r.get("action") or "").strip().lower()
        desc = " ".join(str(r.get("descriptor") or "").upper().split())
        mcc = str(r.get("proposed_mcc") or "").strip()
        ev = " ".join(str(r.get("evidence") or "").split())
        if action == "correct":
            notes.append(f"row {i}: `correct` for `{desc[:60]}` — category-label corrections are not "
                         "merchant ledger entries and were not applied; a maintainer will look at it")
            continue
        if action != "confirm":
            errors.append(f"row {i}: action must be `confirm` (got `{action[:20]}`)")
            continue
        if (not DESC_MIN <= len(desc) <= DESC_MAX
                or not all(0x20 <= ord(ch) <= 0x7E for ch in desc)
                or not any(ch.isalnum() for ch in desc)):
            errors.append(f"row {i}: descriptor `{desc[:40]}` needs {DESC_MIN}–{DESC_MAX} printable ASCII "
                          "characters and at least one letter or digit")
            continue
        if not re.fullmatch(r"\d{4}", mcc):
            errors.append(f"row {i}: MCC `{mcc[:8]}` must be 4 digits")
            continue
        if mcc not in codes:
            notes.append(f"row {i}: MCC `{mcc}` has no description in data/mcc/mcc.csv — recorded; the "
                         "category name shows blank until the code is added to the CSV")
        if not 3 <= len(ev) <= 200:
            errors.append(f"row {i}: evidence must be 3–200 characters")
            continue
        good.append({
            "match": desc,
            "merchant": desc,
            "mcc": mcc,
            "path": "unknown",
            "status": "user_reported",
            "confidence": "limited",
            "source": f"github issue #{issue_no}",
            "contributor": clean_name(r.get("contributor"), author),
        })
    return good, errors, notes


def append_entries(ledger_path: Path, number: int, records: list[dict], today: str):
    lines = ["", f"  # --- github issue #{number}, {today} ---", ""]
    for r in records:
        lines += [
            f"  - match: {json.dumps(r['match'])}",
            f"    merchant: {json.dumps(r['merchant'])}",
            f"    mcc: {json.dumps(r['mcc'])}",
            f"    path: {r['path']}",
            f"    status: {r['status']}",
            f"    confidence: {r['confidence']}",
            f"    source: {json.dumps(r['source'])}",
            f"    contributor: {json.dumps(r['contributor'])}",
            "",
        ]
    old = ledger_path.read_text(encoding="utf-8")
    if not old.endswith("\n"):
        old += "\n"
    ledger_path.write_text(old + "\n".join(lines), encoding="utf-8")
    try:
        parsed = yaml.safe_load(ledger_path.read_text(encoding="utf-8"))
        if len(parsed.get("entries") or []) != len(yaml.safe_load(old).get("entries") or []) + len(records):
            raise ValueError("entry count mismatch after append")
    except Exception:
        ledger_path.write_text(old, encoding="utf-8")
        raise


def process(issue: dict, ledger_path: Path = LEDGER, mcc_csv: Path = MCC_CSV, today: str | None = None,
            fetch=None) -> dict:
    number = int(issue["number"])
    author = ((issue.get("user") or {}).get("login") or "")
    assoc = str(issue.get("author_association") or "").upper()
    labels = [l.get("name") for l in (issue.get("labels") or []) if isinstance(l, dict)]
    records, err = parse_block(issue.get("body") or "", fetch=fetch)
    if err:
        return {"status": "invalid", "comment": f"Could not apply this contribution: {err}."}
    good, errors, notes = validate(records, load_codes(mcc_csv), author, number)
    if errors:
        return {"status": "invalid",
                "comment": "Could not apply this contribution:\n\n" + "\n".join(f"- {e}" for e in errors)}
    if not good:
        return {"status": "nochange",
                "comment": "Nothing to apply.\n\n" + "\n".join(f"- {n}" for n in notes)}
    if not (assoc in TRUSTED or LABEL in labels):
        return {"status": "needs_approval",
                "comment": "Thanks! This contribution is waiting for a maintainer to review it. "
                           f"A maintainer will add the `{LABEL}` label to approve and apply it."}

    ledger = yaml.safe_load(ledger_path.read_text(encoding="utf-8"))
    existing = {}
    for e in ledger.get("entries") or []:
        if e.get("match"):
            existing.setdefault(str(e["match"]).upper(), e)
    new, dupes, conflicts = [], [], []
    for rec in good:
        e = existing.get(rec["match"])
        if e is None:
            existing[rec["match"]] = rec
            new.append(rec)
        elif str(e.get("mcc")) == rec["mcc"]:
            dupes.append(rec)
        else:
            conflicts.append(f"`{rec['match']}` is already recorded as {e.get('mcc')} "
                             f"({e.get('status')}); this issue says {rec['mcc']} — left unchanged, "
                             "a maintainer will look at it")

    if new:
        append_entries(ledger_path, number, new, today or datetime.now(timezone.utc).strftime("%Y-%m-%d"))

    parts = []
    if new:
        parts.append(f"Applied {len(new)} new entr{'y' if len(new) == 1 else 'ies'} to the ledger "
                     "(status `user_reported`, confidence `limited`):\n\n"
                     + "\n".join(f"- `{r['match']}` → {r['mcc']}" for r in new))
    if dupes:
        parts.append(f"Already in the ledger, skipped {len(dupes)}:\n\n"
                     + "\n".join(f"- `{r['match']}` → {r['mcc']}" for r in dupes))
    if conflicts:
        parts.append("Conflicts, not applied:\n\n" + "\n".join(f"- {c}" for c in conflicts))
    if notes:
        parts.append("\n".join(f"- {n}" for n in notes))
    status = "applied" if new else "nochange"
    return {"status": status, "comment": "\n\n".join(parts)}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: apply_contributions.py <issue.json>", file=sys.stderr)
        return 2
    issue = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(process(issue), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
