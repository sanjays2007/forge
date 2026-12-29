from ai_agent.normalise import names_match, normalise_name, parse_amount, parse_date


def test_parse_iso_date():
    assert parse_date("2026-12-30")["value"] == "2026-12-30"


def test_parse_long_text_date():
    assert parse_date("30 December 2026")["value"] == "2026-12-30"
    assert parse_date("30December2026")["value"] == "2026-12-30"
    assert parse_date("Dec 30, 2026")["value"] == "2026-12-30"


def test_parse_unambiguous_numeric_date():
    assert parse_date("30/12/2026")["value"] == "2026-12-30"
    assert parse_date("12/30/2026")["value"] == "2026-12-30"


def test_ambiguous_numeric_date_is_not_guessed():
    result = parse_date("05/06/2026")
    assert result["value"] is None
    assert result["ambiguous"] is True


def test_parse_amount_with_currency():
    assert parse_amount("INR 25,000.00") == {"value": 25000.0, "currency": "INR", "ambiguous": False}
    assert parse_amount("€8,420.50") == {"value": 8420.5, "currency": "EUR", "ambiguous": False}
    assert parse_amount("₹25,000") == {"value": 25000.0, "currency": "INR", "ambiguous": False}


def test_amount_decimal_comma_is_ambiguous():
    result = parse_amount("25.000,00 EUR")
    assert result["value"] is None
    assert result["ambiguous"] is True


def test_count_text_is_not_an_amount():
    assert parse_amount("2 items")["value"] is None
    assert parse_amount("2 items")["ambiguous"] is False
    assert parse_amount("Qty 5 x 100 INR")["value"] is None


def test_valid_amount_formats_are_preserved():
    assert parse_amount("INR 25,000.00")["value"] == 25000.0
    assert parse_amount("₹1,250")["value"] == 1250.0
    assert parse_amount("25,000.00 INR") == {"value": 25000.0, "currency": "INR", "ambiguous": False}
    assert parse_amount("INR 25,000 only")["value"] == 25000.0
    assert parse_amount("2")["value"] == 2.0


def test_trailing_words_keep_currency_but_drop_amount():
    result = parse_amount("INR 2 items")
    assert result["value"] is None
    assert result["currency"] == "INR"
    assert result["ambiguous"] is False


def test_names_match_ignores_case_and_punctuation():
    assert names_match("ABC Suppliers Pvt Ltd", "abc suppliers pvt. ltd.")
    assert not names_match("ABC Suppliers Pvt Ltd", "Global Trade Services LLC")
    assert normalise_name("  A  B ") == "a b"
