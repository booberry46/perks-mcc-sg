# check-mcc.sg batch (fetched 2026-12-31)

Public data pulled from <https://www.check-mcc.sg>, kept here as plain-text
batches for ledger work. Merchant-level evidence, not issuer-authoritative:
the ledger still records one `match` per statement descriptor.

| File | Contents |
| --- | --- |
| `check-mcc-mcc-codes.txt` | 921 MCC codes from `https://www.check-mcc.sg/api/mcc` — `code<TAB>type` |
| `check-mcc-codes-not-in-mcc-csv.txt` | 826 of those codes not yet in `data/mcc/mcc.csv` |
| `check-mcc-merchants.txt` | 5,110 merchant entries from the public home page payload — `store<TAB>mcc<TAB>category<TAB>path` (`offline`/`online`) |

Both files also ship in `web/data/bundle.json` as `check_mcc` (built by
`scripts/build_web_bundle.py`), which the web app uses to suggest an MCC for
unknown descriptors.

Refresh: re-fetch `https://www.check-mcc.sg/api/mcc` and the home page HTML,
then regenerate these files and rebuild the bundle. Do not add a code or merchant
to `data/mcc/` without a ledger entry that names its source.
