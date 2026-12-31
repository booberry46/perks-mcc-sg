// Cross-language parity: JS sanitiser vs Python sanitise.py on identical fixtures.
// Run from repo root: node web/tests/parity.mjs
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { sanitise, loadIdentities } from "../sanitise.js";
import { FIXTURES } from "./fixtures.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../..");

const py = execFileSync(
  path.join(root, ".venv/bin/python"),
  [path.join(here, "parity.py")],
  { input: JSON.stringify(FIXTURES), encoding: "utf8" },
);
const expected = JSON.parse(py);

let fail = 0;
for (let i = 0; i < FIXTURES.length; i++) {
  const f = FIXTURES[i];
  const mapping = {};
  const [cleaned, report, unclassified] = sanitise(f.text, mapping, loadIdentities(f.identities), f.offset);
  const got = { name: f.name, cleaned, report, unclassified, mapping };
  try {
    assert.deepStrictEqual(got, expected[i]);
    console.log(`ok   ${f.name}`);
  } catch (err) {
    fail++;
    console.log(`FAIL ${f.name}`);
    console.log("  js:", JSON.stringify(got));
    console.log("  py:", JSON.stringify(expected[i]));
  }
}
if (fail) {
  console.error(`\n${fail} fixture(s) differ`);
  process.exit(1);
}
console.log(`\n${FIXTURES.length}/${FIXTURES.length} fixtures identical between JS and Python`);
