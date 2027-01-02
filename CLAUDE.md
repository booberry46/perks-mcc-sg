# perks-mcc-sg — repo working rules

Singapore credit-card perks guide. Card rules come from issuer primary
sources, customer data is sanitised before it reaches an LLM, and anything
unclassified fails closed. Structure follows patient-fabric.

## Layout

```text
data/
  raw/                        # global: identities.local.txt, mapping.json (gitignored)
  sources/                    # public: issuer T&C snapshots + text + meta.json (url, version, sha256)
    ocbc/365-credit-card/
    ocbc/rewards-exclusion-list/
    cimb/world-mastercard/
    hsbc/revolution-credit-card/
    hsbc/rewards-programme/
    citi/rewards-10x-promotion/
    citi/rewards-exclusion-list/
    citi/premiermiles-program/
    citi/thankyou-rewards/
  cards/                      # normalised earn rules, caps, fees, exclusions per card
    ocbc-365.yaml
    cimb-world-mastercard.yaml
    hsbc-revolution.yaml
    citi-rewards.yaml
    citi-premiermiles.yaml
  mcc/mcc.csv                 # 4-digit MCC -> description, each with its source
  customers/                  # gitignored: raw/ (never read by the LLM), sanitised/
    CUSTOMER_A/
      raw/                    # un-sanitised statements — never read by the LLM (gitignored)
      sanitised/              # the only readable tree; .md here, .REVIEW.md never read
      raw/offset.json         # date_offset_days, generated once per customer (raw only)
scripts/refresh.py            # monthly source hash check
scripts/build_web_bundle.py   # builds web/data/bundle.json from cards, ledger, mcc.csv
scripts/study_miles.py        # miles-card comparison on confirmed 365 spend
studies/miles-cards-2026-12.md  # HSBC Revolution / Citi Rewards / Citi PremierMiles study
scripts/study_b.py         # CUSTOMER_B tailored miles study (Lady's / HSBC / Citi / Trust stacks)
studies/customer-b-miles-2026-12.md  # CUSTOMER_B miles study, Dec 2026
sanitise.py, san.sh           # statement sanitiser
web/                          # static browser app (index.html, enduser.js, vendors)
```

One customer token per person, minted in the global `data/raw/mapping.json`,
append-only. Tokens are stable across documents (`CUSTOMER_A`, `CARD_A`,
`PERSON_A`).

## Hard constraints

- **Public repo, private statements.** `data/customers/` and `data/raw/` are
  gitignored and must never be committed. Statements are real; tokens are not.
- **Never read `data/customers/*/raw/` or `data/raw/`.** The user runs the
  sanitiser; the LLM reads `sanitised/` only. Deny rules belong in
  `.claude/settings.json`.
- **Never read `*.REVIEW.md`.** The sanitiser's fail-closed output still
  contains values nobody classified.
- **A rule with no source is not a rule.** Every card rule cites its T&C clause
  or exclusion-list entry; snapshots live in `data/sources/` with a `meta.json`.

## Sanitisation contract

- Identity redacted: names, NRIC/FIN, card numbers (full or masked), account
  numbers, phone, email, address → stable tokens.
- Money exact: amounts, merchant descriptors, rates, caps — the reasoning *is*
  the arithmetic. Merchant names stay because eligibility depends on them;
  person-to-person transfer names belong in `identities.local.txt`.
- **Dates are shifted, not kept.** One random `date_offset_days` per customer,
  applied to every date in every statement of that customer. Intervals,
  billing cycles and ordering survive; absolute dates never leave `raw/`.
- Fail closed: unclassified value → exit 1 → `<stem>.REVIEW.md`, nothing
  trusted. Exit codes: 0 clean, 1 unclassified, 2 bad usage.

## Statement intake

1. Put the PDF in `data/customers/CUSTOMER_A/raw/` (gitignored).
2. Fill `data/raw/identities.local.txt` (name as printed, card number, account
   number, address, phone, email — uncomment one line each).
