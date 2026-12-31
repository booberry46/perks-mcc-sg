"""One runnable check for the card-statement sanitiser."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sanitise


def _ids(tmp_path):
    path = tmp_path / "ids.txt"
    path.write_text(
        "person: Tan Ah Kow\ncard: 4111 2222 3333 4444\n",
        encoding="utf-8",
    )
    return sanitise.load_identities(path)


def test_identity_redacted_money_exact_dates_shifted(tmp_path):
    mapping = {}
    text = (
        "Tan Ah Kow\n"
        "Card 4111 2222 3333 4444\n"
        "Statement 01/12/2026\n"
        "NTUC FAIRPRICE 1234.56\n"
    )
    cleaned, report, unclassified = sanitise.sanitise(text, mapping, _ids(tmp_path), 100)
    assert "Tan Ah Kow" not in cleaned and "PERSON_A" in cleaned
    assert "4111 2222 3333 4444" not in cleaned and "CARD_A" in cleaned
    assert "1234.56" in cleaned            # money exact
    assert "NTUC FAIRPRICE" in cleaned     # merchant exact
    assert "01/12/2026" not in cleaned     # date shifted
    assert not unclassified


def test_masked_pan_redacted():
    cleaned, _, unclassified = sanitise.sanitise(
        "4111 **** **** 1234\n", {}, {}, 0
    )
    assert "1234" not in cleaned
    assert "CARD_A" in cleaned
    assert not unclassified


def test_unknown_long_digits_fail_closed():
    _, _, unclassified = sanitise.sanitise("REF 123456789012\n", {}, {}, 0)
    assert "123456789012" in unclassified


def test_two_digit_year_and_month_year_shifted():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement Date 12 DEC 26\nDue 04 JAN 27\nPeriod Nov 2026\nDEC 26\n", {}, {}, 100
    )
    for raw in ("12 DEC 26", "04 JAN 27", "Nov 2026", "DEC 26"):
        assert raw not in cleaned
    assert not unclassified


def test_decathlon_is_not_a_date_residue():
    cleaned, _, unclassified = sanitise.sanitise("DECATHLON 2733 59.90\n", {}, {}, 100)
    assert "DECATHLON 2733 59.90" in cleaned
    assert not unclassified


def test_transit_ref_tokenised():
    cleaned, _, unclassified = sanitise.sanitise(
        "09/11 2.87-4770 BUS/MRT 965203911 SINGAPORE SG\n", {}, {}, 100
    )
    assert "965203911" not in cleaned and "REF_A" in cleaned
    assert not unclassified


def test_short_dmy_transaction_dates_shifted_with_statement_anchor():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement Date 12 DEC 26\n09/11 COFFEE 3.50\n", {}, {}, 186
    )
    assert "14/05 COFFEE 3.50" in cleaned and "09/11" not in cleaned
    assert not unclassified


def test_day_month_without_year_and_adjacent_dates_shifted():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement Date 26 DEC 26\n"
        "30 Oct 31 Oct LUMOSITY\n"
        "26 Jun KOPITIAM 3.50\n",
        {}, {}, 186,
    )
    assert "04 May 05 May LUMOSITY" in cleaned
    assert "29 Dec KOPITIAM 3.50" in cleaned
    assert not unclassified


def test_two_digit_year_dd_mm_yy_shifted():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement 01/12/2026\nTxn 23/12/26 APPLE 1.00\n", {}, {}, 186
    )
    assert "27/06/27 APPLE 1.00" in cleaned
    assert not unclassified


def test_amount_glued_to_merchant_name_is_not_a_date():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement 01/12/2026\n07/04 9.90DECATHLON SINGAPORE\n", {}, {}, 186
    )
    assert "9.90DECATHLON SINGAPORE" in cleaned
    assert not unclassified


def test_short_date_after_cycle_start_anchor_never_lands_on_29_feb():
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement cycle 18 Nov 2026 - 18 Dec 2026\n"
        "27 Nov 01 Dec KOPITIAM 13.50\n",
        {}, {}, 820,
    )
    assert "24 Feb 28 Feb KOPITIAM 13.50" in cleaned
    assert "29 Feb" not in cleaned
    assert not unclassified


def test_international_phone_tokenised():
    cleaned, _, unclassified = sanitise.sanitise(
        "LUMOSITY.COM +18885551234 US\n", {}, {}, 0
    )
    assert "+18885551234" not in cleaned and not unclassified


def test_day_month_followed_by_money_amount_shifted():
    # Trust pdf.js line order: posting date followed directly by the FCY amount
    # (decimal, comma-grouped, or a 5-digit descriptor code).
    cleaned, _, unclassified = sanitise.sanitise(
        "Statement cycle 20 Jun 2026 - 19 Jul 2026\n"
        "03 Jun 05 Jun  164.00 CNY 31.07\n"
        "09 Jun 11 Jun  124,000.00 KRW 122.39\n"
        "30 Jun 30 Jun 00000 CN 9.12 CNY +1.76\n",
        {}, {}, 122,
    )
    assert "03 Oct 05 Oct  164.00 CNY 31.07" in cleaned
    assert "09 Oct 11 Oct  124,000.00 KRW 122.39" in cleaned
    assert "30 Oct 30 Oct 00000 CN 9.12 CNY +1.76" in cleaned
    assert not unclassified


def test_bare_us_phone_tokenised():
    # Trust prints a merchant's US number without the "+".
    cleaned, _, unclassified = sanitise.sanitise(
        "DeepSeek 18811630207 HK\nDEEPSEERWEA 18658850911 HK\n", {}, {}, 0
    )
    assert "18811630207" not in cleaned and "18658850911" not in cleaned
    assert "PHONE_A" in cleaned and "PHONE_B" in cleaned
    assert not unclassified
