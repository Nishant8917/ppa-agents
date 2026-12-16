"""Client files inside the workbook, and the live chain client tab -> Master Data -> FSA. Synthetic data only."""
import csv
import re

import pytest
from openpyxl import Workbook, load_workbook

from conftest import FIXTURES, client_link, load_into_deal
from ppa.excel import client_sheets
from ppa.orchestrator import runner
from ppa.state import edits, store
from ppa.state.models import DealMeta


def deal(name, unit="INR_mn"):
    store.create_deal(DealMeta(id=name, name=name, target="Target", base_unit=unit))
    return name


def run(name):
    s = runner.run_agent(name, "data_entry")
    assert s.agents["data_entry"].status in ("done", "blocked"), s.agents["data_entry"].error
    path = store.deal_dir(name) / s.output_workbook
    return s, load_workbook(path), load_workbook(path, data_only=True)


def prove(s, wb, stored):
    """Every Master Data figure is a link whose client cells give the figure the agent read (worked out here
    and as stored in the file), every FSA input cell equals the state, and no reference is broken."""
    links, fin = s.output_report["links"], s.financials
    assert not links["typed"] and not links["wrong"], links
    md = wb["Master Data"]
    cols = {p: 6 + i for i, p in enumerate(fin.periods_actual + fin.periods_estimate)}
    n = 0
    for i, r in enumerate(fin.master_rows):
        for p, v in r["values"].items():
            if p not in cols or v is None or r.get("gap_of"):
                continue
            c = md.cell(7 + i, cols[p])
            assert str(c.value).startswith("="), (r["label"], p, c.value)
            assert client_link(wb, c.value) == pytest.approx(v, abs=1e-4)
            assert stored["Master Data"][c.coordinate].value == pytest.approx(v, abs=1e-4)
            n += 1
    assert n == links["linked"] - sum(len(r["values"]) for r in fin.master_rows if r.get("gap_of"))
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                for name in re.findall(r"'((?:[^']|'')+)'!", c.value) if isinstance(c.value, str) and c.value.startswith("=") else ():
                    assert name.replace("''", "'") in wb.sheetnames
    assert stored["Link Check"]["C2"].value == links["linked"]
    assert stored["Link Check"]["C3"].value == 0 and stored["Link Check"]["C4"].value == 0
    return n


@pytest.mark.parametrize("folder", ["acme_minimal", "acme_full", "fresh_case"])
def test_every_figure_is_linked_to_its_client_cell(recorded_llm, folder):
    deal(folder)
    load_into_deal(folder, folder)
    s, wb, stored = run(folder)
    assert prove(s, wb, stored) > 30


def test_client_sheets_are_exact_copies(recorded_llm):
    deal("copy")
    load_into_deal("copy", "fresh_case")
    s, wb, _ = run("copy")
    ix, seen = wb["Client Files"], 0
    for r in range(6, ix.max_row + 1):
        tab, file, sheet = (ix.cell(r, c).value for c in (1, 2, 3))
        if not (tab in wb.sheetnames and file.endswith(".xlsx")):
            continue
        src = load_workbook(FIXTURES / "fresh_case" / file, data_only=True)[sheet]
        assert {c.coordinate: c.value for row in src.iter_rows() for c in row if c.value is not None} == \
               {c.coordinate: c.value for row in wb[tab].iter_rows() for c in row if c.value is not None}
        seen += 1
    assert seen >= 3


def _statement(ws_put, text=False):
    rows = [["Figures in INR lakhs"], ["Particulars", "FY2024", "FY2025"], ["Revenue from operations", 1000.5, 1200.0],
            ["Employee benefits expense", -300.0, -350.0], ["Other expenses", -100.0, -120.0], ["Finance costs", -50.0, -45.0],
            ["Profit before tax", 550.5, 685.0]]
    for r, row in enumerate(rows, 1):
        for c, v in enumerate(row, 1):
            if text and isinstance(v, float):
                v = f"({abs(v):,.1f})" if v < 0 else f"{v:,.1f}"
            ws_put(r, c, v)


def test_text_figures_units_and_signs(recorded_llm, tmp_path):
    """Figures typed as text, costs shown negative, lakh to million, and awkward sheet names."""
    from ppa.intake.uploads import add_local_file
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L 'draft' for the target co"
    _statement(lambda r, c, v: ws.cell(r, c, v), text=True)
    ws["A9"] = "=not a formula"
    ws["A9"].data_type = "s"
    wb.save(tmp_path / "Accounts.xlsx")
    deal("text")
    add_local_file("text", tmp_path / "Accounts.xlsx")
    s, out, stored = run("text")
    prove(s, out, stored)
    tab = out.sheetnames[5]
    assert len(tab) <= 31 and out[tab]["B3"].value == 1000.5 and out[tab]["B4"].value == -300.0
    assert out[tab]["A9"].data_type == "s"
    md = out["Master Data"]
    row = next(r for r in range(7, 20) if md.cell(r, 3).value == "Employee benefits expense")
    q = tab.replace("'", "''")
    assert md.cell(row, 6).value == f"=-'{q}'!B4*'Client Files'!$G$6"           # sign and unit are visible
    assert out["Client Files"]["G6"].value == "=100000/1000000"
    assert stored["Master Data"].cell(row, 6).value == pytest.approx(30.0)
    assert "stored as text" in out["Client Files"]["I6"].value


