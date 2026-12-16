"""Client lines as Master Data shows them, with the mapping decisions behind each one.

Master Data merges the same line from several files into one row (the plan and two sets of accounts, say), so one
row can have several mapping decisions. Moving the line has to move all of them.
"""
from __future__ import annotations

import re

from ppa.intake import fsa, mapper, segments
from ppa.state.models import DealState, MappingDecision

_NOTE_TAG = re.compile(r"\s*\((?:note|schedule|sch)\.?\s*[\w.]+\)\s*$", re.I)


def line_key(label: str) -> str:
    return mapper.normalise_label(label) or label


def feeds(m: MappingDecision) -> str | None:
    """The FSA line this decision's figures are shown on; None for totals, ignored and unmapped lines."""
    li = fsa.by_id().get(m.fsa_id or "")
    return (li.writes_to or li.id) if li and not li.is_subtotal else None


def where(m: MappingDecision) -> str:
    return f"{m.source.file} › {m.source.sheet}" if m.source.sheet else f"{m.source.file} p.{m.source.page}"


def decisions(state: DealState) -> tuple[list[list[MappingDecision]], list[MappingDecision]]:
    """(for each row of Master Data, its mapping decisions; decisions with no row of their own)."""
    by_place: dict[tuple[str, str], list[MappingDecision]] = {}
    for m in state.mapping_log:
        by_place.setdefault((where(m), line_key(m.source_label)), []).append(m)
    used: set[str] = set()
    out: list[list[MappingDecision]] = []
    for r in state.financials.master_rows:
        got: list[MappingDecision] = []
        if r.get("role") != "reference" and not r.get("adjustment"):
            keys = {line_key(r["label"]), line_key(_NOTE_TAG.sub("", r["label"]))}
            is_input = r.get("role") == "input"
            # revenue streams are mapped to "revenue" and then spread over GT's segment rows
            lands = {r.get("fsa_id")} | ({segments.AUTO_ID} if (r.get("fsa_id") or "").startswith("revenue_segment") else set())
            for src in [x.strip() for x in (r.get("sources") or "").split(";") if x.strip()]:
                hits = [m for k in keys for m in by_place.get((src, k), []) if m.id not in used
                        and (feeds(m) in lands if is_input else feeds(m) is None or r.get("role") == "split")]
                got += hits if is_input else hits[:1]      # the same label twice on a page is two rows
            used |= {m.id for m in got}
        out.append(got)
    return out, [m for m in state.mapping_log if m.id not in used]


def siblings(state: DealState, mid: str) -> list[MappingDecision]:
    """Every decision that moves together with this one: the same line of Master Data."""
    rows, _ = decisions(state)
    return next((ms for ms in rows if any(m.id == mid for m in ms)), None) or [m for m in state.mapping_log if m.id == mid]
