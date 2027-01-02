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

Works with statements from Trust, OCBC, Citi and UOB. 36 cards are modelled
today, from OCBC 365 to the miles cards in `data/cards/`. The winner is the
best among those cards, so read it as a comparison of the cards we know, not
as financial advice.

## Try it

Open the hosted app: <https://booberry46.github.io/perks-mcc-sg/>

The developer view is at <https://booberry46.github.io/perks-mcc-sg/dev.html>.

## Privacy

- Everything runs in your browser tab. Raw file contents are never uploaded.
- Your name, address, card number, NRIC and similar details are replaced with
  tokens like `PERSON_A` before anything is shown or reported.
- Dates are shifted by a random offset for the session, so intervals still make
  sense but the real dates never leave the page.
- If the page cannot recognise a value, it stops and shows you a masked preview
  instead of building a report.

## Contributing

Everyone is welcome — MCCs and card rules, and the design of the page itself.
Pick a form at [New issue](https://github.com/booberry46/perks-mcc-sg/issues/new/choose).

- **Design or UX idea?** The shop lookup and statement flows are early. Open a
  "Design idea" issue — a screenshot, sketch or one-line gripe is enough — or
  send a PR to `web/`. Anything that makes the page clearer for a shopper
  counts: layout, copy, colours, mobile.
- **Found a bug?** Use the "Bug report" form. If a file failed to parse, press
  "Report this file to GitHub" on the page instead: only the masked lines are
  sent, not the statement.
- **Wrong card rule?** Use the "Card rule correction" form with the bank's T&C
  clause or the date it changed. Card rules always cite a source.
- **Know an MCC?** On the Unconfirmed table, type the 4-digit MCC your banking
  app shows and press Record. "Send to GitHub" opens a pre-filled issue with
  your entries. Once accepted they go into the shared ledger and help everyone.

## Thanks

<!-- contributors:start -->
Medals 🥇🥈🥉 go to the top 3. Tiers unlock at 1, 5, 15, 50, 150, 500 confirmed ledger entries.

| Rank | Contributor | Tier | Progress | Entries |
| :---: | --- | --- | --- | ---: |
| 🥇 | **booberry46** | Lounge Lizard | ██░░░░░░░░ 23% · 27 to Mile-a-naire | 23 |
<!-- contributors:end -->

## For developers

Repo layout, sanitiser contract, the monthly T&C refresh and the rest of the
working rules live in [CLAUDE.md](CLAUDE.md). The web app itself is described in
[web/README.md](web/README.md).
