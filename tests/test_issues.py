"""Failed checks as problems: grouped once, a fix suggested only with evidence, accepted with a reason."""
import time

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app
from ppa.intake import reconcile
from ppa.intake.tables import SourceRow, SourceTable
from ppa.orchestrator import runner
from ppa.state import issues, store
from ppa.state.models import DealMeta, DealState, Financials, MappingDecision, SourceRef, Val

client = TestClient(app)
YEARS = ["FY24A", "FY25A"]
WHERE = "book.xlsx › BS"


def _state(rows, totals, stmt="bs"):
    """rows: (label, fsa id or None, figures). totals: fsa total -> the client's own figures."""
    grid, master, log, flat = {}, [], [], {}
    for n, (label, fid, vals) in enumerate(rows, 5):
        values = dict(zip(YEARS, vals))
        master.append({"statement": stmt, "fsa_id": fid, "label": label, "sources": WHERE, "values": values, "review": "",
                       "role": "input" if fid else "unused"})
        log.append(MappingDecision(id=f"book.xlsx|BS|A{n}", source=SourceRef(file="book.xlsx", sheet="BS", cell=f"A{n}"),
                                   source_label=label, fsa_id=fid or "unmapped", method="llm", confidence="medium"))
        if fid:
            for p, v in values.items():
                flat.setdefault(fid, {})[p] = flat.get(fid, {}).get(p, 0) + v
    for fid, per in flat.items():
        grid[fid] = {p: Val[float](value=v, set_by="data_entry") for p, v in per.items()}
    client_own = {t: {p: (v, f"{WHERE} {c}40") for p, v, c in zip(YEARS, vals, "BC")} for t, vals in totals.items()}
    checks = reconcile.subtotal_checks(flat, client_own, YEARS)
    return DealState(deal=DealMeta(id="x", name="x"), mapping_log=log, financials=Financials(
        historicals=grid, periods_actual=YEARS, unit="INR_mn", checks=checks, master_rows=master))


BASE = [("Plant", "ppe", (500, 520)), ("Debtors", "trade_receivables", (200, 230)), ("Stock", "inventories", (100, 110)),
        ("Capital", "share_capital", (300, 300)), ("Reserves", "reserves_and_surplus", (400, 450)),
        ("Creditors", "trade_payables", (100, 110))]
OWN = {"total_assets": (800, 860), "total_equity_and_liabilities": (800, 860)}


def _one(rows, totals=OWN):
    found = issues.build(_state(rows, totals))
    assert len(found) == 1
    return found[0]


def test_figures_that_agree_raise_nothing():
    assert issues.build(_state(BASE, OWN)) == []


def test_an_unused_line_that_equals_the_gap_is_offered():
    i = _one(BASE[:2] + [("Goods in hand", None, (100, 110))] + BASE[3:])
    assert i.kind == "balance" and i.blocking and len(i.parts) == 1          # the total's check is folded in
    assert i.fix.kind == "map" and i.fix.row == "Goods in hand" and i.fix.mids == ["book.xlsx|BS|A7"]
    assert "inventories" in i.fix.fits and "trade_payables" not in i.fix.fits


def test_a_wrong_sign_a_double_count_and_a_wrong_group_are_told_apart():
    i = _one(BASE[:5] + [("Creditors", "trade_payables", (-100, -110))])
    assert i.fix.kind == "flip" and i.fix.figures == [("trade_payables", "FY24A", 100), ("trade_payables", "FY25A", 110)]
    i = _one(BASE + [("Stock-in-trade", "inventories", (100, 110))])
    assert i.fix.kind == "drop" and i.fix.row == "Stock-in-trade" and "counted twice" in i.fix.text
    own = {**OWN, "total_non_current_assets": (500, 520), "total_current_assets": (300, 340)}
    i = _one(BASE[:2] + [("Stock", "other_non_current_assets", (100, 110))] + BASE[3:], own)     # two totals off, one problem
    fix = i.parts[0].fix
    assert fix.kind == "move" and "inventories" in fix.fits and not set(fix.fits) & {"ppe", "trade_payables"}


