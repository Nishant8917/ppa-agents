"""Shared web helpers: templates and view-model builders used by several routes."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi.templating import Jinja2Templates

from ppa import config
from ppa.agents.registry import all_agents
from ppa.orchestrator import runner
from ppa.orchestrator.graph import build_graph, topo_order
from ppa.state.models import DealState

APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))

STATUS_LABEL = {
    "not_run": "Not run", "queued": "Queued", "running": "Running", "done": "Done",
    "blocked": "Blocked", "error": "Error", "not_built": "Planned",
}
CLASS_LABEL = {
    "pnl": "P&L", "bs": "Balance sheet", "cashflow": "Cash flow", "projections": "Projections",
    "customer_list": "Customer list", "fixed_asset_register": "Fixed asset register",
    "notes": "Notes", "other": "Other",
}
templates.env.globals.update(STATUS_LABEL=STATUS_LABEL, CLASS_LABEL=CLASS_LABEL)
templates.env.filters["q"] = lambda s: quote(str(s), safe="")


def agent_board(state: DealState) -> list[dict]:
    agents = all_agents()
    by_name = {a.name: a for a in agents}
    deps = build_graph(agents)
    rows = []
    for name in topo_order(agents):
        a = by_name[name]
        st = state.agents.get(name)
        status = st.status if st else ("not_run" if a.built else "not_built")
        rows.append({
            "name": name, "title": a.title, "phase": a.phase, "built": a.built,
            "description": a.description, "needs": sorted(deps[name]),
            "status": status, "last_run": st.last_run if st else None,
            "notes": st.notes if st else [], "error": st.error if st else None,
            "open_questions": sum(1 for q in state.questions if q.agent == name and not q.answer),
        })
    return rows


def fsa_line_items() -> list[dict]:
    return config.load_yaml("fsa_line_items").get("line_items", [])


def workspace_context(state: DealState) -> dict:
    open_q = [q for q in state.questions if not q.answer]
    return {
        "state": state, "deal": state.deal, "running": runner.is_running(state.deal.id),
        "board": agent_board(state),
        "open_questions": sorted(open_q, key=lambda q: (not q.blocking, q.agent)),
        "answered_questions": [q for q in state.questions if q.answer],
        "line_items": fsa_line_items(),
    }
