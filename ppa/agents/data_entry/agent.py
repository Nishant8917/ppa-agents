"""Data Entry agent (CLAUDE.md 8.1).

CURRENT STATE (UI milestone): inventory + sheet-classification check only. It reads the upload
profiles, reports which statements were found, and raises questions for what is missing or
ambiguous. The full pipeline — map -> normalise -> reconcile -> write FSA tabs — lands in
Sprint 1 Step 4 inside this same `run` method, so the UI and orchestrator do not change.
"""
from __future__ import annotations

from ppa.agents.base import Agent, AgentResult, RunContext
from ppa.state.models import DealState, Question


class DataEntryAgent(Agent):
    name = "data_entry"
    title = "Data entry"
    phase = 1
    reads = ["files"]
    writes = ["financials", "mapping_log"]
    description = "Client financials (any layout) -> GT FSA P&L and FSA BS, reconciled, with questions."

    def precheck(self, state: DealState) -> str | None:
        if not any(f.role == "client_data" and f.kind in ("excel", "csv", "pdf") for f in state.files):
            return "Upload at least one client financials file (Excel, CSV or PDF)."
        return None

    def run(self, state: DealState, ctx: RunContext) -> AgentResult:
        found: dict[str, list[str]] = {}
        questions: list[Question] = []
        units: set[str] = set()
        for f in state.files:
            if f.role != "client_data":
                continue
            for sh in f.sheets:
                if sh.hidden:
                    continue
                found.setdefault(sh.classification or "other", []).append(f"{f.original_name} › {sh.name}")
                if sh.unit_hint:
                    units.add(sh.unit_hint)
                if sh.classification_confidence == "low" and sh.classification != "other":
                    questions.append(Question(
                        id=f"data_entry:classify:{f.name}:{sh.name}", agent=self.name,
                        field_path=f"files.{f.name}.{sh.name}.classification",
                        text=f"Is sheet '{sh.name}' in {f.original_name} a {sh.classification.upper()} statement?",
                        options=["Yes", "No — ignore this sheet", "It is a different statement"]))

        for stmt, label in (("pnl", "Profit & Loss"), ("bs", "Balance Sheet")):
            if stmt not in found:
                questions.append(Question(
                    id=f"data_entry:missing:{stmt}", agent=self.name, field_path=f"financials.{stmt}",
                    text=f"No {label} sheet was recognised in the uploads. Which file/sheet holds it?",
                    blocking=True))
        if not units:
            questions.append(Question(
                id="data_entry:unit", agent=self.name, field_path="financials.unit",
                text="What unit are the client's figures in?", blocking=True,
                options=["₹ (absolute)", "₹ thousand", "₹ lakh", "₹ crore", "₹ million"]))
        elif len(units) > 1:
            questions.append(Question(
                id="data_entry:unit_mixed", agent=self.name, field_path="financials.unit",
                text=f"Files use different units ({', '.join(sorted(units))}). Confirm each file's unit.",
                blocking=False))

        notes = [f"{k}: {len(v)} sheet(s) — " + "; ".join(v[:4]) for k, v in sorted(found.items())]
        notes.append("Mapping to FSA rows arrives in Sprint 1 Step 4 (stub run).")
        ctx.log(f"inventory: {sum(len(v) for v in found.values())} visible sheets")
        return AgentResult(updates={}, questions=questions, notes=notes)
