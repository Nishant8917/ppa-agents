"""The Excel workspace: number formats, the workbook preview, and figures typed over by the analyst."""
import time

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import sheet as S
from app.main import app
from ppa.orchestrator import runner
from ppa.state import edits, store

client = TestClient(app)


@pytest.mark.parametrize("value,fmt,shown", [
    (1234.5, '#,##0.0;(#,##0.0);"-"', "1,234.5"), (-1234.5, '#,##0.0;(#,##0.0);"-"', "(1,234.5)"),
    (0, '#,##0.0;(#,##0.0);"-"', "-"), (0.1234, "0.0%", "12.3%"), (2025, '"FY"\\ 0', "FY 2025"),
    (759, '_(* #,##0.0_);_(* \\(#,##0.0\\);_(* "-"??_);_(@_)', "759.0"),
    (-3, '_ * #,##0.00_ ;_ * \\-#,##0.00_ ;_ * "-"??_ ;_ @_ ', "-3.00"),
    (0, '_ * #,##0.00_ ;_ * \\-#,##0.00_ ;_ * "-"??_ ;_ @_ ', "-"), (12, "General", "12"), (-5, "0.00", "-5.00"),
])
def test_numbers_show_in_the_cells_own_format(value, fmt, shown):
    assert S.format_number(value, fmt) == shown


@pytest.fixture
def deal(recorded_llm):
    r = client.post("/demo", data={"kind": "full"}, follow_redirects=False)
    deal_id = r.headers["location"].rsplit("/", 1)[-1]
    client.post(f"/deals/{deal_id}/run", data={})
    t0 = time.time()
    while runner.is_running(deal_id) and time.time() - t0 < 30:
        time.sleep(0.05)
    return deal_id


def _ref(deal_id, kind, rows=None):
    """An FSA input cell fed by one client line (rows=1) or several (rows=2+)."""
    s = store.load(deal_id)
    wb = S.open_workbook(s)
    for sheet, spec in wb.index.items():
        for ref, w in spec["cells"].items():
            if w[2] != kind:
                continue
            n = len(edits.feeding_rows(s, w[0], w[1]))
            if rows is None or (n == 1 if rows == 1 else n >= 2):
                return sheet, ref, w
    raise AssertionError("no such cell")


def _values(deal_id):
    s = store.load(deal_id)
    wb = load_workbook(store.deal_dir(deal_id) / s.output_workbook, data_only=True)
    return {(ws.title, c.coordinate): c.value for ws in wb for row in ws.iter_rows(max_col=40) for c in row if c.value is not None}


def test_the_preview_shows_the_workbooks_own_cells(deal):
    r = client.get(f"/deals/{deal}/sheet?name=FSA-PL")
    assert r.status_code == 200 and 'data-sheet="FSA-PL"' in r.text and 'data-sheet-tab="Master Data"' in r.text
    sheet, ref, _ = _ref(deal, "input")
    assert "SUMIFS" in r.text and f'data-r="{ref}"' in r.text
    s = store.load(deal)
    for per, v in s.financials.historicals["employee_costs"].items():          # the index points at the right cell
        sh, c = S.open_workbook(s).refs[("employee_costs", per)].rsplit("!", 1)
        assert _values(deal)[(sh, c)] == pytest.approx(v.value)


@pytest.mark.parametrize("rows", [1, 2])
def test_an_edit_reaches_the_workbook_keeps_the_original_and_can_be_undone(deal, rows):
    sheet, ref, (fid, period, _) = _ref(deal, "input", rows)
    before_state, before = store.load(deal), _values(deal)
    was = before[(sheet, ref)]
    r = client.post(f"/deals/{deal}/figures", data={"sheet": sheet, "ref": ref, "value": f"{was + 50:,.2f}", "reason": "Restated"})
    assert r.status_code == 200 and r.headers["HX-Trigger"] == "workbook-changed" and "Restated" in r.text
    s = store.load(deal)
    assert _values(deal)[(sheet, ref)] == pytest.approx(was + 50)
    wb = load_workbook(store.deal_dir(deal) / s.output_workbook)
    assert str(wb[sheet][ref].value).startswith("=SUMIFS")                  # GT's sheet still holds the link
    assert s.figure_edits[0].original == pytest.approx(was)
    adj = [m for m in s.financials.master_rows if m.get("adjustment")]
    assert len(adj) == (0 if rows == 1 else 1)
    assert any("Restated" in (m["review"] or "") for m in s.financials.master_rows)
    assert client.post(f"/deals/{deal}/figures/{s.figure_edits[0].id}/undo").status_code == 200
    after = store.load(deal)
    assert _values(deal) == before and not after.figure_edits
    assert after.financials == before_state.financials
    assert [q.id for q in after.questions] == [q.id for q in before_state.questions]


def test_an_edit_survives_a_rerun_and_the_checks_follow_it(deal):
    sheet, ref, (fid, period, _) = _ref(deal, "input", 2)
    was = _values(deal)[(sheet, ref)]
    client.post(f"/deals/{deal}/figures", data={"sheet": sheet, "ref": ref, "value": str(was + 5000), "reason": "Test"})
    assert any(c.status == "fail" and c.period == period for c in store.load(deal).financials.checks)
    runner.run_agent(deal, "data_entry")
    s = store.load(deal)
    assert _values(deal)[(sheet, ref)] == pytest.approx(was + 5000)
    assert s.figure_edits[0].original == pytest.approx(was)
    assert len([m for m in s.financials.master_rows if m.get("adjustment")]) == 1
    assert any(c.status == "fail" and c.period == period for c in s.financials.checks)


