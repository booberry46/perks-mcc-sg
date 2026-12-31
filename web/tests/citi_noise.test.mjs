// Citi text as extracted by pdf.js carries right-margin anti-fraud fragments
// glued onto transaction lines ("... 77.74 5", "... (1,382.94)  - K"). Those
// lines must still parse, and credits must stay credits.
// Run: node --test web/tests/citi_noise.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { parseStatement } from "../statements.js";

const TEXT = `Citibank Singapore Ltd
Statement Date April 08, 2025
TRANSACTIONS FOR Citi PremierMiles Mastercard
04 MAR TikTok Shop Singapore SG (60.20)
10 MAR TikTok Shop Seller Singapore SG 77.74 5
22 MAR PRIME SUPERMARKET SINGAPORE SG 24.85 5
14 MAR SOLIS BREAST CARE AND SINGAPORE 238SG 348.80 0
01 APR Trip.com Singapore SG (326.61) 2
01 APR Trip.com Singapore SG (1,382.94)  - K
31 MAR UNIQLO WATERWAY POINT Singapore SG 49.60 0
GRAND TOTAL 8,532.96
`;

test("Citi lines with trailing pdf.js margin noise parse", () => {
  const got = parseStatement(TEXT);
  assert.equal(got.bank, "citi");
  assert.equal(got.stmtDate, "2025-04-08");
  assert.deepEqual(got.txns.map((t) => [t.date, t.amount, t.desc]), [
    ["2025-03-04", -60.2, "TikTok Shop Singapore SG"],
    ["2025-03-10", 77.74, "TikTok Shop Seller Singapore SG"],
    ["2025-03-22", 24.85, "PRIME SUPERMARKET SINGAPORE SG"],
    ["2025-03-14", 348.8, "SOLIS BREAST CARE AND SINGAPORE 238SG"],
    ["2025-04-01", -326.61, "Trip.com Singapore SG"],
    ["2025-04-01", -1382.94, "Trip.com Singapore SG"],
    ["2025-03-31", 49.6, "UNIQLO WATERWAY POINT Singapore SG"],
  ]);
});
