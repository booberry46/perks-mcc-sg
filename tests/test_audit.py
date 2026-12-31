from datetime import date

import audit


def test_classify_uses_confirmed_ledger_only():
    card = audit.load_card("ocbc-365")
    ledger = audit.load_ledger()

    r = audit.classify("KOUFU PTE LTD SINGAPORE SG", card, ledger)
    assert r["kind"] == "bonus" and r["rate"] == 0.06 and r["mcc"] == "5814"

    r = audit.classify("7-ELEVEN - DUO GALL SINGAPORE SG", card, ledger)
    assert r["kind"] == "base" and r["mcc"] == "5499"

    r = audit.classify("2C2*DOCTOR ANYWHERE GO.2C2P.COM/ SG", card, ledger)
    assert r["kind"] == "base" and r["mcc"] == "8099"

    r = audit.classify("SP DIGITAL PL-UTIL-RE SINGAPORE SG", card, ledger)
    assert r["kind"] == "base" and r["mcc"] == "4900"

    r = audit.classify("MYACTIVESG PLUS SINGAPORE SG", card, ledger)
    assert r["kind"] == "excluded"

    r = audit.classify("CCY CONVERSION FEE", card, ledger)
    assert r["kind"] == "excluded"

    # user-reported (cardholder) entries classify too
    r = audit.classify("SERAYA ENERGY PTE LTD SINGAPORE SG", card, ledger)
    assert r["kind"] == "base" and r["mcc"] == "4900"
    r = audit.classify("RITZ CARLTON MILLENIA SIN SINGAPORE SG", card, ledger)
    assert r["kind"] == "bonus" and r["rate"] == 0.06 and r["mcc"] == "5812"
    r = audit.classify("RAFFLES JUNIOR-WATE SINGAPORE SG", card, ledger)
    assert r["kind"] == "base" and r["mcc"] == "8011"
    r = audit.classify("GIVING.SG SG SG", card, ledger)
    assert r["kind"] == "excluded" and r["mcc"] == "8398"

    # not in ledger -> fail closed, never guessed
    r = audit.classify("SMOOVEE SKIN - COMP SINGAPORE SG", card, ledger)
    assert r["kind"] == "unconfirmed"
    r = audit.classify("GRAB* GPC-C617CC972 SINGAPORE SG", card, ledger)
    assert r["kind"] == "unconfirmed"
    # exact-match entries match the whole descriptor only: bare "Grab" is the
    # Trust descriptor (4121), other GRAB* products stay unconfirmed
    r = audit.classify("GRAB", card, ledger)
    assert r["mcc"] == "4121"
    # 2C2P path must not inherit the in-store Luckin entry
    r = audit.classify("2C2*LUCKIN COFFEE GO.2C2P.COM/ SG", card, ledger)
    assert r["kind"] == "unconfirmed"


def test_every_ledger_entry_is_verified():
    ledger = audit.load_ledger()
    assert ledger["checked"]
    for e in ledger["entries"]:
        assert e["status"] in ("officially_verified", "user_reported")
        assert e["confidence"] in ("high", "limited")
        assert len(str(e["mcc"])) == 4
        if e["status"] == "user_reported":
            assert e.get("source")


def test_points_cards_load():
    for cid in ("hsbc-revolution", "citi-rewards", "citi-premiermiles"):
        card = audit.load_card(cid)
        assert card["kind"] == "points"
    # range strings in exclusions expand to individual 4-digit MCCs
    hsbc = audit.load_card("hsbc-revolution")
    assert "4900" in hsbc["_excluded_mccs"] and "9399" in hsbc["_excluded_mccs"]
    citi = audit.load_card("citi-premiermiles")
    assert "6529" in citi["_excluded_mccs"] and "9999" in citi["_excluded_mccs"]
    assert "8211" in citi["_excluded_mccs"] and "8299" in citi["_excluded_mccs"]
    # HSBC eligible MCCs: 5814 fast food not listed, 5812 is listed
    cats = {c["name"]: c["mccs"] for c in hsbc["eligible_transactions"]["categories"]}
    assert 5812 in cats["dining_excluding_hotel_dining"]
    assert 5814 not in cats["dining_excluding_hotel_dining"]
    # Citi Rewards 10X store MCCs
    rw = audit.load_card("citi-rewards")
    assert 5311 in rw["eligible_transactions"]["mccs"]["list"]
    assert rw["cap"]["bonus_points_per_statement_month"] == 9000
    assert hsbc["cap"]["bonus_points_per_calendar_month"] == 9000
