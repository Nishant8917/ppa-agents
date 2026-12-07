import pytest

from ppa.agents.base import Agent, AgentResult
from ppa.agents.registry import all_agents
from ppa.orchestrator import runner
from ppa.orchestrator.graph import build_graph, downstream, topo_order
from ppa.state import store
from ppa.state.models import DealMeta, FileRecord, Question, SheetProfile, Val


def _deal(**files):
    s = store.create_deal(DealMeta(id="t-deal", name="T"))
    return s


def test_registry_graph_matches_spec():
    deps = build_graph(all_agents())
    assert deps["data_entry"] == set() and deps["spa_reader"] == set()
    assert {"data_entry", "spa_reader"} <= deps["identification"]
    assert deps["wacc"] == {"comparables"}
    assert {"wacc", "data_entry"} <= deps["dcf"]
    assert {"identification", "wacc", "dcf"} <= deps["mpeem"]
    assert {"fair_value", "mpeem", "rfr", "dcf", "spa_reader"} <= deps["assembly"]
    order = topo_order(all_agents())
    assert order.index("comparables") < order.index("wacc") < order.index("dcf") < order.index("mpeem")
    assert order[-1] == "assembly"


def test_downstream_of_data_entry():
    d = downstream(all_agents(), {"data_entry"})
    assert {"data_entry", "identification", "fair_value", "dcf", "mpeem", "rfr", "assembly"} == d


def test_planned_agents_blocked_and_precheck():
    _deal()
    state = runner.run_all("t-deal")
    assert state.agents["data_entry"].status == "blocked"          # no files yet
    assert "Upload" in state.agents["data_entry"].notes[0]
    assert state.agents["assembly"].status == "not_built"


def test_data_entry_stub_raises_questions():
    _deal()
    with store.edit("t-deal") as s:
        s.files.append(FileRecord(name="a.xlsx", original_name="a.xlsx", kind="excel", size_bytes=1,
                                  sheets=[SheetProfile(name="P&L", classification="pnl",
                                                       classification_confidence="high")]))
    state = runner.run_agent("t-deal", "data_entry")
    ids = {q.id for q in state.questions}
    assert "data_entry:missing:bs" in ids and "data_entry:unit" in ids
    assert state.agents["data_entry"].status == "blocked"            # blocking questions open

    # Answering both blocking questions unblocks it on re-run.
    for qid in ("data_entry:missing:bs", "data_entry:unit"):
        runner.answer_question("t-deal", qid, "x")
    state = runner.run_agent("t-deal", "data_entry")
    assert state.agents["data_entry"].status == "done"


class _Rogue(Agent):
    name, writes, reads = "rogue", ["dcf"], []

    def run(self, state, ctx):
        return AgentResult(updates={"wacc.rate": 0.1})


class _Writer(Agent):
    name, writes, reads = "writer", ["financials"], []

    def run(self, state, ctx):
        return AgentResult(updates={"financials.historicals": {
            "revenue": {"FY24A": Val[float](value=999.0, set_by="writer", status="filled"),
                        "FY23A": Val[float](value=1.0, set_by="writer", status="filled")}}})


def test_write_outside_declared_paths_is_rejected():
    _deal()
    state = runner.run_all("t-deal", agents=[_Rogue()])
    assert state.agents["rogue"].status == "error"
    assert "may not write" in state.agents["rogue"].error


def test_analyst_override_survives_rerun():
    _deal()
    with store.edit("t-deal") as s:
        s.financials.historicals = {"revenue": {"FY24A": Val[float](value=100.0, set_by="user:a",
                                                                    status="overridden")}}
    state = runner.run_all("t-deal", agents=[_Writer()])
    assert state.financials.historicals["revenue"]["FY24A"].value == 100.0
    assert state.financials.historicals["revenue"]["FY23A"].value == 1.0


def test_state_snapshots_per_run():
    _deal()
    state = runner.run_all("t-deal", agents=[_Writer()])
    runs = [p for p in store.deal_dir("t-deal").iterdir() if p.is_dir()]
    assert runs and (runs[0] / "state.json").exists()
    assert (store.deal_dir("t-deal") / "events.jsonl").read_text().count("run_start") == 1
