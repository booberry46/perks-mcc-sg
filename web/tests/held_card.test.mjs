// Held-card matching and Amex by-type exclusions.
// Run: node web/tests/held_card.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { evaluateCard } from "../audit.js";
import { matchHeldCard } from "../report.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const bundle = JSON.parse(readFileSync(resolve(root, "web/data/bundle.json"), "utf8"));
const cards = bundle.cards;

assert.equal(matchHeldCard("Citi PremierMiles", "citi", cards), "citi-premiermiles");
assert.equal(matchHeldCard("OCBC 365 CREDIT CARD", "ocbc", cards), "ocbc-365");
assert.equal(matchHeldCard("LADY'S CARD", "uob", cards), "uob-ladys");
assert.equal(matchHeldCard("UOB PRVI MILES", "uob", cards), "uob-prvi-miles");
assert.equal(matchHeldCard("Cashback credit card", "trust", cards), null);
assert.equal(matchHeldCard("CITI CASH BACK PLUS MASTERCARD", "citi", cards), null);

// Amex SG exclusions list section 1: utilities (4900) and hospitals (8062) earn no miles.
const amex = cards.find((c) => c.id === "amex-kf-ascend");
const rows = [
  { date: "2026-06-01", amount: 100, desc: "SP SERVICES", mcc: "4900", fee: false },
  { date: "2026-06-02", amount: 100, desc: "KKH", mcc: "8062", fee: false },
  { date: "2026-06-03", amount: 100, desc: "KOUFU", mcc: "5814", fee: false },
];
const t = evaluateCard(amex, rows).totals;
assert.equal(t.miles, 150, "only the eat-out row earns 1.5 mpd on Amex");
assert.equal(t.excluded, 200);

console.log("ok held-card match and Amex by-type exclusions");
