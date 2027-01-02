// Shop-lookup copy: miles-only ranking, ties listed together, cashback as a footnote.
// Run: node web/tests/lookup.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { bestByMcc } from "../audit.js";
import { lookupLines } from "../report.js";

const here = dirname(fileURLToPath(import.meta.url));
const bundle = JSON.parse(readFileSync(resolve(here, "../data/bundle.json"), "utf8"));
const offers = (mcc) => bestByMcc({ rows: [{ mcc, fee: false, amount: 1 }] }, bundle.cards, {})[0].offers;

const l5411 = lookupLines(offers("5411"));
assert.equal(l5411[0], "best: UOB Lady's Solitaire 4.00 mi/S$, UOB Lady's 4.00 mi/S$ · next: Standard Chartered Journey 3.00 mi/S$");
assert.equal(l5411[1], "cashback alt: OCBC 365 6% cashback (≈ 4.0 mi/S$ at 1.5 c/mi)");
assert.ok(!l5411[0].includes("365"), "cashback card must not appear in the miles line");

const l5814 = lookupLines(offers("5814"));
assert.ok(l5814[0].startsWith("best: Maybank XL Rewards 4.00 mi/S$, UOB Lady's Solitaire 4.00 mi/S$, UOB Lady's 4.00 mi/S$ · next: Standard Chartered Journey 3.00 mi/S$"));
assert.ok(l5814[1].startsWith("cashback alt: OCBC 365 6% cashback"));

const noMiles = lookupLines([{ name: "CIMB World Mastercard", kind: "cashback", label: "1% cashback", valuePerDollar: 0.01 }]);
assert.equal(noMiles[0], "no miles card earns a bonus on this code — excluded or base rate only");
assert.equal(noMiles[1], "cashback alt: CIMB 1% cashback (≈ 0.7 mi/S$ at 1.5 c/mi)");
console.log("ok lookup copy: miles ties grouped, cashback footnote");
