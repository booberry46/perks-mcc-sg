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
// every miles card is listed, ranked by value per S$1
assert.deepEqual(g5411.miles.slice(0, 3).map((o) => o.name), ["UOB Lady's Solitaire Card", "UOB Lady's Card", "Standard Chartered Journey Credit Card"]);
assert.equal(g5411.miles.length, 23);
assert.ok(g5411.miles.every((o, i, a) => !i || a[i - 1].valuePerDollar >= o.valuePerDollar), "ranked high to low");
assert.ok(!g5411.miles.some((o) => o.kind !== "points"), "cashback card must not sit in the miles offers");
assert.equal(g5411.cash.name, "OCBC 365 Credit Card");
assert.ok(g5411.conds.includes("UOB Lady's Solitaire: selected category (capped S$750/mo)"));
assert.ok(g5411.conds.includes("UOB Lady's: selected category"));

const g5814 = lookupOffers(offers("5814"));
assert.deepEqual(g5814.miles.slice(0, 3).map((o) => o.name), ["Maybank XL Rewards Card", "UOB Lady's Solitaire Card", "UOB Lady's Card"]);
assert.deepEqual(g5814.mins, [["Maybank XL Rewards", 500], ["Standard Chartered Visa Infinite", 2000], ["UOB Visa Signature", 1000], ["OCBC 365", 800]]);

// 1% cashback (~0.67 mi/S$) is far below 4 mpd: hidden, and off the footnotes.
const g5399 = lookupOffers(offers("5399"));
assert.deepEqual(g5399.miles.slice(0, 2).map((o) => o.name), ["Maybank XL Rewards Card", "HSBC Revolution Credit Card"]);
assert.equal(g5399.cash, null);
assert.ok(!g5399.mins.some(([n]) => n === "CIMB"), "hidden cashback must not add a footnote");

const noMiles = lookupOffers([{ name: "CIMB World Mastercard", kind: "cashback", label: "1% cashback", valuePerDollar: 0.01 }]);
assert.deepEqual(noMiles, { miles: [], cash: null, conds: [], mins: [] });
console.log("ok lookup copy: miles ties at their rate, cashback footnote, condition marks");
