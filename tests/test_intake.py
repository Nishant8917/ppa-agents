from ppa.intake import doc_text, units
from ppa.intake.periods import parse_period
from ppa.intake.reconcile import source_arithmetic
from ppa.intake.tables import SourceRow, SourceTable, parse_number


def test_unit_detection():
    assert units.detect_unit(["(Rs. in lakhs)"]) == "INR_lakh"
    assert units.detect_unit(["₹ Crore"]) == "INR_crore"
    assert units.detect_unit(["All amounts in ₹ Million unless stated otherwise"]) == "INR_mn"
    assert units.detect_unit(["Amount in Rs."]) == "INR"
    assert units.detect_unit(["Revenue 1,000,000"]) is None


def test_convert_and_cross_currency_refused():
    assert units.convert(10, "INR_lakh", "INR_mn") == 1.0
    assert units.convert(1, "INR_crore", "INR_mn") == 10.0
    import pytest
    with pytest.raises(ValueError):
        units.convert(1, "USD_mn", "INR_mn")


def test_parse_amount():
    assert units.parse_amount("INR 1,250,000,000") == (1_250_000_000.0, "INR")
    assert units.parse_amount("₹125 crore") == (1_250_000_000.0, "INR")
    assert units.parse_amount("up to USD 2.5 million") == (2_500_000.0, "USD")
    assert units.parse_amount("one hundred crore") is None


def test_periods():
    assert parse_period("FY 2023-24").label() == "FY24A"
    assert parse_period("FY25E").label() == "FY25E"
    assert parse_period("Mar-24").fy == 2024
    assert parse_period("Total") is None


def test_parse_number():
    assert parse_number("(1,234.5)") == -1234.5 and parse_number("-") == 0.0 and parse_number("12%") is None


def test_source_arithmetic_catches_bad_total():
    rows = [SourceRow(key=f"k{i}", label=l, values={"FY24A": v}, cells={}) for i, (l, v) in
            enumerate([("Materials", 10.0), ("Staff", 5.0), ("Total expenses", 16.0)])]
    t = SourceTable(file="f", sheet="s", page=None, orientation="columns", unit="INR", unit_evidence=None,
                    periods=["FY24A"], rows=rows)
    fails = [c for c in source_arithmetic(t, 0.5) if c.status == "fail"]
    assert len(fails) == 1 and fails[0].diff == 1.0


def test_doc_text_clauses_and_quote_location(synthetic_fixtures):
    pages = doc_text.pages_of(synthetic_fixtures / "acme_full" / "Acme_SPA.pdf")
    clauses = [p.clause for p in doc_text.passages(pages)]
    assert "3.4" in clauses and "9.1" in clauses and "31" not in clauses   # '31 March' is not a clause
    assert doc_text.locate("an additional amount of up to INR 200,000,000", pages) == 2
    assert doc_text.locate("a sentence that is not in the agreement", pages) is None
