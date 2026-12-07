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
    ws = wb["FSA BS"]
    labels = {ws.cell(row=r, column=2).value: r for r in range(1, ws.max_row + 1)}
    r_ta = labels["Total assets"]
    assert str(ws.cell(row=r_ta, column=4).value).startswith("=")          # live formula
    r_rec = labels["Trade receivables"]
    assert ws.cell(row=r_rec, column=4).value == 160.0
    assert "Source:" in ws.cell(row=r_rec, column=4).comment.text
    assert {"Checks", "Mapping"} <= set(wb.sheetnames)


def test_template_mode_never_overwrites_formulas(filled_state, tmp_path):
    tpl = tmp_path / "GT FSA template.xlsx"
    shutil.copyfile(FIXTURES / "fsa_template" / "FSA_template.xlsx", tpl)
    wb = load_workbook(tpl)
    ws = wb["FSA P&L"]
    # a GT-style trap: an input row that GT computes with a formula
    rows = {ws.cell(row=r, column=2).value: r for r in range(1, ws.max_row + 1)}
    ws.cell(row=rows["Other income"], column=4, value="=1+1")
    wb.save(tpl)
    from ppa.intake.uploads import add_local_file
    add_local_file("w", tpl, role="template")
    state = store.load("w")
    out = tmp_path / "out.xlsx"
    rep = export(state, store.upload_dir("w"), out)
    assert rep.template == "GT FSA template.xlsx" and rep.written > 50
    assert any(ref.endswith(f"D{rows['Other income']}") for ref in rep.skipped_formula)
    wb2 = load_workbook(out)
    assert wb2["FSA P&L"].cell(row=rows["Other income"], column=4).value == "=1+1"
    assert wb2["FSA P&L"].cell(row=rows["Revenue from operations"], column=4).value == 820.0
    # template sheets untouched in order and name; extras appended after
    assert wb2.sheetnames[:2] == ["FSA P&L", "FSA BS"]
