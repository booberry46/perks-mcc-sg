// Shop-lookup copy: miles-only ranking, ties listed at their rate, cashback
// as a footnote; condition (*) and min-spend (†) marks feed footnote data.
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

const g5411 = lookupLines(offers("5411"));
assert.deepEqual(g5411.lines, [
  "4.00 mi/S$  UOB Lady's Solitaire* · UOB Lady's*",
  "next 3.00 mi/S$  Standard Chartered Journey*",
  "cashback  OCBC 365† 6% (≈ 4.0 mi/S$)",
]);
assert.ok(g5411.conds.includes("UOB Lady's Solitaire — one of two selected categories; each capped at S$750/month"));
assert.ok(g5411.conds.includes("UOB Lady's — one selected category per quarter"));
assert.ok(g5411.conds.includes("Standard Chartered Journey — online, SGD"));
assert.deepEqual(g5411.mins, [["OCBC 365", 800]]);

const g5814 = lookupLines(offers("5814"));
assert.equal(g5814.lines[0], "4.00 mi/S$  Maybank XL Rewards† · UOB Lady's Solitaire* · UOB Lady's*");
assert.deepEqual(g5814.mins, [["Maybank XL Rewards", 500], ["OCBC 365", 800]]);

const noMiles = lookupLines([{ name: "CIMB World Mastercard", kind: "cashback", label: "1% cashback", valuePerDollar: 0.01 }]);
assert.deepEqual(noMiles, { lines: ["no miles card earns a bonus on this code — excluded or base rate only"], conds: [], mins: [] });
console.log("ok lookup copy: miles ties at their rate, cashback footnote, condition marks");