def test_no_evidence_means_no_fix():
    i = _one(BASE[:2] + [("Goods in hand", None, (100, 95))] + BASE[3:])       # equals the gap in one year only
    assert i.fix is None and i.parts[0].fix is None and i.parts[0].unused == ["Goods in hand"]


def test_a_gap_that_runs_down_the_pnl_is_one_problem():
    rows = [("Sales", "revenue_from_operations", (1000, 1100)), ("Materials", "cogs", (400, 450)), ("Overheads", "other_overheads", (0, 0)), ("Tax", "current_tax", (50, 60))]
    found = issues.build(_state(rows, {"ebitda": (500, 530), "ebit": (500, 530), "pbt": (500, 530), "pat": (450, 470)}, "pnl"))
    assert [i.key for i in found] == ["sub:ebitda"] and found[0].parts[0].carried == ["EBIT", "PBT", "PAT"]
    assert found[0].parts[0].zero == ["Overheads"]                             # what to ask the client about
    ref = found[0].gaps[1].ref
    assert (ref.file, ref.sheet, ref.cell) == ("book.xlsx", "BS", "C40")       # the client's total, in the failing year


def test_a_pdf_total_is_found_by_page_and_line():
    s = _state(BASE[:5], {"total_assets": (800, 999)})
    c = next(c for c in s.financials.checks if c.id == "sub:total_assets:FY25A")
    c.message = c.message.replace(f"{WHERE} C40", "accounts.pdf p.2 p2 line 17")
    ref = issues.client_ref(c)
    assert (ref.file, ref.page, ref.cell) == ("accounts.pdf", 2, "p2 line 17")


def test_a_numbered_profit_line_is_not_added_into_the_tax_total():
    rows = [("3 Profit from ordinary activities before tax", 900), ("a) Current tax", 200), ("b) Deferred tax", 30), ("Total tax expense", 230)]
    t = SourceTable("a.pdf", None, 2, "columns", "INR_mn", None, ["FY25A"], [
        SourceRow(f"a.pdf|p2|L{n}", lab, {"FY25A": v}, {"FY25A": f"p2 line {n}"}) for n, (lab, v) in enumerate(rows, 5)])
    assert [c.status for c in reconcile.source_arithmetic(t, 0.5)] == ["pass"]


@pytest.fixture
def deal(recorded_llm):
    r = client.post("/demo", data={"kind": "full"}, follow_redirects=False)
    deal_id = r.headers["location"].rsplit("/", 1)[-1]
    client.post(f"/deals/{deal_id}/run", data={})
    _wait(deal_id)
    return deal_id


def _wait(deal_id):
    t0 = time.time()
    while runner.is_running(deal_id) and time.time() - t0 < 30:
        time.sleep(0.05)


def _bump(deal, by, reason="Test"):
    """Type over trade receivables so the balance sheet stops balancing."""
    from app.sheet import open_workbook
    s = store.load(deal)
    p = s.financials.periods_actual[-1]
    sheet, ref = open_workbook(s).refs[("trade_receivables", p)].rsplit("!", 1)
    v = s.financials.historicals["trade_receivables"][p].value
    assert client.post(f"/deals/{deal}/figures", data={"sheet": sheet, "ref": ref, "value": str(v + by), "reason": reason}).status_code == 200


def _note(deal):
    s = store.load(deal)
    return load_workbook(store.deal_dir(deal) / s.output_workbook)["Master Data"]["A5"].value or ""


def _balance(deal):
    return next(i for i in issues.build(store.load(deal)) if i.kind == "balance")


