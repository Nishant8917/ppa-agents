"""Deals list, deal workspace, panels, runs, run log and downloads."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from app.web import templates, workspace_context
from ppa.orchestrator import runner
from ppa.state import store
from ppa.state.models import DealMeta, RunEvent

router = APIRouter()

PANELS = {"files", "mappings", "questions", "agents", "workbook"}


def _load(deal_id: str):
    try:
        return store.load(deal_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Deal not found")


@router.get("/", response_class=HTMLResponse)
def deals_page(request: Request):
    return templates.TemplateResponse(request, "deals.html", {"deals": store.list_deals()})


@router.post("/deals")
def create_deal(name: str = Form(...), target: str = Form(""), acquirer: str = Form(""),
                client: str = Form(""), standard: str = Form("INDAS103"),
                currency: str = Form("INR"), base_unit: str = Form("INR_mn"),
                valuation_date: str = Form("")):
    meta = DealMeta(id=store.new_deal_id(name), name=name.strip(), target=target.strip(),
                    acquirer=acquirer.strip(), client=client.strip(), standard=standard,
                    currency=currency, base_unit=base_unit, valuation_date=valuation_date or None)
    store.create_deal(meta)
    return RedirectResponse(f"/deals/{meta.id}", status_code=303)


@router.get("/deals/{deal_id}", response_class=HTMLResponse)
def workspace(request: Request, deal_id: str):
    return templates.TemplateResponse(request, "workspace.html", workspace_context(_load(deal_id)))


@router.get("/deals/{deal_id}/panel/{panel}", response_class=HTMLResponse)
def panel(request: Request, deal_id: str, panel: str):
    if panel not in PANELS:
        raise HTTPException(404)
    ctx = workspace_context(_load(deal_id))
    resp = templates.TemplateResponse(request, f"partials/{panel}.html", ctx)
    # The agent board polls while a run is live; on the first poll after it ends, tell the other
    # panels (questions, mappings, workbook) to refresh.
    if panel == "agents" and request.query_params.get("polling") and not ctx["running"]:
        resp.headers["HX-Trigger"] = "agents-done"
    return resp


@router.post("/deals/{deal_id}/run", response_class=HTMLResponse)
def run(request: Request, deal_id: str, agent: str = Form("")):
    state = _load(deal_id)
    only = {agent} if agent else None
    started = runner.start_run(deal_id, only)
    if not started:
        store.log_event(state, RunEvent(kind="info", message="run already in progress"))
        store.save(state)
    ctx = workspace_context(store.load(deal_id))
    ctx["running"] = ctx["running"] or started
    return templates.TemplateResponse(request, "partials/agents.html", ctx)


@router.get("/deals/{deal_id}/log", response_class=HTMLResponse)
def run_log(request: Request, deal_id: str):
    state = _load(deal_id)
    events = list(reversed(state.run_log[-500:]))
    llm_calls = [e for e in events if e.kind == "llm_call"]
    return templates.TemplateResponse(request, "runlog.html",
                                      {"deal": state.deal, "events": events, "llm_calls": llm_calls})


@router.get("/deals/{deal_id}/download")
def download(deal_id: str):
    state = _load(deal_id)
    if not state.output_workbook:
        raise HTTPException(404, "No workbook produced yet")
    path = (store.deal_dir(deal_id) / state.output_workbook).resolve()
    if store.deal_dir(deal_id).resolve() not in path.parents or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, filename=f"{state.deal.id}_output.xlsx")