def test_csv_is_converted_and_linked(recorded_llm, tmp_path):
    from ppa.intake.uploads import add_local_file
    grid = {}
    _statement(lambda r, c, v: grid.__setitem__((r, c), v), text=True)
    with (tmp_path / "pnl statement.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        for r in range(1, 8):
            w.writerow([grid.get((r, c), "") for c in range(1, 4)])
    deal("csv")
    add_local_file("csv", tmp_path / "pnl statement.csv")
    prove(*run("csv"))


def test_pdf_becomes_a_tab_with_one_row_per_line(recorded_llm, tmp_path):
    from ppa.tools.make_synthetic import write_pdf
    from ppa.intake.uploads import add_local_file
    lines = ["Statement of profit and loss", "(INR in million)", "Particulars Q4FY25 Q3FY25 FY2025 FY2024",
             "Revenue from operations 310.0 300.0 1,200.0 1,000.5", "Employee benefits expense 90.0 88.0 350.0 300.0",
             "Other expenses 30.0 31.0 120.0 100.0", "Finance costs 11.0 - 45.0 50.0",
             "Profit before tax 179.0 181.0 685.0 550.5", "The accompanying notes are an integral part"]
    write_pdf(tmp_path / "Accounts FY25.pdf", [lines])
    deal("pdf")
    add_local_file("pdf", tmp_path / "Accounts FY25.pdf")
    s, wb, stored = run("pdf")
    prove(s, wb, stored)
    ws = wb[next(n for n in wb.sheetnames if n.startswith("C1"))]
    row = next(r for r in range(1, ws.max_row + 1) if ws.cell(r, 3).value == "Revenue from operations")
    assert [ws.cell(row, c).value for c in (1, 2, 4, 5, 6, 7)] == [1, 4, 310.0, 300.0, 1200.0, 1000.5]
    assert "accompanying notes" in ws.cell(row + 5, 3).value               # the whole page is there
    assert wb["Client Files"]["E6"].value.startswith("Converted from PDF")


def test_analyst_change_stays_typed_and_the_client_cell_is_kept(recorded_llm):
    deal("edit")
    load_into_deal("edit", "fresh_case")
    s, wb, _ = run("edit")
    row = next(r for r in s.financials.master_rows if r["role"] == "input" and r["fsa_id"] == "trade_receivables")
    p = next(iter(row["values"]))
    before = s.output_report["links"]["linked"]
    s = runner.rewrite_workbook("edit", lambda st: edits.add(st, "trade_receivables", p, 99.0, "restated", line=row["label"]))
    links = s.output_report["links"]
    assert links["changed"] == 1 and links["linked"] == before - 1 and not links["typed"] and not links["wrong"]
    wb = load_workbook(store.deal_dir("edit") / s.output_workbook)
    lc = wb["Link Check"]
    hit = next(r for r in range(1, lc.max_row + 1) if "Typed by the analyst" in str(lc.cell(r, 9).value))
    assert lc.cell(hit, 3).value.startswith("C1") and lc.cell(hit, 6).value == pytest.approx(row["values"][p])
    ref = lc.cell(hit, 5).value
    assert wb["Master Data"][ref].value == 99.0


def test_a_link_that_would_be_wrong_is_never_written(recorded_llm):
    """The file on the deal was changed after the run: its figures stay typed, flagged, and are counted."""
    deal("stale")
    load_into_deal("stale", "fresh_case")
    s, _, _ = run("stale")
    name = next(f.name for f in s.files if "Financials" in f.name)
    path = store.upload_dir("stale") / name
    src = load_workbook(path)
    part = next(r for r in s.financials.master_rows if r["role"] == "input" and r["parts"])["parts"]
    part = next(iter(part.values()))[0]
    src[part["sheet"]][part["cell"]].value = 123456
    src.save(path)
    s = runner.rewrite_workbook("stale")
    links = s.output_report["links"]
    assert len(links["typed"]) >= 1 and "holds 123,456.00" in links["typed"][0] and not links["wrong"]
    assert "not linked" in s.output_report["summary"]


def test_preview_walks_from_client_cell_to_fsa(recorded_llm):
    from fastapi.testclient import TestClient
    from app import sheet as S
    from app.main import app
    deal("view")
    load_into_deal("view", "fresh_case")
    s, wb, _ = run("view")
    book = S.open_workbook(s)
    tab, ref, what = next((t, r, w) for t, spec in book.index.items() for r, w in spec["cells"].items()
                          if w[2] == "client" and w[0])
    c = TestClient(app)
    card = c.get("/deals/view/cell", params={"sheet": tab, "ref": ref}).text
    assert what[4][0] in card and "FSA" in card
    sheet, mref = what[4][0].rsplit("!", 1)
    assert f"{tab}!{ref}".replace("&", "&amp;") in c.get("/deals/view/cell", params={"sheet": sheet, "ref": mref}).text
    assert c.get("/deals/view/sheet", params={"name": tab}).status_code == 200
    r = c.post("/deals/view/figures", data={"sheet": tab, "ref": ref, "value": "5", "reason": "x"})
    assert r.status_code == 400 and "client" in r.json()["detail"]


def test_tab_names_are_valid_and_unique():
    taken = {"master data"}
    names = [client_sheets.tab_name(x, taken) for x in ("C1 P&L [draft]/v2", "c1 p&l  draft  v2", "'x'" * 20, "Master Data")]
    assert len({n.lower() for n in names}) == 4
    assert all(len(n) <= 31 and not re.search(r"[\[\]:*?/\\]", n) and not n.startswith("'") for n in names)


def test_gap_explained_by_the_client_is_a_live_formula(recorded_llm, tmp_path):
    """The client's total less its own lines: linked to the client's total cell and to the Master Data rows."""
    from ppa.intake.uploads import add_local_file
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    _statement(lambda r, c, v: ws.cell(r, c, v))
    ws["C7"] = 600.123                                    # client's PBT, below its lines (685) by a one-off
    ws["A9"] = "FY25 reported PBT includes a one-off restructuring charge."
    wb.save(tmp_path / "Accounts.xlsx")
    deal("gap")
    add_local_file("gap", tmp_path / "Accounts.xlsx")
    s, out, stored = run("gap")
    i, row = next((i, r) for i, r in enumerate(s.financials.master_rows) if r.get("gap_of"))
    ref = f"{'FG'[s.financials.periods_actual.index('FY25A')]}{7 + i}"
    assert row["gap_of"] == "pbt" and "'C1 P&L'!C7*" in out["Master Data"][ref].value and "-(" in out["Master Data"][ref].value
    assert stored["Master Data"][ref].value == pytest.approx((600.123 - 685.0) / 10)
    links = s.output_report["links"]
    assert not links["typed"] and not links["wrong"]


def test_a_change_in_the_client_tab_reaches_the_fsa_totals(recorded_llm):
    """The chain is live: +100 in the client's revenue cell (INR lakh) is +10 (INR mn) in PBT on GT's sheet."""
    from ppa.excel.calc import Calc
    from app import sheet as S
    deal("flow")
    load_into_deal("flow", "fresh_case")
    s, wb, _ = run("flow")
    book = S.open_workbook(s)
    tab, ref, what = next((t, r, w) for t, spec in book.index.items() for r, w in spec["cells"].items()
                          if w[2] == "client" and str(w[0]).startswith("revenue") and w[1] == "FY25A")
    sheet, cell = book.refs[("pbt", "FY25A")].rsplit("!", 1)
    at = wb[sheet][cell]
    before = Calc(wb).value(sheet, at.row, at.column)
    wb[tab][ref].value += 100
    assert Calc(wb).value(sheet, at.row, at.column) - before == pytest.approx(10.0)


def test_every_sheet_of_a_client_file_opens_in_documents(recorded_llm, tmp_path):
    """Sheet names like "P&L plan" or "Q1 #2 + 50%" hold characters that mean something in a web address."""
    import html
    from fastapi.testclient import TestClient
    from app.main import app
    from ppa.intake.uploads import add_local_file
    wb = Workbook()
    wb.remove(wb.active)
    names = ["P&L plan", "BS plan", "Q1 #2 + 50%"]
    for n in names:
        _statement(lambda r, c, v, ws=wb.create_sheet(n): ws.cell(r, c, v))
        wb[n]["A20"] = f"only on {names.index(n)}"
    wb.save(tmp_path / "Plan.xlsx")
    deal("docs")
    add_local_file("docs", tmp_path / "Plan.xlsx")
    run("docs")
    c = TestClient(app)
    page = c.get("/deals/docs/docs/Plan.xlsx").text
    links = [html.unescape(x) for x in re.findall(r'href="([^"]*[?]sheet=[^"]*)"', page)]
    assert len(links) == 3
    for i, link in enumerate(links):
        assert f"only on {i}" in c.get(link).text, names[i]
