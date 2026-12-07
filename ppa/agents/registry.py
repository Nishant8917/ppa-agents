"""The agents. Order here is display order only; run order comes from the dependency graph in
ppa/orchestrator/graph.py, derived from reads/writes.

Responsibilities, inputs, outputs and checks live in ppa/agents/specs.py. Built agents declare their own
reads/writes (tests/test_specs.py asserts they match the spec); planned agents take them from the spec.
"""
from __future__ import annotations

from ppa.agents.base import Agent, PlannedAgent
from ppa.agents.data_entry.agent import DataEntryAgent
from ppa.agents.spa_reader.agent import SpaReaderAgent
from ppa.agents.specs import SPECS, AgentSpec

BUILT: dict[str, type[Agent]] = {"data_entry": DataEntryAgent, "spa_reader": SpaReaderAgent}


def _planned(spec: AgentSpec) -> Agent:
    cls = type(f"{spec.name.title().replace('_', '')}Agent", (PlannedAgent,), {
        "name": spec.name, "title": spec.title, "phase": spec.phase, "reads": list(spec.reads),
        "writes": list(spec.writes), "required": list(spec.required), "description": spec.purpose,
    })
    return cls()


def all_agents() -> list[Agent]:
    out: list[Agent] = []
    for spec in SPECS:
        agent = BUILT[spec.name]() if spec.name in BUILT else _planned(spec)
        agent.spec = spec
        agent.title = spec.title
        out.append(agent)
    return out


def agents_by_name() -> dict[str, Agent]:
    return {a.name: a for a in all_agents()}
