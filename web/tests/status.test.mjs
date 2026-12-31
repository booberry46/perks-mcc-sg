// Relationship-status tiers (SC Beyond): evaluateCard / bestByMcc honour opts.status.
// Run: node web/tests/status.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { evaluateCard, bestByMcc } from "../audit.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const bundle = JSON.parse(readFileSync(resolve(root, "web/data/bundle.json"), "utf8"));
const card = bundle.cards.find((c) => c.id === "sc-beyond");
assert.equal(card.status_rates.length, 3, "sc-beyond carries 3 status tiers");

const rows = [{ date: "2026-06-01", amount: 1000, desc: "KOUFU", mcc: "5814", fee: false }];
const std = evaluateCard(card, rows, { status: "standard" }).totals.miles;
const pr = evaluateCard(card, rows, { status: "priority" }).totals.miles;
assert.equal(std, 1500, "standard local 1.5 mi/S$");
assert.equal(pr, 2000, "Priority Banking local 2.0 mi/S$");
assert.equal(evaluateCard(card, rows).totals.miles, std, "default is standard");
assert.equal(evaluateCard(card, rows, { status: "unknown" }).totals.miles, std, "unknown id falls back to first tier");

const offer = (status) =>
  bestByMcc({ rows }, [card], { status }).find((r) => r.mcc === "5814").offers[0].label;
assert.equal(offer("standard"), "1.50 mi/S$");
assert.equal(offer("priority"), "2.00 mi/S$");

// Cards without status_rates are untouched by opts.status.
const other = bundle.cards.find((c) => c.id === "hsbc-travelone");
assert.equal(
  evaluateCard(other, rows, { status: "priority" }).totals.miles,
  evaluateCard(other, rows).totals.miles,
);

console.log("ok status tiers: standard 1.5, priority 2.0; bestByMcc follows status");
