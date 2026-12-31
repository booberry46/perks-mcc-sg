"""Cross-language parity: run the Python sanitiser on JSON fixtures from stdin.

Used by parity.mjs so JS and Python are compared on identical input. Reads
`[{name, text, identities, offset}]`, writes `[{name, cleaned, report, unclassified}]`.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import sanitise


def load_identities_text(text):
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        category, _, value = line.partition(":")
        value = value.strip()
        if value:
            out.setdefault(category.strip().lower(), []).append(value)
    for values in out.values():
        values.sort(key=len, reverse=True)
    return out


def main():
    fixtures = json.load(sys.stdin)
    out = []
    for fx in fixtures:
        mapping = {}
        cleaned, report, unclassified = sanitise.sanitise(
            fx["text"], mapping, load_identities_text(fx.get("identities", "")), fx["offset"]
        )
        out.append(
            {
                "name": fx["name"],
                "cleaned": cleaned,
                "report": report,
                "unclassified": unclassified,
                "mapping": mapping,
            }
        )
    json.dump(out, sys.stdout)


if __name__ == "__main__":
    main()
