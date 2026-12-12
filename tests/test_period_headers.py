"""Period headers: actual vs estimate read from a statement page. Synthetic files only."""
from ppa.intake.tables import tables_from_file


def test_a_statement_page_mentioning_plant_is_not_a_plan(tmp_path):
    from ppa.tools.make_synthetic import write_pdf
    p = tmp_path / "accounts.pdf"
    write_pdf(p, [["Example Limited", "(In Rs. crore)", "Balance Sheet as at March 31, 2026 March 31, 2025",
                   "Non-current assets", "Property, plant and equipment 2,000 1,900",
                   "Capital work-in-progress 60 50", "Total non-current assets 2,060 1,950"]])
    t = tables_from_file(p, p.name)[0][0]
    assert t.periods == ["FY26A", "FY25A"]
