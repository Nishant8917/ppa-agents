import io
import time

from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import app
from ppa.orchestrator import runner
from ppa.state import store
from ppa.tools.data_guard import denylist_hits, violations

client = TestClient(app)


def _xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    ws.append(["Statement of profit and loss", "Rs. in lakhs"])
    ws.append(["Particulars", "FY23", "FY24"])
    ws.append(["Revenue from operations", 100, 120])
    ws.append(["Employee benefit expense", 40, 45])
    ws.append(["Profit before tax", 20, 25])
    bs = wb.create_sheet("Balance Sheet")
    bs.append(["Particulars", "FY23", "FY24"])
    bs.append(["Trade receivables", 10, 12])
    bs.append(["Share capital", 5, 5])
    bs.append(["Total assets", 50, 60])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _wait(deal_id, timeout=10):
    t0 = time.time()
    while runner.is_running(deal_id) and time.time() - t0 < timeout:
        time.sleep(0.05)


def test_full_ui_flow():
    assert client.get("/").status_code == 200
    r = client.post("/deals", data={"name": "Demo Deal", "standard": "INDAS103"}, follow_redirects=False)
    assert r.status_code == 303
    deal_id = r.headers["location"].rsplit("/", 1)[-1]
    assert client.get(f"/deals/{deal_id}").status_code == 200

    r = client.post(f"/deals/{deal_id}/files",
                    files=[("files", ("client fin.xlsx", _xlsx_bytes(),
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))])
    assert r.status_code == 200 and "Balance sheet" in r.text
    state = store.load(deal_id)
    sheets = {s.name: s for s in state.files[0].sheets}
    assert sheets["P&L"].classification == "pnl" and sheets["P&L"].unit_hint == "INR_lakh"
    assert sheets["Balance Sheet"].classification == "bs"

    r = client.post(f"/deals/{deal_id}/run", data={})
    assert r.status_code == 200
    _wait(deal_id)
    state = store.load(deal_id)
    assert state.agents["data_entry"].status == "done"
    assert state.agents["spa_reader"].status == "blocked"            # no SPA uploaded
    r = client.get(f"/deals/{deal_id}/panel/agents?polling=1")
    assert r.headers.get("HX-Trigger") == "agents-done"
    for p in ("files", "mappings", "questions", "workbook"):
        assert client.get(f"/deals/{deal_id}/panel/{p}").status_code == 200
    assert client.get(f"/deals/{deal_id}/log").status_code == 200
    assert client.get(f"/deals/{deal_id}/download").status_code == 404


def test_unknown_deal_404():
    assert client.get("/deals/nope-123").status_code == 404


def test_data_guard():
    assert violations(["fixtures/synthetic/acme/x.xlsx", "ppa/x.py"]) == []
    assert len(violations(["client.xlsx", "local/.env", "data/runs/x.json", "docs\\spa.pdf"])) == 4


def test_denylist_hits_are_case_insensitive_and_do_not_echo_the_term():
    hits = denylist_hits("CLAUDE.md", "run the ACME Widgets case", ["acme widgets", "other co"])
    assert len(hits) == 1 and "acme" not in hits[0].lower()
