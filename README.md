# perks-mcc-sg

Drop your Singapore credit-card statements into a browser tab and see which card
really earns the most on your spending, and why.

There is no server, no sign-up and no analytics. The PDF is read inside the tab,
your name and account details are masked before anything else happens, dates are
shifted, and the file never leaves your computer. The page only fetches a small
static bundle of card rules and merchant categories.

## How it works

Bank statements print cryptic descriptors like `WEIXIN*Panduo platform Beijing CN`.
The app matches each line to its merchant category code (MCC) using a public
ledger, then works out what each card earns on that category. If a descriptor is
not in the ledger yet, it shows up under "Unconfirmed" and is left out of the
totals. It never guesses.

## What you get

- The best card for the spend you dropped in.
- A side-by-side cashback and miles comparison.
- Spend broken down by category, with the MCC shown.
- An Unconfirmed list where you can enter the MCC from your banking app.

Works with statements from Trust, OCBC, Citi and UOB. The cards modelled today
are OCBC 365, CIMB World Mastercard, HSBC Revolution, Citi Rewards and Citi
PremierMiles. The winner is the best among those cards, so read it as a
comparison of the cards we know, not as financial advice.

## Try it

The page is static, so any web server can host it. Locally:

```sh
python3 -m http.server 8765 --directory web --bind 127.0.0.1
# then open http://127.0.0.1:8765/
```

Fill in your name and address as printed on the statement so the page can mask
them, then drop one or more PDFs and press "Show my best card".

## Privacy

- Everything runs in your browser tab. Raw file contents are never uploaded.
- Your name, address, card number, NRIC and similar details are replaced with
  tokens like `PERSON_A` before anything is shown or reported.
- Dates are shifted by a random offset for the session, so intervals still make
  sense but the real dates never leave the page.
- If the page cannot recognise a value, it stops and shows you a masked preview
  instead of building a report.

## Contributing

- **Know an MCC?** On the Unconfirmed table, type the 4-digit MCC your banking
  app shows and press Record. "Send to GitHub" opens a pre-filled issue with
  your entries. Once accepted they go into the shared ledger and help everyone.
- **Found a wrong card rule?** Card rules cite the bank's T&C. Open an issue with
  the clause or the date it changed.
- **File failed to parse?** Press "Report this file to GitHub". Only the masked
  lines are included, not the statement.

## Thanks

<!-- contributors:start -->
- none yet — add `contributor: <name-or-handle>` to a ledger entry
<!-- contributors:end -->

## For developers

Repo layout, sanitiser contract, the monthly T&C refresh and the rest of the
working rules live in [CLAUDE.md](CLAUDE.md). The web app itself is described in
[web/README.md](web/README.md).
