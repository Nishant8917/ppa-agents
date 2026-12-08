from conftest import load_into_deal

from ppa.orchestrator import runner
from ppa.state import store
from ppa.state.models import DealMeta


def _deal(deal_id="de", client="acme-test"):
    store.create_deal(DealMeta(id=deal_id, name="Acme", client=client, base_unit="INR_mn"))
    return deal_id


def test_minimal_messy_workbook(recorded_llm):
    d = _deal()
    load_into_deal(d, "acme_minimal")
    s = runner.run_agent(d, "data_entry")
    assert s.agents["data_entry"].status == "done"
    fin = s.financials
    # units and orientation detected; everything converted to ₹ Mn
    tables = {t["where"].split(" › ")[1]: t for t in fin.tables}
    assert tables["P&L"]["unit"] == "INR_lakh" and tables["P&L"]["orientation"] == "columns"
    assert tables["Balance Sheet"]["unit"] == "INR" and tables["Balance Sheet"]["orientation"] == "rows"
    # GT has no "other operating income" row: scrap sales fold into Revenue Segment 1 (10,800 + 180 lakh)
    assert fin.historicals["revenue_from_operations"]["FY24A"].value == 1098.0
    assert fin.historicals["trade_receivables"]["FY23A"].value == 185.0             # 185,000,000 ₹
    assert fin.historicals["trade_receivables"]["FY23A"].sources[0].cell            # provenance
    # >= 90% mapped with high/medium confidence
    good = [m for m in s.mapping_log if m.confidence in ("high", "medium")]
    assert len(good) / len(s.mapping_log) >= 0.9
    # the planted subtotal error is caught as a question, and only that
    fails = [c for c in fin.checks if c.status == "fail"]
    assert len(fails) == 1 and fails[0].period == "FY23A" and abs(fails[0].diff - 50.0) < 1e-6
    assert any("Total Expenses" in q.text for q in s.questions)
    assert all(c.status == "pass" for c in fin.checks if c.id.startswith("bal:"))
    # the workbook was written
    assert s.output_workbook and (store.deal_dir(d) / s.output_workbook).exists()
    assert "Skipped hidden sheet 'Workings'" in " ".join(s.agents["data_entry"].notes)


def test_full_pack_merges_files_and_units(recorded_llm):
    d = _deal()
    load_into_deal(d, "acme_full")
    s = runner.run_agent(d, "data_entry")
    fin = s.financials
    assert fin.periods_actual == ["FY22A", "FY23A", "FY24A"]
    assert fin.periods_estimate == [f"FY{y}E" for y in range(25, 32)]
    # ₹ crore -> Mn; other operating income folds into Revenue Segment 1 (GT has no separate row)
    assert abs(fin.projections["revenue_from_operations"]["FY25E"].value - 1250.9) < 1e-6
    # Excel and PDF agree, so no conflict questions; all checks pass
    assert not [q for q in s.questions if ":conflict:" in q.id]
    assert all(c.status == "pass" for c in fin.checks)
    # duplicate labels resolved by heading
    borrowings = {m.fsa_id for m in s.mapping_log if m.source_label == "Borrowings"}
    assert borrowings == {"long_term_borrowings", "short_term_borrowings"}
    # customer list / asset register are not treated as financial statements
    assert not any("Customer" in m.source_label for m in s.mapping_log)
    # ...but they are inventoried for Identification / Fair value / MPEEM
    sup = s.supporting
    assert [e["file"] for e in sup["customer_list"]] == ["Acme_Customer_Revenue.xlsx"]
    assert [e["file"] for e in sup["fixed_asset_register"]] == ["Acme_Fixed_Asset_Register.xlsx"]
    assert set(sup["missing"]) == {"order_book", "headcount"}


def test_offline_falls_back_to_questions():
    """No model reachable: deterministic mapping still works; leftovers become questions."""
    d = _deal()
    load_into_deal(d, "acme_minimal")
    s = runner.run_agent(d, "data_entry")
    assert s.agents["data_entry"].status == "done"
    assert any("Changes in inventories of FG & WIP" in q.text for q in s.questions)
    assert any("Model unavailable" in n for n in s.agents["data_entry"].notes)


def test_unknown_unit_blocks_then_answer_unblocks(tmp_path):
    from openpyxl import Workbook
    from ppa.intake.uploads import add_local_file
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws.append(["Particulars", "FY23", "FY24"])
    ws.append(["Revenue from operations", 100, 120])
    ws.append(["Employee benefits expense", 40, 45])
    p = tmp_path / "nounit.xlsx"
    wb.save(p)
    d = _deal()
    add_local_file(d, p)
    s = runner.run_agent(d, "data_entry")
    q = next(q for q in s.questions if q.id.startswith("data_entry:unit:"))
    assert q.blocking and s.agents["data_entry"].status == "blocked"
    runner.answer_question(d, q.id, "₹ lakh [INR_lakh]")
    s = runner.run_agent(d, "data_entry")
    assert s.agents["data_entry"].status == "done"
    assert s.financials.historicals["revenue_from_operations"]["FY24A"].value == 12.0


def test_mapping_answer_is_remembered_for_the_client(recorded_llm):
    from ppa.intake import mapper
    d = _deal()
    load_into_deal(d, "acme_minimal")
    s = runner.run_agent(d, "data_entry")
    # pretend the model was unsure: answer a mapping question by hand
    q = next(q for q in runner.store.load(d).questions if q.id.startswith("data_entry:check:"))
    runner.answer_question(d, q.id, q.options[0])
    mapper.save_client_memory("acme-test", {"employee benefit exp.": "employee_costs"})
    s = runner.run_agent(d, "data_entry")
    m = next(m for m in s.mapping_log if m.source_label == "Employee benefit exp.")
    assert m.method == "client_memory"
    assert not [x for x in s.questions if x.id == q.id and not x.answer]