3. Run `./san.sh CUSTOMER_A data/customers/CUSTOMER_A/raw/<file>.pdf`.
4. If it exits 1, read the suggested additions it prints, add them to
   `identities.local.txt`, re-run.
5. The LLM reads only `data/customers/CUSTOMER_A/sanitised/*.md`.
6. Run `./audit.sh CUSTOMER_A data/customers/CUSTOMER_A/sanitised/<file>.md`
   (one or more files; months are merged across statements) — fail-closed
   MCC eligibility ledger: exit 0 all classified, 1 unconfirmed.

## MCC confirmation

- `data/mcc/merchants.yaml` maps statement descriptors to MCCs with a recorded
  source. A descriptor with no entry is reported UNCONFIRMED; no "likely"
  classifications are allowed. Matching is substring (longest entry wins)
  unless the entry sets `exact: true`, which matches the whole normalised
  descriptor only (used for short generic matches such as `GRAB`).
- Current evidence source: check-mcc.sg merchant-decision API (checked
  2026-12-26; fields `officialStatus`, `confidence`). It is reported evidence,
  not issuer-authoritative — only OCBC's record confirms a posted transaction.
- To add a confirmation, record descriptor match, MCC, seller/merchant name,
  source and confidence in `merchants.yaml`, then re-run `audit.sh` and
  `.venv/bin/python scripts/build_web_bundle.py`.
- `data/mcc/batch/` holds the check-mcc.sg plain-text batches fetched 2026-12-31:
  921 MCC codes (826 not yet in `mcc.csv`) and 5,110 merchant entries
  (`check-mcc-merchants.txt`). Merchant-level only: a ledger entry still needs the
  statement descriptor `match`. `build_web_bundle.py` ships both in the bundle as
  `check_mcc` (codes map + compact `store\tmcc\ttype` lines); the web app's
  `checkmcc.js` matches unconfirmed descriptors against the merchant list and
  shows a "Use" suggestion (evidence records `check-mcc.sg`), or links to
  check-mcc.sg when there is no match. The same list powers the end-user
  page's "Check a shop before you pay" lookup (`searchCheckMcc` +
  `searchLedger`, no statement needed): merchant name or 4-digit MCC shows
  one row per merchant name with its MCC pill and coloured card chips
  (`bestByMcc` + `lookupOffers`: every miles card ranked by value,
  cashback chip only when it matches or beats the best miles card, `*` condition / `†` min-spend
  marks with one footnote block). MCC descriptions fall back from
  `mcc_names` (mcc.csv) to the check-mcc code list.
- Contributions arrive as GitHub issues titled `MCC contributions (n)` with a
  JSON block or an attached `contributions.json` (the end-user page prefills
  the issue while the URL is ≤ 7,000 chars; above that it downloads the file,
  opens a short issue asking to attach it, and `apply_contributions.py` reads
  the `github.com/user-attachments/files/...json` link), labelled
  `mcc-contribution`. Up to 200 records per issue.
  `.github/workflows/contributions.yml` runs `scripts/apply_contributions.py`
  on issue opened/edited/labeled. Gate: authors with `author_association`
  OWNER/MEMBER/COLLABORATOR are applied automatically; anyone else waits until
  a maintainer adds the `mcc-ok` label (re-triggers the workflow). Only
  `confirm` rows become ledger entries (`status: user_reported`,
  `confidence: limited`, `source: github issue #<n>`); `correct` rows are
  flagged in the issue comment for manual review. Entries whose `match` is
  already in the ledger are skipped; a different MCC for an existing match is
  reported, never overwritten. Applied runs rebuild the bundle, commit to
  `main`, comment and close the issue.

## Refresh plan (monthly)

- Run `python3 scripts/refresh.py` — re-fetches every URL in
  `data/sources/*/*/meta.json` and compares sha256 against the snapshot.
  CIMB blocks scripted fetches (403): use the browser, save the PDF, compare.
