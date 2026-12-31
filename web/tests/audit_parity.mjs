// Parity check: web/audit.js classify + evaluateCard vs audit.py on OCBC 365.
// Run: node web/tests/audit_parity.mjs
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import assert from "node:assert/strict";
import { classify, evaluateCard } from "../audit.js";
import { parseStatement } from "../statements.js";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const bundle = JSON.parse(readFileSync(resolve(root, "web/data/bundle.json"), "utf8"));
const card = bundle.cards.find((c) => c.id === "ocbc-365");
const statement = "data/customers/CUSTOMER_A/sanitised/20260112_JAN_OCBC.md";
const abs = resolve(root, statement);
const py = JSON.parse(execFileSync(resolve(root, ".venv/bin/python"),
  [resolve(here, "audit_parity.py"), abs], { cwd: root, encoding: "utf8" }));

let failures = 0;
const pick = (r) => ({
  kind: r.kind, reason: r.reason ?? null, mcc: r.mcc ?? null,
  category: r.category ?? null, rate: r.rate ?? null,
});
for (const exp of py.classify) {
  const got = pick(classify(exp.desc, card, bundle.ledger, exp.on));
  const want = pick(exp);
  try {
    assert.deepStrictEqual(got, want);
  } catch {
    failures++;
    console.log(`FAIL classify ${JSON.stringify(exp.desc)} @${exp.on}\n  py=${JSON.stringify(want)}\n  js=${JSON.stringify(got)}`);
  }
}
console.log(`classify: ${py.classify.length - failures}/${py.classify.length} matched`);

const parsed = parseStatement(readFileSync(abs, "utf8"));
const rows = parsed.txns.filter((t) => t.card === "OCBC 365 CREDIT CARD").map((t) => {
  // resolve like buildProfile does; inline to avoid a second parse
  const r = classify(t.desc, card, bundle.ledger, t.date);
  return { ...t, mcc: r.mcc ?? null, merchant: r.merchant ?? null, fee: r.kind === "excluded" && r.reason === "fee/charge" };
});
const ev = evaluateCard(card, rows);
const jsMonths = Object.fromEntries(ev.months.map((m) => [m.month, Math.round(m.s$Low * 100) / 100]));
try {
  assert.deepStrictEqual(jsMonths, py.months);
  console.log(`months: ${Object.keys(py.months).length} matched ${JSON.stringify(py.months)}`);
} catch {
  failures++;
  console.log(`FAIL months\n  py=${JSON.stringify(py.months)}\n  js=${JSON.stringify(jsMonths)}`);
}
process.exit(failures ? 1 : 0);
