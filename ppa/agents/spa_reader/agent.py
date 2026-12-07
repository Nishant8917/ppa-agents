"""SPA Reader agent (CLAUDE.md 8.2).

CURRENT STATE (UI milestone): finds the SPA among uploads and checks it is readable. Section
search + model extraction with clause/page/quote lands in Sprint 1 Step 5 inside `run`.
"""
from __future__ import annotations

from ppa.agents.base import Agent, AgentResult, RunContext
from ppa.state.models import DealState, Question


class SpaReaderAgent(Agent):
    name = "spa_reader"
    title = "SPA reader"
    phase = 1
    reads = ["files"]
    writes = ["consideration", "deal.valuation_date"]
    description = "Consideration components and deal terms from the SPA, each with clause, page and quote."

    def precheck(self, state: DealState) -> str | None:
        if not any(f.role == "spa" for f in state.files):
            return "Upload the SPA (PDF or Word) and tag it as 'SPA'."
        return None

    def run(self, state: DealState, ctx: RunContext) -> AgentResult:
        spas = [f for f in state.files if f.role == "spa"]
        notes, questions = [], []
        for f in spas:
            if f.kind == "pdf" and not f.pages:
                questions.append(Question(
                    id=f"spa_reader:unreadable:{f.name}", agent=self.name, field_path="consideration",
                    text=f"{f.original_name} has no readable text (scanned?). Provide a text PDF or enable OCR.",
                    blocking=True))
            notes.append(f"SPA found: {f.original_name}" + (f" ({f.pages} pages)" if f.pages else ""))
        notes.append("Consideration extraction arrives in Sprint 1 Step 5 (stub run).")
        return AgentResult(updates={}, questions=questions, notes=notes)
