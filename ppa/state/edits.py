"""Figures the analyst types over in the workbook preview.

An edit never replaces what the agent read. It is stored on its own (DealState.figure_edits) and laid over
the agent's output by apply(); strip() takes it off again. So the original is always kept, an edit survives a
re-run, and undoing one brings the client's figure back.

Where an edit lands in Master Data (the FSA cells are SUMIFS over that sheet, so they follow):
  * one client line feeds the cell, or the analyst edited a Master Data row: that row's figure changes and its
    Review column says what it was
  * several lines (or none) feed the cell: an "Analyst adjustment" row carries the difference, and the
    client's own lines stay as they are
All arithmetic here is plain Python; no model is involved.
"""
from __future__ import annotations

from typing import Any

from ppa.intake import fsa, reconcile
from ppa.state.lines import line_key
from ppa.state.models import DealState, FigureEdit, Val

ADJUSTMENT = "Analyst adjustment"


def _grid(state: DealState, period: str) -> dict[str, dict[str, Val]]:
    return state.financials.historicals if period.endswith("A") else state.financials.projections


def feeding_rows(state: DealState, fid: str, period: str) -> list[dict]:
    """The Master Data rows the FSA cell adds up for this year."""
    return [r for r in state.financials.master_rows
            if r.get("fsa_id") == fid and (r.get("values") or {}).get(period) is not None]


def cell_total(state: DealState, fid: str, period: str) -> float | None:
    rows = feeding_rows(state, fid, period)
    return round(sum(r["values"][period] for r in rows), 6) if rows else None


# ----------------------------------------------------------------------------- overlay
def strip(state: DealState) -> None:
    """Take every edit off: the financials are again exactly what the agent produced."""
    fin = state.financials
    kept = []
    for r in fin.master_rows:
        if r.get("adjustment"):
            continue
        if "original" in r:
            r["values"].update({p: v for p, v in r["original"].items() if v is not None})
            for p, v in r["original"].items():
                if v is None:
                    r["values"].pop(p, None)
            r["review"] = r.pop("review_before", "")
            del r["original"]
        kept.append(r)
    fin.master_rows = kept
    for key, before in fin.before_edits.items():
        fid, period = key.split("|")
        grid = _grid(state, period)
        if before is None:
            grid.get(fid, {}).pop(period, None)
            if fid in grid and not grid[fid]:
                del grid[fid]
        else:
            grid.setdefault(fid, {})[period] = Val[float].model_validate(before)
    fin.before_edits = {}


def apply(state: DealState) -> None:
    """Lay every stored edit over the agent's output, then recompute the checks and their questions."""
    had = bool(state.financials.before_edits)
    strip(state)
    for e in sorted(state.figure_edits, key=lambda e: e.line is None):     # client lines first, then cell totals
        _apply_one(state, e)
    if had or state.figure_edits:
        _recheck(state)


def _note(e: FigureEdit) -> str:
    was = "blank" if e.original is None else reconcile.fmt(e.original)
    return f"{e.period} changed from {was} to {reconcile.fmt(e.value)} by the analyst: {e.reason}"


def _apply_one(state: DealState, e: FigureEdit) -> None:
    rows = feeding_rows(state, e.fsa_id, e.period)
    if e.line is not None:
        row = next((r for r in state.financials.master_rows
                    if r.get("fsa_id") == e.fsa_id and not r.get("adjustment") and line_key(r["label"]) == e.line), None)
        e.applied = row is not None
        if row is None:                       # the line moved to another FSA row since: say so, change nothing
            return
        delta = _set_row(row, e)
    elif len(rows) == 1 and not rows[0].get("adjustment"):
        delta = _set_row(rows[0], e)
        e.applied = True
    else:
        e.original = cell_total(state, e.fsa_id, e.period)
        delta = round(e.value - (e.original or 0.0), 6)
        _adjust(state, e, delta)
        e.applied = True
    _shift(state, e, delta)


