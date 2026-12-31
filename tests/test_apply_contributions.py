import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import apply_contributions as ac

LEDGER = """# test ledger
entries:
  - match: "KOUFU"
    merchant: "Koufu"
    mcc: "5814"
    status: officially_verified
    confidence: high
"""


def issue(body, assoc="OWNER", labels=(), number=7, login="kent"):
    return {"number": number, "user": {"login": login}, "author_association": assoc,
            "labels": [{"name": n} for n in labels], "body": body}


def block(rows):
    return "MCC contribution submission\n\n```json\n" + json.dumps(rows) + "\n```\n"


def row(desc, mcc, **kw):
    return {"action": "confirm", "descriptor": desc, "current_mcc": None,
            "proposed_mcc": mcc, "evidence": "banking app", **kw}


def run(tmp_path, iss):
    ledger = tmp_path / "merchants.yaml"
    if not ledger.exists():
        ledger.write_text(LEDGER, encoding="utf-8")
    return ac.process(iss, ledger_path=ledger, today="2026-12-31"), ledger


def test_owner_applies_and_rerun_is_idempotent(tmp_path):
    iss = issue(block([row("GIGI COFFEE-ST GILES JB", "5812"), row("KOUFU", "5814")]))
    res, ledger = run(tmp_path, iss)
    assert res["status"] == "applied"
    entries = yaml.safe_load(ledger.read_text())["entries"]
    assert len(entries) == 2
    new = entries[1]
    assert new == {"match": "GIGI COFFEE-ST GILES JB", "merchant": "GIGI COFFEE-ST GILES JB",
                   "mcc": "5812", "path": "unknown", "status": "user_reported",
                   "confidence": "limited", "source": "github issue #7", "contributor": "kent"}
    res2, _ = run(tmp_path, iss)
    assert res2["status"] == "nochange"
    assert len(yaml.safe_load(ledger.read_text())["entries"]) == 2


def test_untrusted_author_waits_for_label(tmp_path):
    iss = issue(block([row("GIGI COFFEE", "5812")]), assoc="NONE", login="stranger")
    res, ledger = run(tmp_path, iss)
    assert res["status"] == "needs_approval"
    assert ledger.read_text() == LEDGER
    iss["labels"] = [{"name": "mcc-ok"}]
    res, ledger = run(tmp_path, iss)
    assert res["status"] == "applied"
    assert ac.yaml.safe_load(ledger.read_text())["entries"][-1]["contributor"] == "stranger"


def test_contributor_is_sanitised_and_falls_back_to_login(tmp_path):
    rows = [row("SHOP A", "5411", contributor='evil"; \n contributor: "x'),
            row("SHOP B", "5411", contributor="—")]
    res, ledger = run(tmp_path, issue(block(rows), login="alice"))
    assert res["status"] == "applied"
    names = [e["contributor"] for e in yaml.safe_load(ledger.read_text())["entries"][1:]]
    assert names == ["evil contributor x", "alice"]


def test_invalid_mcc_and_descriptor_rejected(tmp_path):
    rows = [row("SHOP A", "544"), row("SHOP B", "abcd"),
            {"action": "confirm", "descriptor": "X", "proposed_mcc": "5411", "evidence": "banking app"},
            {"action": "confirm", "descriptor": "SHOP C", "proposed_mcc": "5411", "evidence": "y"}]
    res, ledger = run(tmp_path, issue(block(rows)))
    assert res["status"] == "invalid"
    assert "must be 4 digits" in res["comment"] and "needs 3–80" in res["comment"]
    assert ledger.read_text() == LEDGER


def test_any_four_digit_mcc_and_punctuated_descriptor_accepted(tmp_path):
    # 5441 is a real MCC missing from the partial mcc.csv: record it with a note.
    rows = [row("DDULEJUILEU MYEONGDONGYEOSeoul KR", "5441"),
            row("CO., LTD. TABLE 1157039SEOUL KR", "5812")]
    res, ledger = run(tmp_path, issue(block(rows)))
    assert res["status"] == "applied"
    assert "MCC `5441` has no description in data/mcc/mcc.csv" in res["comment"]
    entries = yaml.safe_load(ledger.read_text())["entries"][1:]
    assert [(e["match"], e["mcc"]) for e in entries] == [
        ("DDULEJUILEU MYEONGDONGYEOSEOUL KR", "5441"),
        ("CO., LTD. TABLE 1157039SEOUL KR", "5812"),
    ]


def test_duplicate_rows_within_one_issue_applied_once(tmp_path):
    res, ledger = run(tmp_path, issue(block([row("SHOP D", "5411"), row("SHOP D", "5411")])))
    assert res["status"] == "applied"
    assert "Applied 1 new entry" in res["comment"] and "skipped 1" in res["comment"]
    assert len(yaml.safe_load(ledger.read_text())["entries"]) == 2


def test_conflicting_mcc_not_overwritten(tmp_path):
    res, ledger = run(tmp_path, issue(block([row("KOUFU", "5812")])))
    assert res["status"] == "nochange"
    assert "already recorded as 5814" in res["comment"]
    assert yaml.safe_load(ledger.read_text())["entries"][0]["mcc"] == "5814"


def test_correct_action_is_not_a_ledger_entry(tmp_path):
    row_c = {"action": "correct", "descriptor": "5814 Restaurants", "current_mcc": "5814",
             "proposed_mcc": "5812", "evidence": "wrong"}
    res, ledger = run(tmp_path, issue(block([row_c])))
    assert res["status"] == "nochange"
    assert ledger.read_text() == LEDGER


def test_too_many_or_missing_block(tmp_path):
    res, _ = run(tmp_path, issue("no block here"))
    assert res["status"] == "invalid"
    res, _ = run(tmp_path, issue(block([row(f"SHOP {i}", "5411") for i in range(21)])))
    assert res["status"] == "invalid"
