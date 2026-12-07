"""Dependency graph derived from each agent's reads/writes (CLAUDE.md section 6).

Agent B depends on agent A when one of B's read paths overlaps one of A's write paths
(equal, or one is a dotted prefix of the other). `files` is written by uploads, not agents.
"""
from __future__ import annotations

from graphlib import TopologicalSorter

from ppa.agents.base import Agent


def paths_overlap(a: str, b: str) -> bool:
    return a == b or a.startswith(b + ".") or b.startswith(a + ".")


def build_graph(agents: list[Agent]) -> dict[str, set[str]]:
    """Return {agent: set(upstream agents)}."""
    deps: dict[str, set[str]] = {a.name: set() for a in agents}
    for consumer in agents:
        for producer in agents:
            if producer is consumer:
                continue
            if any(paths_overlap(r, w) for r in consumer.reads for w in producer.writes):
                deps[consumer.name].add(producer.name)
    return deps


def topo_order(agents: list[Agent]) -> list[str]:
    """Topological order, stable with respect to the registry order for ties."""
    deps = build_graph(agents)
    rank = {a.name: i for i, a in enumerate(agents)}
    ts = TopologicalSorter(deps)
    ts.prepare()
    order: list[str] = []
    while ts.is_active():
        ready = sorted(ts.get_ready(), key=rank.__getitem__)
        order.extend(ready)
        ts.done(*ready)
    return order


def downstream(agents: list[Agent], roots: set[str]) -> set[str]:
    """All agents reachable from `roots` (inclusive)."""
    deps = build_graph(agents)
    children: dict[str, set[str]] = {n: set() for n in deps}
    for n, ups in deps.items():
        for u in ups:
            children[u].add(n)
    seen, stack = set(), list(roots)
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        stack.extend(children.get(n, ()))
    return seen


def readers_of(agents: list[Agent], changed_paths: list[str]) -> set[str]:
    return {a.name for a in agents
            if any(paths_overlap(r, c) for r in a.reads for c in changed_paths)}
