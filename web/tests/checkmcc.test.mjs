// check-mcc.sg batch matching and MCC descriptions.
// Run: node web/tests/checkmcc.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { parseCheckMcc, findCheckMcc, mccName, searchCheckMcc, searchLedger } from "../checkmcc.js";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const bundle = JSON.parse(readFileSync(resolve(root, "web/data/bundle.json"), "utf8"));
const merchants = parseCheckMcc(bundle.check_mcc);

assert.ok(merchants.length > 5000, "check-mcc merchants shipped in the bundle");
assert.equal(findCheckMcc("HealthHub Singapore SG", merchants)?.mcc, "8099");
assert.equal(findCheckMcc("ShopBack Sparkle Compa Singapore SG", merchants)?.mcc, "5712");
assert.equal(findCheckMcc("TAKASHIMAYA (S) LTD SINGAPORE SG", merchants)?.mcc, "5311");
assert.equal(findCheckMcc("THE COFFEE BEAN-WWP SINGAPORE SG", merchants)?.mcc, "5814");
// Unknown / too-weak descriptors stay unconfirmed.
assert.equal(findCheckMcc("MYLITTLETEETHWOODLEIGH SINGAPORE SG", merchants), null);
assert.equal(findCheckMcc("MY FAMILY DENTAL SINGAPORE SG", merchants), null);
assert.equal(findCheckMcc("SP REHUES SINGAPORE SG", merchants), null);
assert.equal(findCheckMcc("KALEIDO - WATERWAY POI SINGAPORE SG", merchants), null);

assert.deepEqual(mccName("5814", bundle), { name: "Fast Food Restaurants", source: "mcc.csv" });
assert.equal(mccName("8021", bundle)?.source, "check-mcc.sg");
assert.equal(mccName("8021", bundle)?.name, "Dentists and Orthodontists");
assert.equal(mccName("0000", bundle), null);

// Shopping lookup: typed merchant name.
assert.deepEqual(searchCheckMcc("fairprice", merchants)[0], { store: "Ntuc Fairprice", mcc: "5411", type: "offline" });
assert.equal(searchCheckMcc("coffee bean", merchants)[0].mcc, "5814");
assert.equal(searchCheckMcc("takashimaya", merchants)[0].store, "Takashimaya");
assert.deepEqual(searchCheckMcc("kaleido", merchants), []);
assert.equal(searchLedger("koufu", bundle.ledger)[0].mcc, "5814");
assert.equal(searchLedger("fairprice", bundle.ledger).length, 4);

console.log("ok check-mcc matching and MCC names");