def _set_row(row: dict, e: FigureEdit) -> float:
    row.setdefault("review_before", row.get("review") or "")
    was = row["values"].get(e.period)
    row.setdefault("original", {}).setdefault(e.period, was)
    e.original = was
    row["values"][e.period] = e.value
    row["review"] = " ".join(x for x in (row.get("review"), _note(e) + ".") if x)
    return round(e.value - (was or 0.0), 6)


def _adjust(state: DealState, e: FigureEdit, delta: float) -> None:
    rows = state.financials.master_rows
    li = fsa.by_id()[e.fsa_id]
    row = next((r for r in rows if r.get("adjustment") and r["fsa_id"] == e.fsa_id), None)
    if row is None:
        row = {"statement": li.statement, "fsa_id": e.fsa_id, "label": f"{ADJUSTMENT}: {li.label}", "heading": "",
               "sources": "Analyst", "review": "", "values": {}, "role": "input", "adjustment": True}
        last = max((i for i, r in enumerate(rows) if r.get("fsa_id") == e.fsa_id), default=None)
        if last is None:                      # keep GT's order when the line had no client row at all
            pos = {x.id: i for i, x in enumerate(fsa.catalog())}
            last = max((i for i, r in enumerate(rows) if r.get("role") == "input"
                        and pos.get(r.get("fsa_id") or "", 999) < pos[e.fsa_id]), default=-1)
        rows.insert(last + 1, row)
    row["values"][e.period] = round((row["values"].get(e.period) or 0.0) + delta, 6)
    row["review"] = " ".join(x for x in (row["review"], _note(e) + ".") if x)


def _shift(state: DealState, e: FigureEdit, delta: float) -> None:
    """Move the FSA figure in the state by the same amount, so checks and evidence match the workbook."""
    fin, grid, key = state.financials, _grid(state, e.period), f"{e.fsa_id}|{e.period}"
    val = grid.get(e.fsa_id, {}).get(e.period)
    if key not in fin.before_edits:
        fin.before_edits[key] = val.model_dump(mode="json") if val else None
    base = val or Val[float](value=0.0, unit=fin.unit, period=e.period, set_by=e.by)
    grid.setdefault(e.fsa_id, {})[e.period] = base.model_copy(update={
        "value": round((base.value or 0.0) + delta, 6), "status": "overridden", "set_by": e.by,
        "confidence": "high", "reasoning": _note(e)})


# ----------------------------------------------------------------------------- checks after an edit
def figures(state: DealState) -> dict[str, dict[str, float]]:
    """FSA input line -> year -> figure."""
    flat: dict[str, dict[str, float]] = {}
    for grid in (state.financials.historicals, state.financials.projections):
        for fid, per in grid.items():
            for p, v in per.items():
                if v.value is not None:
                    flat.setdefault(fid, {})[p] = v.value
    return flat


def client_where(check) -> str:
    """"file › sheet cell" or "file p.2 p2 line 17", as the subtotal check's message gives it."""
    return check.message.split("client's own figure (", 1)[-1].rsplit(") = ", 1)[0]


def client_totals(state: DealState) -> dict[str, dict[str, tuple[float, str]]]:
    """The client's own totals the last run compared with, and where each one is."""
    out: dict[str, dict[str, tuple[float, str]]] = {}
    for c in state.financials.checks:
        if c.id.startswith("sub:") and c.expected is not None:
            out.setdefault(c.id.split(":")[1], {})[c.period] = (c.expected, client_where(c))
    return out


def _recheck(state: DealState) -> None:
    """Re-test the totals that can move with an edited figure. Checks on the client's own files
    (src:) and on the years (per:) do not depend on the FSA figures and are left alone."""
    fin = state.financials
    fresh = reconcile.subtotal_checks(figures(state), client_totals(state), fin.periods_actual + fin.periods_estimate)
    new = {c.id: c for c in fresh}                       # same order as the agent's run
    kept = [new.pop(c.id, None) if c.id.startswith(("sub:", "bal:")) else c for c in fin.checks]
    fin.checks = [c for c in kept if c is not None] + list(new.values())
    _refresh_check_questions(state)


