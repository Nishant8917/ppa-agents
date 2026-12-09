"""Notes to accounts: face lines broken down into GT's FSA rows when the note adds up."""
from conftest import FIXTURES, load_into_deal

from ppa.intake import notes
from ppa.intake.tables import extract_grid, tables_from_file
from ppa.orchestrator import runner
from ppa.state import store
from ppa.state.models import DealMeta

COORD = lambda r, c: f"{chr(65 + c)}{r + 1}"


def test_note_numbers_on_the_face_and_note_blocks():
    f = FIXTURES / "fresh_case" / "Nimbus_Financials_FY22-FY25.xlsx"
    tables, _ = tables_from_file(f, f.name)
    by_cls = {t.classification: t for t in tables}
    assert set(by_cls) == {"pnl", "bs", "notes"}
    face = [by_cls["pnl"], by_cls["bs"]]
    assert {r.label: r.note for t in face for r in t.rows if r.note}["Other current liabilities"] == "12"
    blocks = notes.blocks([by_cls["notes"]])
    assert [(b.number, len(b.lines)) for b in blocks] == [("5", 2), ("6", 3), ("12", 5), ("14", 2), ("15", 4), ("16", 3)]
    linked = notes.link(face, blocks)
    labels = {r.key: r.label for t in face for r in t.rows}
    assert {labels[k]: b.ref for k, b in linked.items()}["Loans and advances"] == "Note 15"


def test_note_ref_in_label_and_title_link():
    grid = [["Particulars", "FY24", "FY25"],
            ["Trade payables (Note 9)", 10, 12],
            ["Other current liabilities", 5, 6]]
    face = extract_grid(grid, "f.xlsx", "BS", None, COORD)
    assert [(r.label, r.note) for r in face.rows] == [("Trade payables", "9"), ("Other current liabilities", None)]
    ngrid = [["Notes to accounts", None, None], ["Particulars", "FY24", "FY25"],
             ["Other current liabilities", None, None], ["Salary payable", 2, 2], ["Statutory dues", 3, 4],
             ["Total", 5, 6]]
    nt = extract_grid(ngrid, "f.xlsx", "Notes", None, COORD)
    b = notes.blocks([nt])
    assert len(b) == 1 and b[0].number is None and b[0].total is not None
    assert list(notes.link([face], b).values())[0].title == "Other current liabilities"   # matched by title


def test_data_entry_splits_face_lines_from_notes(recorded_llm):
    store.create_deal(DealMeta(id="nt", name="Notes", base_unit="INR_mn", client="notes-test"))
    load_into_deal("nt", "fresh_case", only=["Nimbus_Financials_FY22-FY25.xlsx"])
    s = runner.run_agent("nt", "data_entry")
    h = s.financials.historicals
    # Note 12 Other current liabilities (FY25A, lakh -> Rs mn): 85 + 112 + 95 + 68 + 50 = 410
    assert h["salary_payables"]["FY25A"].value == 11.2
    assert h["accrued_expenses"]["FY25A"].value == 9.5
    assert h["unearned_revenues"]["FY25A"].value == 6.8
    assert round(h["other_current_liabilities"]["FY25A"].value, 6) == 13.5          # statutory dues + capital creditors
    assert h["current_tax_assets"]["FY25A"].value == 8.5 and h["prepaid_expenses"]["FY25A"].value == 5.0
    assert h["amortisation"]["FY25A"].value == 2.5 and h["d_and_a"]["FY25A"].value == 47.0
    assert "Note 12" in h["salary_payables"]["FY25A"].sources[0].quote
    # planted: Note 14 is 10 lakh short in FY24A -> face kept that year, question raised
    deb = next(x for x in s.financials.note_splits if x["note_ref"] == "Note 14")
    assert deb["status"] == "partial" and deb["kept_periods"] == ["FY24A"]
    assert h["trade_receivables"]["FY24A"].value == 261.0
    assert not any(q.id.startswith("data_entry:note:") for q in s.questions)    # flagged, not asked
    assert any("Note 14 does not add up" in (r["review"] or "") for r in s.financials.master_rows)
    # splitting never changes the total: Note 12 lines add back to the face line (410 lakh = 41.0 Rs mn)
    parts = ("salary_payables", "accrued_expenses", "unearned_revenues", "other_current_liabilities")
    assert round(sum(h[k]["FY25A"].value for k in parts), 6) == 41.0
