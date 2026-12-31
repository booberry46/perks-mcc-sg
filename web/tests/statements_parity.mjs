// Parity check: web/statements.js vs scripts/statements.py on sanitised statements.
// Run: node web/tests/statements_parity.mjs
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import assert from "node:assert/strict";
import { parseStatement } from "../statements.js";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../..");
const files = [
  "data/customers/CUSTOMER_A/sanitised/20260112_JAN_OCBC.md",
  "data/customers/CUSTOMER_A/sanitised/20260712_JUL_OCBC.md",
  "data/customers/CUSTOMER_A/sanitised/20260110_JAN_CITI.md",
  "data/customers/CUSTOMER_A/sanitised/20260122_JAN_TRUST.md",
  "data/customers/CUSTOMER_A/sanitised/20260123_JAN_AMEX.md",
  "data/customers/CUSTOMER_B/sanitised/10. Oct_UOB.md",
  "data/customers/CUSTOMER_B/sanitised/10. Oct_Citibank.md",
  "data/customers/CUSTOMER_B/sanitised/7. Jul_Citibank_miles.md",
  "data/customers/CUSTOMER_B/sanitised/10. Oct_Trust.md",
];
const py = execFileSync(resolve(root, ".venv/bin/python"),
  [resolve(here, "statements_parity.py"), ...files.map((f) => resolve(root, f))],
  { cwd: root, encoding: "utf8" });
const expected = JSON.parse(py);
let failures = 0;
for (let i = 0; i < files.length; i++) {
  const text = readFileSync(resolve(root, files[i]), "utf8");
  const got = { file: resolve(root, files[i]), ...parseStatement(text) };
  try {
    assert.deepStrictEqual(got, expected[i]);
    console.log(`ok   ${files[i]} (${got.bank ?? "unsupported"}, ${got.txns.length} txns)`);
  } catch (err) {
    failures++;
    console.log(`FAIL ${files[i]}`);
    console.log(err.message.split("\n").slice(0, 12).join("\n"));
  }
}
process.exit(failures ? 1 : 0);
