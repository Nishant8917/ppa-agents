"""Reported (audited) statements beat a plan's columns for the same year. Synthetic files only."""
import re

import pytest
from openpyxl import Workbook

from ppa.intake.uploads import add_local_file
from ppa.llm import provider as llm_provider
from ppa.orchestrator import runner
from ppa.state import store
from ppa.state.models import DealMeta

ANSWERS = {"travel expenses": "selling_marketing"}


@pytest.fixture
def mapping_llm(monkeypatch):
    def reply(req):
        rows = re.findall(r"^#(\d+) \| ([^|]+) \|", req.user_content, re.M)
        return {"mappings": [{"row": int(n), "fsa_id": ANSWERS.get(lab.strip().lower(), "unmapped"),
                              "confidence": "high", "reasoning": "recorded"} for n, lab in rows]}
    mock = llm_provider.MockProvider(reply)
    monkeypatch.setattr(llm_provider, "get_provider", lambda name=None: mock)


def _plan(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan P&L"
    ws.append(["Example Co plan", None, None, None, None])
    ws.append(["INR crore"])
    ws.append([None, "FY24A", "FY25A", "FY26E", "FY27E"])
    ws.append(["Revenue from operations", 1000, 1100, 1200, 1300])
    ws.append(["Travel expenses", 20, 22, 24, 26])
    ws.append(["Other expenses", 300, 330, 360, 390])
    ws.append(["Depreciation and amortisation expenses", 48, 49, 50, 51])
    wb.save(path)
    return path


def _reported(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Statement of profit and loss"
    ws.append(["Example Co audited statement of profit and loss (INR crore)"])
    ws.append([None, "FY25", "FY26"])
    ws.append(["Revenue from operations", 1105, 1210])
    ws.append(["Other expenses", 352, 385])          # includes travel
    ws.append(["Depreciation and amortisation expenses", 49.5, 50.5])
    wb.save(path)
    return path


def test_reported_years_take_no_plan_figures(tmp_path, mapping_llm):
    store.create_deal(DealMeta(id="rp", name="Example", base_unit="INR_crore"))
    add_local_file("rp", _plan(tmp_path / "Example_plan.xlsx"))
    add_local_file("rp", _reported(tmp_path / "Example_accounts.xlsx"))
    s = runner.run_agent("rp", "data_entry")
    fin = s.financials
    assert fin.periods_actual == ["FY24A", "FY25A", "FY26A"]
    assert fin.periods_estimate == ["FY27E"]
    h = fin.historicals
    # reported years: the accounts only, even where the plan uses a line the accounts do not (travel)
    assert h["revenue_from_operations"]["FY25A"].value == 1105
    assert h["d_and_a"]["FY26A"].value == 50.5
    assert "FY25A" not in h.get("selling_marketing", {}) and "FY26A" not in h.get("selling_marketing", {})
    assert h["other_expenses"]["FY26A"].value == 385
    # a year only the plan has keeps the plan; projections stay
    assert h["revenue_from_operations"]["FY24A"].value == 1000
    assert h["selling_marketing"]["FY24A"].value == 20
    assert fin.projections["revenue_from_operations"]["FY27E"].value == 1300
    assert not [q for q in s.questions if ":conflict:" in q.id]
    assert any("Plan figures for FY25, FY26 not used in the P&L" in n for n in s.agents["data_entry"].notes)
    # Master Data carries no plan row for a reported year
    travel = next(r for r in fin.master_rows if r["label"] == "Travel expenses" and r["role"] == "input")
    assert set(travel["values"]) == {"FY24A", "FY27E"}
