"""The Excel workspace: the workbook preview, the card for a clicked cell, and figures typed over by the analyst."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from app import sheet as S
from app.web import templates, view_globals, workspace_context
from ppa.intake.tables import parse_number
from ppa.orchestrator import runner
from ppa.state import edits, store
from ppa.state.models import RunEvent

router = APIRouter()
BUSY = "The agent is running. Try again when it finishes, so nothing is overwritten."


def _load(deal_id: str):
    try:
        return store.load(deal_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Deal not found")


def not_running(deal_id: str) -> None:
    """A run saves the state it started from, so a change made while it runs would be lost."""
    if runner.is_running(deal_id):
        raise HTTPException(409, BUSY)


@router.get("/deals/{deal_id}/sheet", response_class=HTMLResponse)
def sheet(request: Request, deal_id: str, name: str = ""):
    state = S.ensure_indexed(_load(deal_id))
    wb = S.open_workbook(state)
    ctx = {**view_globals(state), "wb": wb, "running": runner.is_running(deal_id),
           "g": S.grid(state, wb, name) if wb else None}
    return templates.TemplateResponse(request, "partials/sheet.html", ctx)


def _card(request: Request, state, sheet: str, ref: str):
    wb = S.open_workbook(state)
    card = S.cell_card(state, wb, sheet, ref) if wb else None
    if card is None:
        raise HTTPException(404, "No such cell")
    ctx = workspace_context(state)
    return templates.TemplateResponse(request, "partials/cell_card.html", {**ctx, "c": card})


@router.get("/deals/{deal_id}/cell", response_class=HTMLResponse)
def cell(request: Request, deal_id: str, sheet: str, ref: str):
    return _card(request, _load(deal_id), sheet, ref)


@router.post("/deals/{deal_id}/figures", response_class=HTMLResponse)
def change_figure(request: Request, deal_id: str, sheet: str = Form(...), ref: str = Form(...), value: str = Form(""),
                  reason: str = Form("")):
    """An input figure typed over: stored with its reason, laid over the agent's figures, workbook rewritten."""
    not_running(deal_id)
    state = _load(deal_id)
    wb = S.open_workbook(state)
    w = S.what(wb, sheet, ref) if wb else None
    if w is not None and w[2] == "client":
        raise HTTPException(400, "This is the client's own file, so it stays as sent. Change the figure on Master Data or the FSA sheet.")
    if w is None or w[2] == "total":
        raise HTTPException(400, "This cell holds a template formula, so it stays locked.")
    x = parse_number(value.strip())
    if x is None:
        raise HTTPException(400, "Type a number, for example 1,250.5 or (30).")
    if w[2] == "line" and w[3].startswith(edits.ADJUSTMENT):
        raise HTTPException(400, "This row is worked out from your change. Change the figure on the FSA sheet instead.")

    def change(st):
        e = edits.add(st, w[0], w[1], x, reason, line=w[3] if w[2] == "line" else None)
        store.log_event(st, RunEvent(kind="override", agent="data_entry",
                                     message=f"{e.line_label or e.fsa_id} {e.period}: {e.original} → {e.value} ({e.reason})"))
    try:
        state = runner.rewrite_workbook(deal_id, change)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    wb = S.open_workbook(state)
    if w[2] == "line":                                   # an adjustment row above can move the line
        sheet_cells = wb.index[sheet]["cells"]
        ref = next((c for c, y in sheet_cells.items() if y == w), ref)
    resp = _card(request, state, sheet, ref)
    resp.headers["HX-Trigger"] = "workbook-changed"
    return resp


@router.post("/deals/{deal_id}/figures/{edit_id}/keep")
def keep_figure(deal_id: str, edit_id: str):
    not_running(deal_id)
    _load(deal_id)
    with store.edit(deal_id) as state:
        try:
            edits.confirm(state, edit_id)
        except KeyError:
            raise HTTPException(404, "That change is no longer there.")
    return Response(status_code=200, headers={"HX-Trigger": "workbook-changed"})


@router.post("/deals/{deal_id}/figures/{edit_id}/undo")
def undo_figure(deal_id: str, edit_id: str):
    not_running(deal_id)
    _load(deal_id)

    def change(st):
        e = edits.undo(st, edit_id)
        store.log_event(st, RunEvent(kind="override", agent="data_entry",
                                     message=f"Undone: {e.line_label or e.fsa_id} {e.period} back to the agent's figure"))
    try:
        runner.rewrite_workbook(deal_id, change)
    except KeyError:
        raise HTTPException(404, "That change is already undone.")
    return Response(status_code=200, headers={"HX-Trigger": "workbook-changed"})
