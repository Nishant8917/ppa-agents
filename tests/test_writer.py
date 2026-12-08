import shutil

import pytest
from conftest import FIXTURES, load_into_deal
from openpyxl import load_workbook

from ppa.excel.writer import export
from ppa.orchestrator import runner
from ppa.state import store
from ppa.state.models import DealMeta


@pytest.fixture
def filled_state(recorded_llm):
    store.create_deal(DealMeta(id="w", name="Acme", base_unit="INR_mn"))
    load_into_deal("w", "acme_full", only=["Acme_Audited_Financials_FY22-FY24.xlsx"])
    return runner.run_agent("w", "data_entry")


def test_generated_workbook_has_formulas_values_and_sources(filled_state):
    wb = load_workbook(store.deal_dir("w") / filled_state.output_workbook)
    ws = wb["FSA -BS"]
    labels = {ws.cell(row=r, column=2).value: r for r in range(1, ws.max_row + 1)}
    r_ta = labels["Total Asset"]
    assert r_ta == 45 and labels["BS Check"] == 79                         # GT's row layout
    assert str(ws.cell(row=r_ta, column=3).value).startswith("=")          # live formula
    r_rec = labels["Trade receivables"]
    assert ws.cell(row=r_rec, column=3).value == 160.0
    assert "Source:" in ws.cell(row=r_rec, column=3).comment.text
    pl = wb["FSA-PL"]
    pl_rows = {pl.cell(row=r, column=2).value: r for r in range(1, pl.max_row + 1)}
    assert pl.cell(row=10, column=3).value.startswith("FY 20")
    assert pl.cell(row=pl_rows["Employee benefits expense"], column=3).value < 0   # GT shows expenses negative
    assert {"Checks", "Mapping"} <= set(wb.sheetnames)


def test_template_mode_never_overwrites_formulas(filled_state, tmp_path):
    tpl = tmp_path / "GT FSA template.xlsx"
    shutil.copyfile(FIXTURES / "fsa_template" / "FSA_template.xlsx", tpl)
    wb = load_workbook(tpl)
    ws = wb["FSA-PL"]
    # a GT-style trap: an input row that GT computes with a formula
    rows = {ws.cell(row=r, column=2).value: r for r in range(1, ws.max_row + 1)}
    ws.cell(row=rows["Other Income"], column=4, value="=1+1")
    wb.save(tpl)
    from ppa.intake.uploads import add_local_file
    add_local_file("w", tpl, role="template")
    state = store.load("w")
    out = tmp_path / "out.xlsx"
    rep = export(state, store.upload_dir("w"), out)
    assert rep.template == "GT FSA template.xlsx" and rep.written > 50
    assert any(ref.endswith(f"D{rows['Other Income']}") for ref in rep.skipped_formula)
    wb2 = load_workbook(out)
    assert wb2["FSA-PL"].cell(row=rows["Other Income"], column=4).value == "=1+1"
    assert wb2["FSA-PL"].cell(row=rows["Revenue Segment 1"], column=4).value == 832.0   # 820 revenue + 12 other operating income
    # template sheets untouched in order and name; extras appended after
    assert wb2.sheetnames[:2] == ["FSA-PL", "FSA -BS"]


GT_WORDING = {   # labels exactly as they appear on GT's FSA sheets (notes, dashes and typos included)
    "Other Income": "Other Income (other income should be kept as +ve)",
    "Finance Cost other than ROU": "Finance Cost other then ROU",
    "Amortisation of Intangibles": "Ammortisation of Intangibles",
    "ROU Depreciation": "ROU Depreciation- to be kept blank if actual rent avalaible",
    "Security Deposit": "Secutity Deposit",
    "Other Non Current Assets": "Other Non Current Assets (please specify nature in colum Q)",
    "Provisions": "Provisions (specify nature in column Q)",
}


def test_rows_found_with_gt_wording_and_repeated_labels(tmp_path):
    from ppa.excel.writer import _row_index, build_default_template
    p = build_default_template(tmp_path / "t.xlsx", ["FY24A", "FY25A", "FY26E"], "T", "INR_mn")
    wb = load_workbook(p)
    for ws in wb:
        for r in range(11, ws.max_row + 1):
            v = ws.cell(row=r, column=2).value
            if v in GT_WORDING:
                ws.cell(row=r, column=2, value=GT_WORDING[v])
    pl = _row_index(wb["FSA-PL"], "pnl", 10, {})
    bs = _row_index(wb["FSA -BS"], "bs", 10, {})
    assert {"other_income", "finance_costs", "amortisation", "rou_depreciation"} <= set(pl)
    assert pl["d_and_a"] != pl["amortisation"]
    assert bs["security_deposits"] == 35 and bs["other_non_current_assets"] == 25
    # repeated labels go to the right section, top-down
    assert (bs["lease_liabilities_non_current"], bs["lease_liabilities_current"]) == (53, 64)
    assert (bs["long_term_provisions"], bs["short_term_provisions"]) == (58, 74)
    assert (bs["loan_receivables_non_current"], bs["loan_receivables_current"]) == (21, 41)