def _refresh_check_questions(state: DealState) -> None:
    """An edit that closes a gap closes its question. One that opens a gap shows as a failed check; only a
    balance sheet that stops balancing raises a question, since the P&L question blames the client's file."""
    from ppa.agents.data_entry.agent import DataEntryAgent
    prefix = "financials.checks."
    explained = any(r.get("heading") == "Explained by the client's note" for r in state.financials.master_rows)
    now = {q.id: q for q in DataEntryAgent()._check_questions(state.financials.checks)
           if q.field_path == prefix + "balance" or not explained}
    edited_now = any(e.applied for e in state.figure_edits)
    out, seen = [], set()
    for q in state.questions:
        if q.answer or q.agent != "data_entry" or not (q.field_path.startswith(prefix) and q.id.startswith("data_entry:check:")):
            out.append(q)
            seen.add(q.id)
            continue
        new = now.get(q.id)
        if new is None:
            continue
        table = new.text.split("\n\n")[1] if "\n\n" in new.text else new.text
        out.append(q if table in q.text else new)
        seen.add(q.id)
    out += [q for qid, q in now.items() if qid not in seen
            and (not edited_now or q.field_path == prefix + "balance")]
    state.questions = out
    refresh_status(state)


def refresh_status(state: DealState) -> None:
    st = state.agents.get("data_entry")
    if st and st.status in ("blocked", "done"):
        st.status = "blocked" if any(q.blocking and not q.answer and q.agent == "data_entry" for q in state.questions) else "done"


# ----------------------------------------------------------------------------- the analyst's actions
def add(state: DealState, fid: str, period: str, value: float, reason: str, line: str | None = None,
        by: str = "user:analyst") -> FigureEdit:
    """Store an edit (replacing an earlier one on the same figure) and lay it over the financials."""
    li = fsa.by_id().get(fid)
    if li is None or li.is_subtotal:
        raise ValueError("This cell holds a template formula, so it stays locked.")
    if not reason.strip():
        raise ValueError("Say why the figure changes. The reason is kept with the workbook.")
    key = line_key(line) if line else None
    state.figure_edits = [e for e in state.figure_edits if not (e.fsa_id == fid and e.period == period and e.line == key)]
    e = FigureEdit(fsa_id=fid, period=period, line=key, line_label=line, value=round(float(value), 6),
                   reason=reason.strip(), by=by)
    state.figure_edits.append(e)
    apply(state)
    e.typed_over = e.original
    return e


def moved(e: FigureEdit) -> bool:
    """The figure under the edit is no longer the one the analyst typed over (a line was re-mapped since)."""
    return e.applied and abs((e.original or 0.0) - (e.typed_over or 0.0)) > 0.005


def confirm(state: DealState, edit_id: str) -> FigureEdit:
    """The analyst keeps the edit although the figure under it has changed."""
    e = next((e for e in state.figure_edits if e.id == edit_id), None)
    if e is None:
        raise KeyError(edit_id)
    e.typed_over = e.original
    return e


def undo(state: DealState, edit_id: str) -> FigureEdit:
    e = next((e for e in state.figure_edits if e.id == edit_id), None)
    if e is None:
        raise KeyError(edit_id)
    state.figure_edits = [x for x in state.figure_edits if x.id != edit_id]
    apply(state)
    return e


def edited(state: DealState) -> dict[tuple[str, str], list[FigureEdit]]:
    out: dict[tuple[str, str], list[Any]] = {}
    for e in state.figure_edits:
        if e.applied:
            out.setdefault((e.fsa_id, e.period), []).append(e)
    return out
