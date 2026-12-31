// Port of tests/test_sanitise.py to the browser sanitiser. Run: node --test web/tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { sanitise, loadIdentities } from "../sanitise.js";
import { FIXTURES } from "./fixtures.mjs";

const fx = (name) => FIXTURES.find((f) => f.name === name);

function run(name) {
  const f = fx(name);
  return sanitise(f.text, {}, loadIdentities(f.identities), f.offset);
}
const has = (fixture, probe) => assert.ok(fixture.includes(probe), `expected ${JSON.stringify(probe)} in ${JSON.stringify(fixture)}`);

test("identity redacted, money exact, dates shifted", () => {
  const [cleaned, , unclassified] = run("identity_redacted_money_exact_dates_shifted");
  assert.ok(!cleaned.includes("Tan Ah Kow"));
  has(cleaned, "PERSON_A");
  assert.ok(!cleaned.includes("4111 2222 3333 4444"));
  has(cleaned, "CARD_A");
  has(cleaned, "1234.56");
  has(cleaned, "NTUC FAIRPRICE");
  assert.ok(!cleaned.includes("01/12/2026"));
  assert.deepEqual(unclassified, []);
});

test("masked PAN redacted", () => {
  const [cleaned, , unclassified] = run("masked_pan_redacted");
  assert.ok(!cleaned.includes("1234"));
  has(cleaned, "CARD_A");
  assert.deepEqual(unclassified, []);
});

test("unknown long digits fail closed", () => {
  const [, , unclassified] = run("unknown_long_digits_fail_closed");
  has(unclassified, "123456789012");
});

test("two-digit year and month-year shifted", () => {
  const [cleaned, , unclassified] = run("two_digit_year_and_month_year_shifted");
  for (const raw of ["12 DEC 26", "04 JAN 27", "Nov 2026", "DEC 26"]) {
    assert.ok(!cleaned.includes(raw), `${raw} should be shifted`);
  }
  assert.deepEqual(unclassified, []);
});

test("DECATHLON is not a date residue", () => {
  const [cleaned, , unclassified] = run("decathlon_is_not_a_date_residue");
  has(cleaned, "DECATHLON 2733 59.90");
  assert.deepEqual(unclassified, []);
});

test("transit ref tokenised", () => {
  const [cleaned, , unclassified] = run("transit_ref_tokenised");
  assert.ok(!cleaned.includes("965203911"));
  has(cleaned, "REF_A");
  assert.deepEqual(unclassified, []);
});

test("short dmy transaction dates shifted with statement anchor", () => {
  const [cleaned, , unclassified] = run("short_dmy_transaction_dates_shifted_with_statement_anchor");
  has(cleaned, "14/05 COFFEE 3.50");
  assert.ok(!cleaned.includes("09/11"));
  assert.deepEqual(unclassified, []);
});

test("day-month followed by money amount shifted", () => {
  const [cleaned, , unclassified] = run("day_month_followed_by_money_amount_shifted");
  has(cleaned, "03 Oct 05 Oct  164.00 CNY 31.07");
  has(cleaned, "09 Oct 11 Oct  124,000.00 KRW 122.39");
  has(cleaned, "30 Oct 30 Oct 00000 CN 9.12 CNY +1.76");
  assert.deepEqual(unclassified, []);
});

test("day-month without year and adjacent dates shifted", () => {
  const [cleaned, , unclassified] = run("day_month_without_year_and_adjacent_dates_shifted");
  has(cleaned, "04 May 05 May LUMOSITY");
  has(cleaned, "29 Dec KOPITIAM 3.50");
  assert.deepEqual(unclassified, []);
});

test("two-digit year dd/mm/yy shifted", () => {
  const [cleaned, , unclassified] = run("two_digit_year_dd_mm_yy_shifted");
  has(cleaned, "27/06/27 APPLE 1.00");
  assert.deepEqual(unclassified, []);
});

test("amount glued to merchant name is not a date", () => {
  const [cleaned, , unclassified] = run("amount_glued_to_merchant_name_is_not_a_date");
  has(cleaned, "9.90DECATHLON SINGAPORE");
  assert.deepEqual(unclassified, []);
});

test("short date after cycle start anchor never lands on 29 Feb", () => {
  const [cleaned, , unclassified] = run("short_date_after_cycle_start_anchor_never_lands_on_29_feb");
  has(cleaned, "24 Feb 28 Feb KOPITIAM 13.50");
  assert.ok(!cleaned.includes("29 Feb"));
  assert.deepEqual(unclassified, []);
});

test("international phone tokenised", () => {
  const [cleaned, , unclassified] = run("international_phone_tokenised");
  assert.ok(!cleaned.includes("+18885551234"));
  assert.deepEqual(unclassified, []);
});

test("header identities and rules together", () => {
  const [cleaned, , unclassified] = run("header_identities_and_rules_together");
  for (const raw of ["TAN AH KOW", "12 Example Road", "S1234567A", "tan.kow@example.com", "4111 2222 3333 4444"]) {
    assert.ok(!cleaned.includes(raw), `${raw} should be redacted`);
  }
  has(cleaned, "NTUC FAIRPRICE 1234.56");
  assert.deepEqual(unclassified, []);
});

test("DOB label becomes a token, not a shifted date", () => {
  const [cleaned, , unclassified] = run("dob_label_is_a_token_not_a_shifted_date");
  has(cleaned, "DOB_A");
  has(cleaned, "DOB_B");
  assert.ok(!cleaned.includes("1990"));
  assert.deepEqual(unclassified, []);
});

test("UOB ref tokenised, dollar amount with 10 digits is not unclassified", () => {
  const [cleaned, , unclassified] = run("uob_ref_and_dollar_amounts_not_unclassified");
  has(cleaned, "REF_A");
  assert.ok(!cleaned.includes("12345678901234567890"));
  has(cleaned, "$1234567890.00");
  assert.deepEqual(unclassified, []);
});

test("bare US phone tokenised", () => {
  const [cleaned, , unclassified] = run("bare_us_phone_tokenised");
  assert.ok(!cleaned.includes("18811630207") && !cleaned.includes("18658850911"));
  has(cleaned, "PHONE_A");
  has(cleaned, "PHONE_B");
  assert.deepEqual(unclassified, []);
});
