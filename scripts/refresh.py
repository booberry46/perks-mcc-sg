#!/usr/bin/env python3
"""Re-fetch every tracked source and compare its sha256 with the snapshot.

usage: python3 scripts/refresh.py

Exit 0 = nothing changed, 1 = a source changed, 2 = a source could not be fetched.
On CHANGED: replace the snapshot, update meta.json, then re-read the T&C and
update data/cards/<card>.yaml.
"""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data" / "sources"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def main() -> int:
    status = 0
    for meta_path in sorted(SOURCES.glob("*/*/meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        label = str(meta_path.parent.relative_to(ROOT))
        if meta.get("volatile"):
            # Page body carries a per-request nonce/ID, so the raw hash changes on
            # every fetch. Re-read the .txt extract by hand on the review date.
            print(f"volatile  {label}: hash check skipped ({meta['volatile']})")
            continue
        try:
            body = fetch(meta["url"])
        except (urllib.error.URLError, OSError) as error:
            print(f"BLOCKED   {label}: {error}")
            status = max(status, 2)
            continue
        digest = hashlib.sha256(body).hexdigest()
        if digest == meta["sha256"]:
            print(f"unchanged {label}")
        else:
            print(f"CHANGED   {label}: {meta['sha256'][:12]} -> {digest[:12]} ({len(body)} bytes)")
            status = max(status, 1)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
