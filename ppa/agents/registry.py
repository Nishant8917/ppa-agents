"""The ten agents (CLAUDE.md section 8). Order here is display order only; run order comes from
the dependency graph in ppa/orchestrator/graph.py, derived from reads/writes."""
from __future__ import annotations

from ppa.agents.base import Agent, PlannedAgent
from ppa.agents.data_entry.agent import DataEntryAgent
from ppa.agents.spa_reader.agent import SpaReaderAgent


def _planned(name: str, title: str, phase: int, reads: list[str], writes: list[str], desc: str) -> Agent:
    cls = type(f"{name.title().replace('_', '')}Agent", (PlannedAgent,), {
        "name": name, "title": title, "phase": phase, "reads": reads, "writes": writes,
        "description": desc,
    })
    return cls()


def all_agents() -> list[Agent]:
    return [
        DataEntryAgent(),
        SpaReaderAgent(),
        _planned("identification", "Identification", 1,
                 ["financials", "consideration", "files"], ["identification"],
                 "Proposes which intangibles exist and the valuation method for each."),
        _planned("comparables", "Comparables", 2, ["files"], ["comparables"],
                 "Builds the peer set from an uploaded Capital IQ export; unlevers betas in Python."),
        _planned("wacc", "WACC", 2, ["comparables"], ["wacc"],
                 "Assembles cost of equity and debt inputs; the template computes WACC."),
        _planned("fair_value", "Fair value", 2, ["financials", "files"], ["fair_value"],
                 "Suggests fair-value step-ups for tangible assets and liabilities."),
        _planned("dcf", "DCF / BEV", 2, ["financials", "wacc"], ["dcf"],
                 "Writes projection drivers; reads back BEV and IRR after recalculation."),
        _planned("mpeem", "MPEEM intangibles", 3, ["identification", "wacc", "dcf", "financials"],
                 ["intangibles.mpeem"], "Customer relationships and order backlog inputs."),
        _planned("rfr", "Relief-from-royalty", 3, ["identification", "wacc", "dcf"],
                 ["intangibles.rfr"], "Trade name / technology inputs."),
        _planned("assembly", "Assembly & checks", 3,
                 ["consideration", "fair_value", "intangibles", "dcf", "wacc"], ["assembly"],
                 "Reads back all values; goodwill, DTL, WARA and allocation checks."),
    ]


def agents_by_name() -> dict[str, Agent]:
    return {a.name: a for a in all_agents()}