def test_a_client_line_can_be_changed_on_master_data(deal):
    sheet, ref, (fid, period, _, label) = _ref(deal, "line", 2)
    s = store.load(deal)
    total = edits.cell_total(s, fid, period)
    was = _values(deal)[(sheet, ref)]
    r = client.post(f"/deals/{deal}/figures", data={"sheet": sheet, "ref": ref, "value": str(was + 10), "reason": "Typo"})
    assert r.status_code == 200
    s = store.load(deal)
    assert _values(deal)[(sheet, ref)] == pytest.approx(was + 10)
    assert edits.cell_total(s, fid, period) == pytest.approx(total + 10)
    assert s.figure_edits[0].line_label == label


def test_formulas_stay_locked_and_edits_need_a_number_and_a_reason(deal, monkeypatch):
    sheet, ref, _ = _ref(deal, "total")
    post = lambda **d: client.post(f"/deals/{deal}/figures", data=d)
    assert post(sheet=sheet, ref=ref, value="1", reason="x").status_code == 400
    sheet, ref, _ = _ref(deal, "input")
    assert post(sheet=sheet, ref=ref, value="abc", reason="x").status_code == 400
    assert post(sheet=sheet, ref=ref, value="1", reason=" ").status_code == 400
    assert post(sheet=sheet, ref="ZZ999", value="1", reason="x").status_code == 400
    monkeypatch.setattr(runner, "is_running", lambda _: True)
    assert post(sheet=sheet, ref=ref, value="1", reason="x").status_code == 409       # a run would overwrite it
    assert not store.load(deal).figure_edits


def test_a_rerun_does_not_move_lines_the_model_already_placed(deal, monkeypatch):
    """Re-runs reuse the model's answers, so confirming one line can never shift another."""
    import ppa.llm.provider as P
    before = {m.id: m.fsa_id for m in store.load(deal).mapping_log}
    assert (store.deal_dir(deal) / "model_answers.json").exists()
    calls = []
    real = P.get_client

    def counting(**kw):
        client_ = real(**kw)
        inner = client_.complete
        client_.complete = lambda req: (calls.append(req), inner(req))[1]
        return client_
    monkeypatch.setattr(P, "get_client", counting)
    runner.run_agent(deal, "data_entry")
    assert not calls and {m.id: m.fsa_id for m in store.load(deal).mapping_log} == before


def test_an_edit_is_flagged_when_the_figure_under_it_changes(deal):
    sheet, ref, (fid, period, _) = _ref(deal, "input", 2)
    client.post(f"/deals/{deal}/figures", data={"sheet": sheet, "ref": ref, "value": "777", "reason": "Test"})
    s = store.load(deal)
    assert not edits.moved(s.figure_edits[0]) and "Check your change" not in client.get(f"/deals/{deal}/panel/agent_panel").text
    row = next(r for r in edits.feeding_rows(s, fid, period) if not r.get("adjustment"))
    other = next(m["fsa_id"] for m in s.financials.master_rows if m.get("fsa_id") not in (None, fid) and m["statement"] == row["statement"])
    for m in s.mapping_log:                                              # the analyst moves one feeding line away
        if m.fsa_id == fid and edits.line_key(m.source_label) == edits.line_key(row["label"]):
            m.fsa_id, m.method, m.status = other, "user", "overridden"
    store.save(s)
    runner.run_agent(deal, "data_entry")
    s = store.load(deal)
    assert edits.moved(s.figure_edits[0]) and _values(deal)[(sheet, ref)] == pytest.approx(777)
    assert "Check your change" in client.get(f"/deals/{deal}/panel/agent_panel").text
    assert client.post(f"/deals/{deal}/figures/{s.figure_edits[0].id}/keep").status_code == 200
    assert not edits.moved(store.load(deal).figure_edits[0])


def test_the_mapping_grid_shows_every_line_once_with_amounts_sources_and_totals(deal):
    from app.web import mapping_grid
    s = store.load(deal)
    g = mapping_grid(s)
    rows = [r for sec in g["sections"] for grp in sec["groups"] for r in grp["rows"]]
    mids = [m.id for r in rows for m in r["ms"]]
    assert sorted(mids) == sorted(m.id for m in s.mapping_log)                   # nothing hidden, nothing twice
    for sec in g["sections"]:
        for grp in sec["groups"]:
            for p, total in zip(g["periods"], grp["sums"] or []):
                assert (total or 0) == pytest.approx(edits.cell_total(s, grp["fid"], p) or 0)
    page = client.get(f"/deals/{deal}?step=mapping").text
    f = s.files[0].original_name
    assert 'title="' + rows[0]["sources"][0]["tip"] + '"' in page and f">{f}<" not in page      # an icon, not the long name
    assert "lines add up" in page


def test_moving_a_line_moves_it_for_every_file_it_comes_from(deal):
    from ppa.state import lines
    s = store.load(deal)
    ms = next(ms for r, ms in zip(s.financials.master_rows, lines.decisions(s)[0]) if r["role"] == "input" and len({m.source.file for m in ms}) > 1)
    other = next(r["fsa_id"] for r in s.financials.master_rows if r["role"] == "input" and r["statement"] == ms[0].statement and r["fsa_id"] != ms[0].fsa_id)
    assert client.post(f"/deals/{deal}/mappings/{ms[0].id}", data={"fsa_id": other}).status_code == 200
    after = {m.id: m for m in store.load(deal).mapping_log}
    assert all(after[m.id].fsa_id == other and after[m.id].method == "user" for m in ms)
