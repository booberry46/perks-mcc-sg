// node --test web/tests/credits.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { statementCredits } from "../credits.js";
import { parseStatement } from "../statements.js";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const dirA = resolve(root, "data/customers/CUSTOMER_A/sanitised");
const dirB = resolve(root, "data/customers/CUSTOMER_B/sanitised");

function sumDir(dir, bank, unit) {
  let total = 0, available = null, files = 0;
  for (const name of readdirSync(dir).sort()) {
    if (!name.endsWith(".md")) continue;
    const text = readFileSync(resolve(dir, name), "utf8");
    if (parseStatement(text).bank !== bank) continue;
    for (const item of statementCredits(text, bank)) {
      if (item.unit !== unit) continue;
      total += item.amount;
      files++;
      if (item.available !== null) available = Math.max(available ?? -Infinity, item.available);
    }
  }
  return { total, available, files };
}

test("OCBC CASH REBATE lines: 337.47 over 21 lines (CUSTOMER_A)", () => {
  const r = sumDir(dirA, "ocbc", "S$");
  assert.equal(r.files, 12);
  assert.ok(Math.abs(r.total - 337.47) < 0.005, String(r.total));
});

test("Citi cash back summary: 4.60 earned, 11.74 unclaimed (CUSTOMER_A)", () => {
  const r = sumDir(dirA, "citi", "S$");
  assert.ok(Math.abs(r.total - 4.6) < 0.005, String(r.total));
  assert.ok(Math.abs(r.available - 11.74) < 0.005, String(r.available));
});

test("Citi Miles summary: 28,509 earned, 28,509 available (CUSTOMER_B)", () => {
  const r = sumDir(dirB, "citi", "miles");
  assert.equal(r.total, 28509);
  assert.equal(r.available, 28509);
});

test("Trust Cashback lines and UOB Absolute Cashback credits", () => {
  assert.ok(Math.abs(sumDir(dirB, "trust", "S$").total - 159.27) < 0.005);
  assert.ok(Math.abs(sumDir(dirB, "uob", "S$").total - 104.5) < 0.005);
});
