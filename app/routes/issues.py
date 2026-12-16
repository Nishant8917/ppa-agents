"""Failed checks: apply the suggested fix, accept the gap with a reason, or take the acceptance back."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException
from fastapi.responses import Response

from app.routes.sheet import not_running
from ppa.intake import fsa
from ppa.orchestrator import runner
from ppa.state import edits, issues, store
from ppa.state.models import RunEvent

router = APIRouter()
GONE = "This has changed since the page was drawn. Look at the updated card and try again."


def _load(deal_id: str):
    try:
        return store.load(deal_id)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Deal not found")


def _changed(trigger: str = "workbook-changed") -> Response:
    return Response(status_code=200, headers={"HX-Trigger": trigger})


@router.post("/deals/{deal_id}/issues/accept")
def accept(deal_id: str, key: str = Form(...), reason: str = Form("")):
    not_running(deal_id)
    _load(deal_id)

    def change(st):
        i = issues.accept(st, key, reason)
        store.log_event(st, RunEvent(kind="override", agent="data_entry", message=f"Accepted: {i.title} ({reason.strip()})"))
    try:
        runner.rewrite_workbook(deal_id, change)
    except KeyError:
        raise HTTPException(404, GONE)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return _changed()


@router.post("/deals/{deal_id}/issues/reopen")
def reopen(deal_id: str, key: str = Form(...)):
    not_running(deal_id)
    _load(deal_id)

    def change(st):
        a = issues.reopen(st, key)
        store.log_event(st, RunEvent(kind="override", agent="data_entry", message=f"No longer accepted: {a.title}"))
    try:
        runner.rewrite_workbook(deal_id, change)
    except KeyError:
        raise HTTPException(404, GONE)
    return _changed()


@router.post("/deals/{deal_id}/issues/fix")
def fix(deal_id: str, key: str = Form(...), part: int = Form(-1), sig: str = Form(...), fsa_id: str = Form("")):
    """Apply the suggested fix. It is worked out again here and applied only if it is still the one shown."""
    not_running(deal_id)
    try:
        issue = issues.find(_load(deal_id), key)
    except KeyError:
        raise HTTPException(409, GONE)
    f = dict(issue.fixes).get(part)
    if f is None or f.sig != sig:
        raise HTTPException(409, GONE)
    note = f"Closes the gap: {issue.title[0].lower()}{issue.title[1:]}"
    if f.kind in ("undo", "flip"):
        def change(st):
            if f.kind == "undo":
                edits.undo(st, f.edit_id)
            for fid, period, value in f.figures:
                edits.add(st, fid, period, value, "Sign reversed. " + note, line=f.row)
            store.log_event(st, RunEvent(kind="override", agent="data_entry", message=f"{f.button}: {f.row}. {note}"))
        try:
            runner.rewrite_workbook(deal_id, change)
        except KeyError:
            raise HTTPException(409, GONE)
        return _changed()
    target = "ignore" if f.kind == "drop" else fsa_id
    if f.kind != "drop" and target not in f.fits:
        raise HTTPException(400, "Pick the FSA line this belongs to.")
    with store.edit(deal_id) as st:
        for m in st.mapping_log:
            if m.id in f.mids:
                m.fsa_id, m.method, m.confidence, m.status, m.reasoning = target, "user", "high", "overridden", note
        li = fsa.by_id().get(target)
        store.log_event(st, RunEvent(kind="override", agent="data_entry",
                                     message=f"{f.row} → {li.label if li else 'left out'}. {note}"))
    runner.start_run(deal_id, runner.targets_after_answer("data_entry", ["mapping_log"]))
    return _changed("agents-changed")
