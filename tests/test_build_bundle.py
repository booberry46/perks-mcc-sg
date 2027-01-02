import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_web_bundle as bb


def test_contributors_md_medals_tiers_progress():
    assert bb.contributors_md([]).startswith("- none yet")
    md = bb.contributors_md([
        {"name": "alice", "entries": 520},
        {"name": "erin", "entries": 160},
        {"name": "bob", "entries": 7},
        {"name": "carol", "entries": 3},
        {"name": "dan", "entries": 1},
    ])
    lines = md.splitlines()
    assert "Tiers unlock at 1, 5, 15, 50, 150, 500" in lines[0]
    rows = lines[4:]
    assert rows[0] == "| 🥇 | **alice** | Chief Miles Officer | ██████████ Max | 520 |"
    assert rows[1] == "| 🥈 | **erin** | Frequent Floater | ░░░░░░░░░░ 3% · 340 to Chief Miles Officer | 160 |"
    assert rows[2] == "| 🥉 | **bob** | Mile Muncher | ██░░░░░░░░ 20% · 8 to Lounge Lizard | 7 |"
    assert rows[3] == "| 4 | **carol** | Mile Curious | █████░░░░░ 50% · 2 to Mile Muncher | 3 |"
    assert rows[4] == "| 5 | **dan** | Mile Curious | ░░░░░░░░░░ 0% · 4 to Mile Muncher | 1 |"


def test_check_mcc_batch_in_bundle():
    cm = bb.load_check_mcc()
    assert len(cm["codes"]) == 921
    assert cm["codes"]["5814"] == "Fast Food Restaurants"
    lines = cm["merchants"].splitlines()
    assert len(lines) == 5110
    assert "The Coffee Bean & Tea Leaf\t5814\toffline" in lines
    assert not any("\\u" in l for l in lines)


def test_sc_beyond_status_rates_in_bundle_shape():
    card = yaml.safe_load((ROOT / "data/cards/sc-beyond.yaml").read_text(encoding="utf-8"))
    out = bb.norm_card(card)
    assert out["base_points"] == 1.5
    assert [(t["id"], t["local"], t["overseas"]) for t in out["status_rates"]] == [
        ("standard", 1.5, 3.0), ("priority", 2.0, 3.5), ("priority_private", 2.0, 4.0),
    ]
    assert out["status_rates"][2]["overseas_dining"] == 8.0
    # Cards without status tiers do not get the key.
    plain = bb.norm_card(yaml.safe_load((ROOT / "data/cards/hsbc-travelone.yaml").read_text(encoding="utf-8")))
    assert "status_rates" not in plain