- Meta with a `volatile` field (raw HTML carries a per-request nonce or script:
  Amex/Citi/HSBC live pages, every HeyMax help article, SC pricing guide) prints
  `volatile` and skips the hash check — re-read the `.txt` extract by hand.
  Maybank times out and OCBC returns 403 (product pages stored via r.jina.ai).
- On CHANGED: replace the dated snapshot, re-extract text, update
  `data/cards/<card>.yaml` from the new clauses, bump `fetched` in `meta.json`.
  Append one line per finding to `data/changes.yaml`, then run
  `.venv/bin/python scripts/build_web_bundle.py` — that rebuilds the web bundle.

## Contributors

Ranked by confirmed ledger entries (each `data/mcc/merchants.yaml` entry with
a `contributor:` name or GitHub handle counts once). Tiers live in
`scripts/build_web_bundle.py` (`CONTRIBUTOR_TIERS`: Armchair Explorer 0,
Mile Curious 1, Mile Muncher 5, Lounge Lizard 15, Mile-a-naire 50,
Frequent Floater 150, Chief Miles Officer 500) and are emitted into the
bundle as `contributor_tiers`. The README `contributors` block is written by
`scripts/build_web_bundle.py` (`contributors_md`): medals 🥇🥈🥉 for the top 3,
tier, unicode progress bar to the next tier. The end-user page shows the same
ranking as a leaderboard.

## Status

- Sources for OCBC 365 (T&C wef 1 Nov 2026, exclusion list 4 Nov 2026) and
  CIMB World Mastercard (T&C wef 1 Nov 2022) snapshotted and extracted.
- Sources for HSBC Revolution (Reward Points T&C eff. 1 Apr 2026, Rewards
  Programme T&C eff. 31 Mar 2025) and Citi Rewards / Citi PremierMiles
  (10X Promotion T&C eff. 1 Apr 2024, PremierMiles Program T&C eff. 1 May 2025,
  ThankYou Rewards T&C eff. 1 Mar 2026, rewards exclusion list eff. 16 Dec 2024)
  snapshotted, hashes verified by `scripts/refresh.py`.
- Card rule YAMLs written from those sources. Points cards use `kind: points`
  with `earn` / `redemption` blocks; `audit.py` classifies MCC eligibility only
  for cashback cards. `load_card` expands MCC range strings (e.g. "6529-6540").
- Study `studies/miles-cards-2026-12.md`: miles cards vs OCBC 365 on confirmed
  2026 365 spend (`scripts/study_miles.py`).
