// Shop-lookup offers: miles-only ranking with ties, cashback separate;
// condition (*) and min-spend (†) marks feed the footnote notes.
// Run: node web/tests/lookup.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { bestByMcc } from "../audit.js";
import { lookupOffers } from "../report.js";

const here = dirname(fileURLToPath(import.meta.url));
const bundle = JSON.parse(readFileSync(resolve(here, "../data/bundle.json"), "utf8"));
const offers = (mcc) => bestByMcc({ rows: [{ mcc, fee: false, amount: 1 }] }, bundle.cards, {})[0].offers;

const g5411 = lookupOffers(offers("5411"));
assert.deepEqual(g5411.top.map((o) => o.name), ["UOB Lady's Solitaire Card", "UOB Lady's Card"]);
assert.equal(g5411.next.name, "Standard Chartered Journey Credit Card");
assert.equal(g5411.cash.name, "OCBC 365 Credit Card");
assert.ok(!g5411.top.concat(g5411.next).some((o) => o.kind !== "points"), "cashback card must not sit in the miles offers");
assert.ok(g5411.conds.includes("UOB Lady's Solitaire: selected category (capped S$750/mo)"));
assert.ok(g5411.conds.includes("UOB Lady's: selected category"));
assert.ok(g5411.conds.includes("Standard Chartered Journey: online, SGD"));
assert.deepEqual(g5411.mins, [["OCBC 365", 800]]);

const g5814 = lookupOffers(offers("5814"));
assert.deepEqual(g5814.top.map((o) => o.name), ["Maybank XL Rewards Card", "UOB Lady's Solitaire Card", "UOB Lady's Card"]);
assert.deepEqual(g5814.mins, [["Maybank XL Rewards", 500], ["OCBC 365", 800]]);

const noMiles = lookupOffers([{ name: "CIMB World Mastercard", kind: "cashback", label: "1% cashback", valuePerDollar: 0.01 }]);
assert.deepEqual(noMiles, { top: [], next: null, cash: null, conds: [], mins: [] });
console.log("ok lookup copy: miles ties at their rate, cashback footnote, condition marks");