def test_an_unbalanced_sheet_gives_a_draft_until_it_is_fixed_or_accepted(deal):
    assert client.get(f"/deals/{deal}/download").status_code == 200 and not _note(deal)
    _bump(deal, 500)
    r = client.get(f"/deals/{deal}/download")
    assert r.status_code == 409 and "does not balance" in r.json()["detail"]
    draft = client.get(f"/deals/{deal}/download?draft=1")
    assert draft.status_code == 200 and "DRAFT_does-not-balance" in draft.headers["content-disposition"]
    assert _note(deal).startswith("DRAFT: the balance sheet does not balance")
    bar, panel = client.get(f"/deals/{deal}/panel/dealbar").text, client.get(f"/deals/{deal}/panel/agent_panel").text
    assert "Final workbook" in bar and "disabled" in bar
    assert panel.count("The balance sheet does not balance") == 1                # one card, not a card and a question

    key = _balance(deal).key
    post = lambda what, **d: client.post(f"/deals/{deal}/issues/{what}", data={"key": key, **d})
    assert post("accept", reason="  ").status_code == 400
    assert post("accept", reason="Restated after year end").status_code == 200
    assert client.get(f"/deals/{deal}/download").status_code == 200
    assert "Accepted by the analyst: Restated after year end" in _note(deal)
    s = store.load(deal)
    assert s.agents["data_entry"].status == "done"
    runner.run_agent(deal, "data_entry")                                         # the acceptance outlives a re-run
    assert _balance(deal).accepted and client.get(f"/deals/{deal}/download").status_code == 200
    _bump(deal, 40)                                                              # a different gap is open again
    assert _balance(deal).lapsed and client.get(f"/deals/{deal}/download").status_code == 409
    assert "the gap has changed since" in client.get(f"/deals/{deal}/panel/agent_panel").text
    assert post("accept", reason="Still fine").status_code == 200 and post("reopen").status_code == 200
    assert client.get(f"/deals/{deal}/download").status_code == 409


def test_the_suggested_fix_is_applied_only_if_it_is_still_the_one_shown(deal):
    _bump(deal, 500)
    i = _balance(deal)
    assert i.fix.kind == "undo"
    post = lambda sig: client.post(f"/deals/{deal}/issues/fix", data={"key": i.key, "part": "-1", "sig": sig})
    assert post("undo|other|123").status_code == 409
    assert post(i.fix.sig).status_code == 200
    s = store.load(deal)
    assert not s.figure_edits and not issues.build(s) and client.get(f"/deals/{deal}/download").status_code == 200


def test_a_dropped_line_is_offered_back_and_one_click_adds_it(deal):
    s = store.load(deal)
    row = next(r for r in s.financials.master_rows if r.get("fsa_id") == "inventories")
    for m in s.mapping_log:
        if m.fsa_id == "inventories":
            m.fsa_id, m.method, m.status = "ignore", "user", "overridden"
    store.save(s)
    runner.run_agent(deal, "data_entry")
    i = _balance(deal)
    assert i.fix and i.fix.kind == "map" and i.fix.row == row["label"] and "inventories" in i.fix.fits
    data = {"key": i.key, "part": "-1", "sig": i.fix.sig}
    assert client.post(f"/deals/{deal}/issues/fix", data=data).status_code == 400      # the analyst picks the line
    assert client.post(f"/deals/{deal}/issues/fix", data={**data, "fsa_id": "inventories"}).status_code == 200
    _wait(deal)
    assert not [x for x in issues.build(store.load(deal)) if x.kind == "balance"]


def test_the_evidence_for_a_check_is_the_clients_total_not_its_first_line(deal):
    _bump(deal, 500)
    part = _balance(deal).parts[0]
    g, key = part.gaps[0], "sub:" + part.fid
    r = client.get(f"/deals/{deal}/evidence/total", params={"key": key, "period": g.period})
    assert r.status_code == 200 and ("x-focus" in r.text or "focus" in r.text)
    assert f"{g.expected:,.2f}" in r.text
    assert client.get(f"/deals/{deal}/evidence/total", params={"key": "sub:nope", "period": g.period}).status_code == 404
