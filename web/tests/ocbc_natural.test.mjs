// OCBC text as extracted by pdf.js in the browser (description first, amount last)
// must parse the same way as the pypdf column order (amount first).
// Run: node --test web/tests/ocbc_natural.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { parseStatement } from "../statements.js";
import { statementCredits } from "../credits.js";

const TEXT = `OCBC Bank
OCBC NXT CREDIT CARD
PERSON_A CARD_B
LAST MONTH'S BALANCE 533.00
28/03 PAYMENT BY INTERNET (533.00)
23/03 SHOPEE SG MP $129.71 001/003 43.71
01/04 -3678 SHOPEE SG MP SINGAPORE SG 30.00
11/04 HEALTHHUB $472.40 001/003 158.40
14/04 CASH REBATE (1.60)
SUBTOTAL 850.55
OCBC 365 CREDIT CARD
CARD_C
12/03 -4770 BUS/MRT REF_A SINGAPORE SG 2.87
14/03 CCY CONVERSION FEE 0.73
05/04 -4770 SB325-SOUTHKEY MEGA JOHOR BAHRU MY 10.81
FOREIGN CURRENCY MYR 33.40
14/04 CASH REBATE (22.24)
SUBTOTAL 2,062.53
NAME : PERSON_A STATEMENT DATE : 14 APR 25
`;

test("OCBC natural layout (pdf.js) parses txns, cards and statement date", () => {
  const got = parseStatement(TEXT);
  assert.equal(got.bank, "ocbc");
  assert.equal(got.stmtDate, "2025-04-14");
  assert.deepEqual(got.txns.map((t) => [t.date, t.card, t.amount, t.desc]), [
    ["2025-03-23", "OCBC NXT CREDIT CARD", 43.71, "SHOPEE SG MP $129.71 001/003"],
    ["2025-04-01", "OCBC NXT CREDIT CARD", 30.0, "SHOPEE SG MP SINGAPORE SG"],
    ["2025-04-11", "OCBC NXT CREDIT CARD", 158.4, "HEALTHHUB $472.40 001/003"],
    ["2025-03-12", "OCBC 365 CREDIT CARD", 2.87, "BUS/MRT REF_A SINGAPORE SG"],
    ["2025-03-14", "OCBC 365 CREDIT CARD", 0.73, "CCY CONVERSION FEE"],
    ["2025-04-05", "OCBC 365 CREDIT CARD", 10.81, "SB325-SOUTHKEY MEGA JOHOR BAHRU MY"],
  ]);
  assert.deepEqual(statementCredits(TEXT, "ocbc"), [
    { unit: "S$", label: "OCBC CASH REBATE", amount: 23.84, available: null },
  ]);
});