- Study `studies/customer-b-miles-2026-12.md`: CUSTOMER_B tailored miles study on
  Jun–Dec 2026 statements (`scripts/study_b.py`, validates the Citi PremierMiles and
  Lady's models against the statement summaries).
- Study `studies/max-miles-2026-12.md`: HeyMax Max Miles — no issuer points programme
  feeds it (9 issuers checked against official partner lists); two card-earned
  currencies reach it: Trust Freedom Miles mode (1:1) and yuu Points from the DBS yuu
  Card (3.6:1); Max Miles → KrisFlyer is 0.833:1 via yuu; usable as a 1.8c FlyAnywhere
  cash-out floor on Trust Miles. Card-side claims cite issuer snapshots; Max Miles /
  yuu claims cite HeyMax / yuu snapshots (provider tier).
- Sanitiser ported from patient-fabric, adapted for card statements.
- 56 statements in raw (Jan–Dec 2026: OCBC 12, Citi 10, Trust 12, Amex 12,
  DBS 2, HSBC 8). No CIMB statements. 48 sanitised clean, 0 REVIEW. The 8
  HSBC PDFs yield no text layer and are refused (exit 2).
- `audit.sh` merges calendar months across statements. 2026 OCBC 365 ledger:
  126 unconfirmed transactions left; monthly result and gap in the audit run.
- Web app models 36 cards (11 cashback, 25 points/miles). Added 2027-01-02:
  UOB Preferred Visa, Maybank Horizon Visa Signature (miles); HSBC Live+,
  Citi Cash Back, CIMB Visa Signature, Maybank Family & Friends, UOB One,
  UOB EVOL, POSB Everyday, Citi SMRT, DBS Chromo (cashback, with caps and
  min-spend rules). Evaluator fields added for them: `bonus[].cap` (number or
  tier-aligned list, `null` = uncapped), `bonus[].tier_rates`, `bonus_rate`
  (the extra rate when `base_on_all: true` — base accrues on every eligible
  row, used by Chromo, POSB Everyday, Citi SMRT, Citi Cash Back, CIMB Visa
  Signature), `cap_period` (`month` default / `quarter` / `period`),
  `tier_period: quarter` (UOB One), `tiers[].quarterly_flat`, `top_categories`
  (Chromo top 2 by spend), `choice_categories` (F&F pick 5 of 10), and
  points-card `base_mccs` + `other_base_points` (Maybank Horizon: 1.2 mi/S$ on
  its Local Spend MCC list, 0.4 elsewhere). Known ceilings are in each YAML's
  `ponytail` note (month-by-month min-spend gate, caps on the bonus portion
  only, MYR/IDR spend not modelled). Studied but not modelled (flat 1–2% cashback, never beating miles at 1.5 c/mi): DCS Ultimate Platinum 2%, UOB UnionPay 2%, UOB Absolute 1.7%, Citi Cash Back+ 1.6%, OCBC Infinity 1.6%, SC Simply Cash 1.5%, HSBC Advance 1.5%, Amex True Cashback 1.5%, CIMB Visa Infinite 1%, Trust Freedom cashback modes, DBS yuu, DBS Live Fresh.
  Trust Freedom (Miles mode 1.3 mi/S$, `*` because the mode is chosen per quarter) added 2027-01-02. Miles YAMLs were
  added 2026-12-31 for the market-review cards plus the extra miles cards
  with snapshots: HSBC TravelOne, Maybank XL, DBS Woman's World, DBS Altitude
  Visa, Amex KF / KF Ascend, KrisFlyer UOB, OCBC 90°N / Rewards / Voyage,
  SC Journey / Visa Infinite / Rewards Plus / Beyond, UOB Lady's / Lady's
  Solitaire / Visa Signature / PRVI, BOC Elite Miles, Citi PremierMiles.
  Channel/currency/conditional rates that the evaluator cannot score are kept
  as documentation fields (`conditional_rates`, `promotions`, `outside_cap`
  notes). SC Beyond carries `earn.status_rates` (Standard / Priority Banking /
  Priority Private): the bundle emits `status_rates`, the web app shows a
  status select above the miles table, and `evaluateCard(card, rows, {status})`
  scores the chosen tier's local rate (overseas is not scored: statements have
  no foreign-currency flag). Points-card min-spend conditions (SC Visa Infinite
  S$2,000/statement cycle, UOB Visa Signature S$1,000/statement period,
  Maybank XL S$500/month) are still not applied by the evaluator.
  Amex SG exclusions are listed by merchant type with no MCC list; both Amex
  SIA YAMLs map those types to standard ISO 18245 MCCs (plus named
  public-health/utility descriptors) so the evaluator excludes them. The web
  report labels the best-card tile as confirmed spend only, notes the printed
  miles cover the whole statement, tags the card printed on the statement in
  the miles table, and compares the two on the same confirmed spend. No YAML yet: Trust Link, SC Smart,
  DCS, CIMB Visa Infinite, UOB Absolute/UnionPay, OCBC Infinity, Amex Platinum
  (no miles conversion).
- Next: dashboard; card rule YAMLs for NXT / CIMB once statements exist.
