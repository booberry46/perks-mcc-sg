// Shared fixtures: the 12 pytest cases from tests/test_sanitise.py plus a few
// browser-relevant ones. Both sanitise.test.mjs and parity.mjs read this list.
export const FIXTURES = [
  {
    name: "identity_redacted_money_exact_dates_shifted",
    text: "Tan Ah Kow\nCard 4111 2222 3333 4444\nStatement 01/12/2026\nNTUC FAIRPRICE 1234.56\n",
    identities: "person: Tan Ah Kow\ncard: 4111 2222 3333 4444\n",
    offset: 100,
  },
  { name: "masked_pan_redacted", text: "4111 **** **** 1234\n", identities: "", offset: 0 },
  { name: "unknown_long_digits_fail_closed", text: "REF 123456789012\n", identities: "", offset: 0 },
  {
    name: "two_digit_year_and_month_year_shifted",
    text: "Statement Date 12 DEC 26\nDue 04 JAN 27\nPeriod Nov 2026\nDEC 26\n",
    identities: "",
    offset: 100,
  },
  { name: "decathlon_is_not_a_date_residue", text: "DECATHLON 2733 59.90\n", identities: "", offset: 100 },
  {
    name: "transit_ref_tokenised",
    text: "09/11 2.87-4770 BUS/MRT 965203911 SINGAPORE SG\n",
    identities: "",
    offset: 100,
  },
  {
    name: "short_dmy_transaction_dates_shifted_with_statement_anchor",
    text: "Statement Date 12 DEC 26\n09/11 COFFEE 3.50\n",
    identities: "",
    offset: 186,
  },
  {
    name: "day_month_without_year_and_adjacent_dates_shifted",
    text: "Statement Date 26 DEC 26\n30 Oct 31 Oct LUMOSITY\n26 Jun KOPITIAM 3.50\n",
    identities: "",
    offset: 186,
  },
  {
    name: "two_digit_year_dd_mm_yy_shifted",
    text: "Statement 01/12/2026\nTxn 23/12/26 APPLE 1.00\n",
    identities: "",
    offset: 186,
  },
  {
    name: "amount_glued_to_merchant_name_is_not_a_date",
    text: "Statement 01/12/2026\n07/04 9.90DECATHLON SINGAPORE\n",
    identities: "",
    offset: 186,
  },
  {
    name: "short_date_after_cycle_start_anchor_never_lands_on_29_feb",
    text: "Statement cycle 18 Nov 2026 - 18 Dec 2026\n27 Nov 01 Dec KOPITIAM 13.50\n",
    identities: "",
    offset: 820,
  },
  {
    name: "international_phone_tokenised",
    text: "LUMOSITY.COM +18885551234 US\n",
    identities: "",
    offset: 0,
  },
  {
    name: "header_identities_and_rules_together",
    text:
      "TAN AH KOW\n12 Example Road #04-05\nSingapore 123456\n" +
      "NRIC S1234567A\nEmail tan.kow@example.com\nPhone +65 9123 4567\n" +
      "Card 4111 2222 3333 4444\nStatement Date 12 DEC 26\n" +
      "09/11 NTUC FAIRPRICE 1234.56\n",
    identities:
      "person: TAN AH KOW\naddress: 12 Example Road #04-05\naddress: Singapore 123456\n" +
      "email: tan.kow@example.com\nphone: +65 9123 4567\n",
    offset: 186,
  },
  {
    name: "dob_label_is_a_token_not_a_shifted_date",
    text: "Date of Birth: 04 Jul 1990\nDOB 12/03/1985\n",
    identities: "",
    offset: 186,
  },
  {
    name: "uob_ref_and_dollar_amounts_not_unclassified",
    text: "Ref No. : 12345678901234567890\nAMOUNT $1234567890.00\n",
    identities: "",
    offset: 0,
  },
  {
    // Trust pdf.js line order: posting date followed directly by the FCY amount
    // (decimal, comma-grouped, or a 5-digit descriptor code).
    name: "day_month_followed_by_money_amount_shifted",
    text:
      "Statement cycle 20 Jun 2026 - 19 Jul 2026\n" +
      "03 Jun 05 Jun  164.00 CNY 31.07\n" +
      "09 Jun 11 Jun  124,000.00 KRW 122.39\n" +
      "30 Jun 30 Jun 00000 CN 9.12 CNY +1.76\n",
    identities: "",
    offset: 122,
  },
  {
    // Trust prints a merchant's US number without the "+".
    name: "bare_us_phone_tokenised",
    text: "DeepSeek 18811630207 HK\nDEEPSEERWEA 18658850911 HK\n",
    identities: "",
    offset: 0,
  },
];
