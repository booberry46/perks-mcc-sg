# web — static client-side statement sanitiser + rewards report

Option A1: static page, no backend, no analytics. The PDF is read in the tab
with pdf.js (`vendor/` pinned 4.10.38). Statement text never leaves the tab;
the only network request is the static bundle `data/bundle.json`.

Two pages share the same modules:

- `index.html` (root, `/`) — **end-user page**: two tabs — "Check a shop / MCC"
  (default; merchant name or 4-digit MCC → one row per merchant name with its
  MCC pill, ledger / check-mcc.sg source and coloured card chips for the best
  miles cards + next + cashback (one colour per card), condition notes; no upload) and "Check my statement" (`#statement`; drop zone, summary
  tiles, miles/cashback tables, category table with "Wrong MCC?", UNCONFIRMED
  table with per-row MCC + evidence and **Record** button, contributions list
  with `contributions.json` download kept in `localStorage` until Phase 3
  GitHub submission, contributor ranking, rules footer).
- `dev.html` — **developer view**: sanitise report, verbatim tokenised
  preview, plain-text rewards report (kept for parity checks and debugging).

## Run locally

```sh
python3 -m http.server 8765 --directory web --bind 127.0.0.1
# end user: http://127.0.0.1:8765/
# developer: http://127.0.0.1:8765/dev.html
```

ES modules need http (not `file://`).

## Flow (end-user page, index.html)

Tab **Check my statement**:

1. Drop statement files. Name and address are not asked for: nothing is stored
   or uploaded, so only shaped values (card numbers, NRIC, email, phone) and
   dates are tokenised/shifted before analysis.
2. **Show my best card** — fail-closed on any unclassified value (masked preview,
   no report).
3. Tables: summary tiles, best card for all spend, cashback comparison, spend
   by MCC (with "Wrong MCC?"), UNCONFIRMED (MCC + evidence + Record), your
   contributions (localStorage + download), contributor ranking.

Tab **Check a shop / MCC** (no statement): type a merchant name or 4-digit
MCC → ledger hits, check-mcc.sg hits, and the best/next card for that code.

## Flow (developer page, dev.html)

1. Fill name and address (optional seed for the sanitiser).
2. Pick one or more statement files (PDF or text; raw or already sanitised).
3. **Sanitise & audit** runs the sanitiser on each file. If any file has an
   unclassified value the run stops fail-closed: masked preview, no report.
4. Otherwise the report section shows measured statement credits, modelled
   spend by card, best miles (with Asia Miles alternative), cashback
   comparison, top MCC rows, and the UNCONFIRMED descriptor list.

## Modules

| File | Role |
| --- | --- |
| [sanitise.js](sanitise.js) | ES-module port of [sanitise.py](../sanitise.py) |
| [statements.js](statements.js) | bank detection + statement parsers (OCBC, Citi, UOB, Trust) |
| [audit.js](audit.js) | MCC/merchant classify, per-card miles/cashback estimate |
| [credits.js](credits.js) | measured rewards lines on the statement itself |
| [report.js](report.js) | `summarise()` structured numbers + `buildReport()` plain text |
| [extract.js](extract.js) | pdf.js text extraction; skips rotated margin text |
| [checkmcc.js](checkmcc.js) | check-mcc.sg batch matching for unknown descriptors + MCC names |
| [enduser.js](enduser.js) | end-user page: renders tables, records MCC contributions |
| [data/bundle.json](data/bundle.json) | generated from `data/cards/*.yaml` + `data/mcc/` + `data/changes.yaml` |

Rebuild the bundle after changing cards or the ledger:

```sh
.venv/bin/python scripts/build_web_bundle.py
```

## Checks

- `node --test web/tests/sanitise.test.mjs` — the 12 pytest cases plus 3
  browser fixtures.
- `node web/tests/parity.mjs` — JS vs Python `sanitise.py` on the same
  fixtures.
- `node web/tests/statements_parity.mjs` — JS statement parsers vs
  `scripts/statements.py` on sanitised statements (9/9).
- `node web/tests/audit_parity.mjs` — JS classify vs `audit.py` (53/53) and
  OCBC monthly estimate (2/2 months).
- `node --test web/tests/credits.test.mjs` — measured reward-line extraction
  for OCBC, Citi cashback, Citi Miles, Trust, UOB Absolute (4/4).
- `node --test web/tests/ocbc_natural.test.mjs` — OCBC pdf.js line order
  (description first, amount last) and statement date.
- `node --test web/tests/citi_noise.test.mjs` — Citi lines with trailing
  margin digits (`... 77.74 5`, `... - K`) still parse or are ignored.

Run in `.venv` for the Python side (`pyyaml`).

## User-run parity gate on raw statements

The LLM cannot read `data/customers/*/raw/`. To check the real statements:

1. Start the server and open `http://127.0.0.1:8765/?offset=<N>` where `<N>`
   is `date_offset_days` from `data/customers/<TOKEN>/raw/offset.json`.
2. Fill the name and address fields from `data/raw/identities.local.txt`
   (addresses one line each). Email, phone, NRIC and card numbers are found
   by shape, so the form does not ask for them.
3. Pick the raw statement PDFs and run.
4. Compare the preview with the saved `sanitised/<stem>.md`: redactions and
   money should match; pdf.js and pypdf may break lines differently.

Expect the same fail-closed behaviour: a value nobody classified shows as
"NOT sanitised" with a masked preview.

## Known limits

- **Shifted dates.** Sanitised text uses the shifted timeline; the report
  shows shifted months, not calendar months. OCBC has no readable statement
  date, so the anchor is a heuristic (year token + month from txn dates).
- **No rounding or channel modelling.** HSBC/Citi bonus on online or
  contactless cannot be verified from the statement. HSBC floor rounding
  approximated per month.
- **Unparsed banks** (Amex, DBS, HSBC, UOB UNI$): the file is listed as
  "not read", it does not stop the run.
- **Estimate, not advice.** MCC is not on the statement — unconfirmed
  descriptors are listed and excluded from confirmed spend.

## Status

- Phase 1 (shell + sanitise + preview) and Phase 2 (audit + report) are in
  place. Phase 3 (contribution via GitHub device flow) and Phase 4 (Pages
  publish) are scoped in
  [studies/scope-web-app-2026-12.md](../studies/scope-web-app-2026-12.md).
