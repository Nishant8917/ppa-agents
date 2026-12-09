"""Plans with several cases (synthetic): the base case feeds the FSA, the others are reference only."""
from ppa.agents.data_entry.agent import DataEntryAgent
from ppa.intake.tables import SourceRow, SourceTable, extract_grid


def _t(sheet, rev, cls="pnl", title=""):
    rows = [SourceRow(key=f"f|{sheet}|A4", label="Revenue", values={"FY26A": 100.0, "FY27E": rev}, cells={}),
            SourceRow(key=f"f|{sheet}|A5", label="Costs", values={"FY26A": 60.0, "FY27E": rev * 0.6}, cells={})]
    return SourceTable(file="plan.xlsx", sheet=sheet, page=None, orientation="columns", unit="INR_lakh",
                       unit_evidence=None, periods=["FY26A", "FY27E"], rows=rows, classification=cls, title=title)


def test_base_case_used_others_kept_for_reference():
    a = DataEntryAgent()
    base, bear, bs = _t("Base case", 120), _t("Bear case", 105), _t("Balance sheet", 1, cls="bs")
    qs, notes = [], []
    kept, other = a._pick_scenario([bear, base, bs], {}, qs, notes)
    assert kept == [base, bs] and other == [bear] and not qs
    rows = a._scenario_rows(other, kept, ["FY26A"])
    assert rows[0]["fsa_id"] is None and rows[0]["role"] == "reference"
    assert rows[0]["heading"] == "Bear case (not used)" and rows[0]["values"]["FY27E"] == 105


def test_no_base_case_asks_once():
    a = DataEntryAgent()
    up, down = _t("Upside case", 130), _t("Downside case", 90)
    qs, notes = [], []
    kept, other = a._pick_scenario([up, down], {}, qs, notes)
    assert len(kept) == 1 and len(other) == 1 and len(qs) == 1 and not qs[0].blocking
    kept2, _ = a._pick_scenario([up, down], {qs[0].id: "Downside case"}, [], [])
    assert kept2 == [down]


def test_unit_in_footnote_under_the_table():
    grid = [["Plan summary", None, None], [None, "FY 25-26 A", "FY 26-27 E"],
            ["Revenue", "1,000", "1,100"], ["Costs", "600", "650"], [None, None, None],
            ["All figures in ₹ lakh unless stated.", None, None]]
    t = extract_grid(grid, "f.xlsx", "S", None, lambda r, c: f"{chr(65 + c)}{r + 1}")
    assert t.unit == "INR_lakh" and t.periods == ["FY26A", "FY27E"]
    assert t.rows[0].values == {"FY26A": 1000.0, "FY27E": 1100.0}


def test_footnote_explains_a_profit_gap():
    t = _t("Base case", 120)
    t.footnotes = ["All figures in ₹ lakh. FY26 reported PAT includes one-off restructuring charge."]
    assert DataEntryAgent._footnote_for("pat", ["FY26A"], [t])
    assert DataEntryAgent._footnote_for("pat", ["FY27E"], [t]) is None          # note is about FY26 only
    assert DataEntryAgent._footnote_for("ebitda", ["FY26A"], [t]) is None       # names PAT, not EBITDA
    t.footnotes = ["FY26 PAT differs."]                                          # no one-off named
    assert DataEntryAgent._footnote_for("pat", ["FY26A"], [t]) is None
