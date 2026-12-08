"""Data Entry agent (CLAUDE.md 8.1): client financials in any layout -> GT FSA P&L and BS.

Pipeline (deterministic first, model only for leftovers):
  1. tables   find line-item tables in every client file (xlsx/xls/csv/PDF)       ppa.intake.tables
  2. units    detect per table; unknown unit -> blocking question                  ppa.intake.units
  3. map      analyst override > answered question > client memory > synonym > fuzzy > model
  4. normalise convert to the deal's base unit, flip signs to GT's convention (expenses positive)
  5. merge    add many-to-one rows; actuals beat projections for the same year
  6. reconcile client arithmetic, rebuilt subtotals vs client totals, BS balance, period gaps
  7. ask      every low-confidence or unmapped material row, failed check and unknown unit
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from ppa.agents.base import Agent, AgentResult, RunContext
from ppa.agents.data_entry.schema import MappingBatch
from ppa.intake.classifier import SUPPORTING_TYPES
from ppa.intake import fsa, mapper, reconcile, units
from ppa.intake.tables import SourceRow, SourceTable, tables_from_file
from ppa.state.models import (DealState, Financials, MappingDecision, Question, SourceRef, Val)

PROMPT = Path(__file__).with_name("prompt.md")
UNIT_OPTIONS = [("INR", "₹ (absolute rupees)"), ("INR_thousand", "₹ thousand"), ("INR_lakh", "₹ lakh"),
                ("INR_crore", "₹ crore"), ("INR_mn", "₹ million"), ("USD_mn", "USD million")]
CONF_RANK = {"high": 2, "medium": 1, "low": 0}


def _qid(*parts: str) -> str:
    return "data_entry:" + ":".join(re.sub(r"\s+", "_", p) for p in parts)


def _map_qid(label: str, statement: str | None) -> str:
    """One mapping question per (statement, label): the answer applies wherever the label appears."""
    return _qid("map", statement or "any", mapper.normalise_label(label))


def _qualified(row: SourceRow) -> str | None:
    """'Borrowings' under a 'Non-current liabilities' heading -> 'long term borrowings'."""
    h = (row.heading or "").lower()
    if re.search(r"non[\s-]?current|long[\s-]?term", h):
        return f"long term {row.label}"
    if re.search(r"\bcurrent\b|short[\s-]?term", h):
        return f"short term {row.label}"
    return None


def _option_id(answer: str) -> str | None:
    m = re.search(r"\[([A-Za-z0-9_]+)\]\s*$", answer.strip())
    return m.group(1) if m else None


class DataEntryAgent(Agent):
    name = "data_entry"
    title = "Data entry"
    phase = 1
    reads = ["files", "deal.base_unit"]
    writes = ["financials", "mapping_log", "supporting"]
    description = "Client financials (any layout) → GT FSA P&L and FSA BS, reconciled, with questions."

    def precheck(self, state: DealState) -> str | None:
        if not any(f.role == "client_data" and f.kind in ("excel", "csv", "pdf") for f in state.files):
            return "Upload at least one client financials file (Excel, CSV or PDF)."
        return None

    # ------------------------------------------------------------------ run
    def run(self, state: DealState, ctx: RunContext) -> AgentResult:
        base_unit = state.deal.base_unit or "INR_mn"
        answers = {q.id: q.answer for q in state.questions if q.answer}
        questions: list[Question] = []
        notes: list[str] = []

        # 1. tables
        tables: list[SourceTable] = []
        for f in state.files:
            if f.role != "client_data" or f.kind not in ("excel", "csv", "pdf"):
                continue
            overrides = {s.name: s.classification for s in f.sheets if s.classification_overridden}
            overrides.update({s.name: "ignore" for s in f.sheets
                              if answers.get(_qid("classify", f.name, s.name), "").startswith("No")})
            try:
                found, file_notes = tables_from_file(ctx.upload_dir / f.name, f.original_name, overrides)
            except Exception as exc:  # one unreadable file must not sink the run
                notes.append(f"Could not read {f.original_name}: {type(exc).__name__}: {exc}")
                continue
            notes.extend(file_notes)
            tables.extend(found)
        tables = [t for t in tables if t.classification in ("pnl", "bs", "projections", "other", "cashflow")]
        fin_tables = [t for t in tables if t.classification != "cashflow"]
        supporting = self._supporting(state)
        if not fin_tables:
            questions.append(Question(id=_qid("no_tables"), agent=self.name, field_path="financials",
                                      blocking=True, text="No financial tables with year columns were found in "
                                      "the uploaded files. Which file holds the P&L and balance sheet?"))
            return AgentResult(updates={"supporting": supporting}, questions=questions, notes=notes)
        ctx.log(f"found {len(fin_tables)} table(s): " + "; ".join(t.where for t in fin_tables))

        # 2. units
        table_units: dict[str, str | None] = {}
        for t in fin_tables:
            qid = _qid("unit", t.where)
            ans = answers.get(qid)
            unit = _option_id(ans) if ans else t.unit
            if unit is None:
                questions.append(Question(
                    id=qid, agent=self.name, field_path=f"financials.unit.{t.where}", blocking=True,
                    text=f"What unit are the figures in {t.where} in? No unit caption was found.",
                    options=[f"{lab} [{code}]" for code, lab in UNIT_OPTIONS]))
            table_units[t.where] = unit

        # 3. map
        decisions, row_map = self._map(state, ctx, fin_tables, answers, notes)

        # 4–5. normalise + merge
        hist: dict[str, dict[str, Val[float]]] = {}
        proj: dict[str, dict[str, Val[float]]] = {}
        raw_inputs: dict[str, dict[str, list[tuple[float, SourceRef, str, SourceRow]]]] = defaultdict(lambda: defaultdict(list))
        source_totals: dict[str, dict[str, tuple[float, str]]] = defaultdict(dict)
        fallback: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
        table_summaries = []
        checks = []
        for t in fin_tables:
            unit = table_units[t.where]
            table_summaries.append({"where": t.where, "classification": t.classification, "orientation": t.orientation,
                                    "unit": unit, "unit_evidence": t.unit_evidence, "periods": t.periods,
                                    "rows": len(t.rows)})
            checks += reconcile.source_arithmetic(t, abs_tol=0.5)
            if unit is None:
                continue
            flip = self._sign_flips(t, row_map)
            for row in t.rows:
                dec = row_map.get(row.key)
                if not dec or not dec.fsa_id or dec.fsa_id in (mapper.IGNORE, "unmapped"):
                    continue
                li = fsa.by_id().get(dec.fsa_id)
                if li is None:
                    continue
                for period, v in row.values.items():
                    try:
                        val = units.convert(v, unit, base_unit)
                    except ValueError:
                        continue
                    if li.is_subtotal:
                        source_totals[li.id].setdefault(period, (abs(val) if li.statement == "bs" else val,
                                                                 f"{t.where} {row.cells.get(period, '')}"))
                        if li.fallback_input:   # used only if the file has no detail lines for it
                            fval = -val if (fsa.is_expense(li.id) and flip.get("_expenses")) else val
                            ref = SourceRef(file=t.file, sheet=t.sheet, page=t.page, cell=row.cells.get(period),
                                            quote=f"{row.label}: {v:,.2f} {units.LABELS.get(unit, unit)}"[:200])
                            fallback[li.id][period].append((fval, ref, dec.confidence, row))
                        continue
                    if flip.get(li.section) or (fsa.is_expense(li.id) and flip.get("_expenses")):
                        val = -val
                    ref = SourceRef(file=t.file, sheet=t.sheet, page=t.page, cell=row.cells.get(period),
                                    quote=f"{row.label}: {v:,.2f} {units.LABELS.get(unit, unit)}"[:200])
                    raw_inputs[li.id][period].append((val, ref, dec.confidence, row))

        # A total with no detail lines in any file (e.g. projections give one "Tax" line) is carried as its
        # main input line, so the statement still adds up; the reasoning says so.
        pushed: set[tuple[str, str]] = set()
        for sid, per in fallback.items():
            li = fsa.by_id()[sid]
            for period, entries in per.items():
                if not any(period in raw_inputs.get(ref, {}) for _, ref in li.formula):
                    raw_inputs[li.fallback_input][period].extend(entries)
                    pushed.add((li.fallback_input, period))

        conflicts = []
        for fid, per in raw_inputs.items():
            for period, entries in per.items():
                by_table: dict[str, list] = defaultdict(list)
                for e in entries:
                    by_table[e[1].file + "|" + str(e[1].sheet or e[1].page)].append(e)
                groups = list(by_table.values())
                chosen = groups[0]
                if len(groups) > 1:
                    totals = [sum(e[0] for e in g) for g in groups]
                    if not all(reconcile.close(totals[0], x) for x in totals[1:]):
                        conflicts.append((fid, period, groups, totals))
                total = sum(e[0] for e in chosen)
                conf = min((e[2] for e in chosen), key=lambda c: CONF_RANK[c])
                labels = [e[3].label for e in chosen]
                target = hist if period.endswith("A") else proj
                target.setdefault(fid, {})[period] = Val[float](
                    value=round(total, 6), unit=base_unit, period=period, sources=[e[1] for e in chosen],
                    confidence=conf, status="filled", set_by=self.name,
                    reasoning=("Sum of: " + " + ".join(labels)) if len(labels) > 1 else
                    (f"Only a total was given ('{labels[0]}'); carried as {fsa.by_id()[fid].label}."
                     if (fid, period) in pushed else None))

        periods_a = sorted({p for v in hist.values() for p in v})
        periods_e = sorted({p for v in proj.values() for p in v})
        dropped = [p for p in periods_e if p[:-1] + "A" in periods_a]
        if dropped:
            for v in proj.values():
                for p in dropped:
                    v.pop(p[:-1] + "E", None)
            periods_e = [p for p in periods_e if p not in dropped]
            notes.append(f"Projection columns for {', '.join(dropped)} ignored: actuals exist for those years.")

        for fid, period, groups, totals in conflicts:
            if period in dropped:
                continue
            where = [g[0][1].file + (f" › {g[0][1].sheet}" if g[0][1].sheet else "") for g in groups]
            questions.append(Question(
                id=_qid("conflict", fid, period), agent=self.name, field_path=f"financials.{fid}.{period}",
                text=(f"{fsa.by_id()[fid].label} {period} differs between files: "
                      + "; ".join(f"{w} = {t:,.2f}" for w, t in zip(where, totals))
                      + f". Using {where[0]}. Which is correct?"),
                options=[f"{w}" for w in where]))

        # 6. reconcile
        flat = {fid: {p: v.value for p, v in per.items()} for fid, per in hist.items()}
        for fid, per in proj.items():
            flat.setdefault(fid, {}).update({p: v.value for p, v in per.items()})
        checks += reconcile.subtotal_checks(flat, source_totals, periods_a + periods_e)
        checks += reconcile.period_checks(periods_a, periods_e)
        questions += self._check_questions(checks)

        # 7. mapping questions (low confidence, or unmapped and material)
        questions += self._mapping_questions(decisions, fin_tables, flat, base_unit, table_units)

        n_rows = sum(len(t.rows) for t in fin_tables)
        good = sum(1 for d in decisions if d.confidence in ("high", "medium") and d.fsa_id and (
            d.fsa_id != "unmapped" or reconcile.TOTAL_LABEL.match(d.source_label)))
        notes.insert(0, f"Read {len(fin_tables)} table(s), {n_rows} rows: {good} mapped with high/medium "
                        f"confidence ({good / max(n_rows, 1):.0%}).")
        if periods_a or periods_e:
            notes.insert(1, f"Periods: actuals {', '.join(periods_a) or '—'}; projections {', '.join(periods_e) or '—'}"
                            f" — values in {units.LABELS.get(base_unit, base_unit)}.")
        n_fail = sum(1 for c in checks if c.status == "fail")
        notes.insert(2, f"Checks: {sum(1 for c in checks if c.status == 'pass')} passed, {n_fail} failed.")

        fin = Financials(historicals=hist, projections=proj, periods_actual=periods_a, periods_estimate=periods_e,
                         unit=base_unit, checks=checks, tables=table_summaries)
        found = {k: len(v) for k, v in supporting.items() if k in SUPPORTING_TYPES and v}
        if found:
            notes.append("Supporting schedules found: " + ", ".join(
                f"{k.replace('_', ' ')} ({n})" for k, n in found.items()) + ".")
        return AgentResult(updates={"financials": fin, "mapping_log": decisions, "supporting": supporting},
                           questions=questions, notes=notes)

    # ------------------------------------------------------------------ supporting schedules
    @staticmethod
    def _supporting(state: DealState) -> dict:
        """Inventory of non-financial client sheets that downstream agents parse: customer list
        (Identification, MPEEM attrition), order book (Identification, MPEEM backlog), headcount
        (MPEEM assembled workforce) and fixed asset register (Fair value, MPEEM CAC). Only where each
        one is; no values are read here."""
        inv: dict = {k: [] for k in SUPPORTING_TYPES}
        for f in state.files:
            if f.role != "client_data":
                continue
            for sh in f.sheets:
                if sh.classification in SUPPORTING_TYPES:
                    inv[sh.classification].append({
                        "file": f.original_name, "stored_as": f.name, "sheet": sh.name,
                        "used_range": sh.used_range, "periods": sh.periods, "unit_hint": sh.unit_hint,
                        "confidence": sh.classification_confidence,
                        "set_by": "user" if sh.classification_overridden else "data_entry"})
        inv["missing"] = [k for k in SUPPORTING_TYPES if not inv[k]]
        return inv

    # ------------------------------------------------------------------ mapping
    def _map(self, state, ctx, tables, answers, notes):
        memory = mapper.load_client_memory(state.deal.client)
        user_overrides = {m.id: m for m in state.mapping_log if m.method == "user"}
        self._label_keys: dict[str, str] = {}
        learned: dict[str, str] = {}
        decisions: list[MappingDecision] = []
        row_map: dict[str, MappingDecision] = {}
        for t in tables:
            hint = t.classification if t.classification in ("pnl", "bs") else None
            pending: list[SourceRow] = []
            counts: dict[str, int] = defaultdict(int)
            for r in t.rows:
                counts[mapper.normalise_label(r.label)] += 1
            for row in t.rows:
                # The same label twice in one table ("Borrowings" under non-current and current
                # liabilities) is decided by its heading, never by the bare label.
                dup = counts[mapper.normalise_label(row.label)] > 1
                label_key = _qualified(row) if dup else row.label
                if row.key in user_overrides:
                    d = user_overrides[row.key]
                    row_map[row.key] = d
                    decisions.append(d)
                    continue
                self._label_keys[row.key] = label_key or row.label
                ans = answers.get(_map_qid(label_key or row.label, hint))
                if ans:
                    fid = _option_id(ans) or ("ignore" if ans.lower().startswith("ignore") else None)
                    if fid:
                        learned[mapper.normalise_label(label_key)] = fid
                        d = self._decision(row, t, fid, "user", "high", "Answered by analyst.", hint)
                        d.status = "overridden"
                        row_map[row.key] = d
                        decisions.append(d)
                        continue
                m = mapper.deterministic_match(label_key, hint, memory) if label_key else None
                if m and dup:
                    m.reasoning = f"'{row.label}' under '{row.heading}': {m.reasoning}"
                if m is None and reconcile.TOTAL_LABEL.match(row.label):
                    m = mapper.Match("unmapped", "none", "medium",
                                     "Client total with no identical FSA subtotal: used only to check the "
                                     "client's arithmetic, never as an input.")
                if m:
                    d = self._decision(row, t, m.fsa_id, m.method, m.confidence, m.reasoning, hint)
                    row_map[row.key] = d
                    decisions.append(d)
                else:
                    pending.append(row)
            if pending:
                for row, (fid, conf, why, method) in zip(pending, self._llm_map(ctx, t, pending, notes, state)):
                    d = self._decision(row, t, fid, method, conf, why, hint)
                    row_map[row.key] = d
                    decisions.append(d)
        mapper.save_client_memory(state.deal.client, learned)
        return decisions, row_map

    def _decision(self, row: SourceRow, t: SourceTable, fid, method, conf, why, hint) -> MappingDecision:
        li = fsa.by_id().get(fid or "")
        first = next(iter(row.values.items()), None)
        return MappingDecision(
            id=row.key, source=SourceRef(file=t.file, sheet=t.sheet, page=t.page,
                                         cell=row.key.rsplit("|", 1)[-1] if t.sheet else None),
            source_label=row.label, fsa_id=fid, method=method, confidence=conf, reasoning=why,
            statement=(li.statement if li else hint), is_subtotal=bool(li and li.is_subtotal),
            sample=(f"{first[0]}: {first[1]:,.2f}" if first else None))

    def _llm_map(self, ctx, t: SourceTable, rows: list[SourceRow], notes: list[str], state):
        from ppa.llm.provider import LLMError, LLMRequest, PolicyDenied
        allowed = [li for li in fsa.catalog()
                   if t.classification not in ("pnl", "bs") or li.statement == t.classification]
        canon = "\n".join(f"{li.id} | {li.label} | {li.statement} | {li.section}" + (" | subtotal" if li.is_subtotal else "")
                          for li in allowed)
        lines = []
        for i, r in enumerate(rows, 1):
            vals = ", ".join(f"{p}={v:,.1f}" for p, v in list(r.values.items())[:3])
            lines.append(f"#{i} | {r.label} | heading: {r.heading or '—'} | before: {r.prev_label or '—'} | "
                         f"after: {r.next_label or '—'} | {vals}")
        content = (f"Table: {t.where} (looks like: {t.classification}; periods {', '.join(t.periods)})\n\n"
                   f"Canonical list:\n{canon}\n\nSource rows to map:\n" + "\n".join(lines))
        fallback = [("unmapped" if not re.match(r"^\s*(total|profit|loss)", r.label, re.I) else "unmapped",
                     "low", "Not matched by synonyms; model unavailable.", "none") for r in rows]
        if ctx.llm is None:
            return fallback
        try:
            res = ctx.llm.complete(LLMRequest(
                agent=self.name, purpose=f"map {len(rows)} rows · {t.where}", role="mapping",
                system_prompt_file=PROMPT, user_content=content, schema=MappingBatch,
                cwd=ctx.llm_dir(self.name, re.sub(r"[^A-Za-z0-9]+", "_", t.where)[:60])))
        except PolicyDenied as exc:
            notes.append(f"Model call blocked by policy for {t.where}: {exc}. Rows left for the analyst.")
            return fallback
        except LLMError as exc:
            notes.append(f"Model unavailable for {t.where} ({exc}). Rows left for the analyst.")
            return fallback
        valid = {li.id for li in allowed}
        by_row = {m.row: m for m in res.data.mappings}
        out = []
        for i, _ in enumerate(rows, 1):
            m = by_row.get(i)
            if m is None:
                out.append(("unmapped", "low", "Model returned no mapping for this row.", "llm"))
            elif m.fsa_id in valid or m.fsa_id in ("unmapped", mapper.IGNORE):
                out.append((m.fsa_id, m.confidence, m.reasoning, "llm"))
            else:
                out.append(("unmapped", "low", f"Model suggested unknown id '{m.fsa_id}'.", "llm"))
        return out

    @staticmethod
    def _sign_flips(t: SourceTable, row_map: dict[str, MappingDecision]) -> dict[str, bool]:
        """GT stores expenses and liabilities as positive magnitudes. If most of a table's expense
        (or liability) rows are negative, the client shows them negative: flip that group."""
        votes: dict[str, list[float]] = defaultdict(list)
        for row in t.rows:
            d = row_map.get(row.key)
            li = fsa.by_id().get(d.fsa_id) if d and d.fsa_id else None
            if not li or li.is_subtotal or li.id == "changes_in_inventories":
                continue
            v = next(iter(row.values.values()), None)
            if v is None or v == 0:
                continue
            if fsa.is_expense(li.id):
                votes["_expenses"].append(v)
            elif li.section in fsa.LIABILITY_SECTIONS:
                votes[li.section].append(v)
        flips = {}
        for group, vs in votes.items():
            if len(vs) >= 2 and sum(1 for v in vs if v < 0) > len(vs) / 2:
                flips[group] = True
        if flips.get("_expenses") is None:
            flips.pop("_expenses", None)
        return flips

    def _check_questions(self, checks) -> list[Question]:
        """One question per problem, not per period; skip subtotals whose difference is fully
        explained by a failing subtotal inside them (PAT fails only because PBT fails)."""
        out: list[Question] = []
        fails = [c for c in checks if c.status == "fail"]
        ack = ["Noted: the client's total is a typo, use the line items",
               "Investigate: I will upload corrected figures"]
        # client arithmetic, grouped by source row
        by_row: dict[str, list] = defaultdict(list)
        for c in fails:
            if c.id.startswith("src:"):
                by_row[c.id.rsplit(":", 1)[0]].append(c)
        for key, cs in by_row.items():
            head = cs[0].message.split(" for ")[0]
            detail = "; ".join(f"{c.period}: shown {reconcile.fmt(c.actual)} vs lines {reconcile.fmt(c.expected)} "
                               f"(diff {reconcile.fmt(c.diff)})" for c in cs)
            out.append(Question(id=_qid("check", key), agent=self.name, field_path="financials.checks",
                                text=f"{head} does not add up. {detail}, in source units. The line items are "
                                     "used and the client's total is ignored. Please confirm.", options=ack))
        # rebuilt subtotals vs client totals, grouped by subtotal
        by_sub: dict[str, dict[str, float]] = defaultdict(dict)
        msgs: dict[str, list] = defaultdict(list)
        for c in fails:
            if c.id.startswith("sub:"):
                sid = c.id.split(":")[1]
                by_sub[sid][c.period] = c.diff or 0.0
                msgs[sid].append(c)

        def parts(sid: str) -> set[str]:
            li = fsa.by_id().get(sid)
            found: set[str] = set()
            for _, t in (li.formula if li else ()):
                if fsa.by_id()[t].is_subtotal:
                    found |= {t} | parts(t)
            return found

        for sid, diffs in by_sub.items():
            explained = any(inner in by_sub and all(reconcile.close(by_sub[inner].get(p, 0.0), d) for p, d in diffs.items())
                            for inner in parts(sid))
            if explained:
                continue
            cs = msgs[sid]
            detail = "; ".join(f"{c.period}: ours {reconcile.fmt(c.actual)} vs client {reconcile.fmt(c.expected)}"
                               for c in cs)
            out.append(Question(
                id=_qid("check", "sub", sid), agent=self.name, field_path=f"financials.checks.{sid}",
                text=(f"{fsa.by_id()[sid].label} rebuilt from the mapped lines does not match the client's own "
                      f"total ({detail}). A line is probably unmapped, mapped to the wrong FSA line or mis-signed: "
                      "check the open mapping questions first."),
                options=["Re-check after I fix the mappings", "Accept the difference (explain in the notes)"]))
        bal = [c for c in fails if c.id.startswith("bal:")]
        if bal:
            detail = "; ".join(f"{c.period}: assets {reconcile.fmt(c.actual)} vs equity + liabilities "
                               f"{reconcile.fmt(c.expected)}" for c in bal)
            out.append(Question(
                id=_qid("check", "balance"), agent=self.name, field_path="financials.checks.balance", blocking=True,
                text=f"The FSA balance sheet does not balance ({detail}). Resolve the mapping questions, "
                     "then re-run.",
                options=["Re-run after fixing mappings", "Accept as is (I will explain the difference)"]))
        return out

    def _mapping_questions(self, decisions, tables, flat, base_unit, table_units) -> list[Question]:
        out = []
        mat = float(reconcile.settings().get("materiality_pct", 0.005))
        unit_of = {t.where: table_units.get(t.where) for t in tables}
        where_of = {r.key: t for t in tables for r in t.rows}
        rows_of = {r.key: r for t in tables for r in t.rows}
        for d in decisions:
            if d.method == "user":
                continue
            row, t = rows_of.get(d.id), where_of.get(d.id)
            if row is None:
                continue
            is_total_row = bool(re.match(r"^\s*(total|sub[\s-]?total|profit|loss|net profit|ebitda|pbt|pat)\b",
                                         d.source_label, re.I))
            unmapped = d.fsa_id in (None, "unmapped")
            if d.fsa_id == mapper.IGNORE or (unmapped and is_total_row):
                continue
            material = False
            if unmapped and unit_of.get(t.where):
                stmt = d.statement or ("bs" if t.classification == "bs" else "pnl")
                for p, v in row.values.items():
                    base = units.convert(abs(v), unit_of[t.where], base_unit)
                    ref = (flat.get("revenue_from_operations", {}).get(p) if stmt == "pnl"
                           else fsa.compute_subtotals({k: x[p] for k, x in flat.items() if p in x}).get("total_assets"))
                    if ref and base >= mat * abs(ref):
                        material = True
                        break
            if not (d.confidence == "low" or (unmapped and material)):
                continue
            stmt = d.statement if d.statement in ("pnl", "bs") else None
            cands = [li for li in fsa.items(stmt, inputs_only=True)]
            if d.fsa_id and d.fsa_id in fsa.by_id():
                cands.sort(key=lambda li: li.id != d.fsa_id)
            sug = fsa.by_id().get(d.fsa_id or "")
            text = (f"'{d.source_label}' ({t.where}{', ' + d.sample if d.sample else ''}): "
                    + (f"suggested {sug.label} — {d.reasoning}" if sug else f"not mapped — {d.reasoning}")
                    + " Which FSA line is it?")
            hint = t.classification if t.classification in ("pnl", "bs") else None
            qid = _map_qid(self._label_keys.get(d.id, d.source_label), hint)
            if any(q.id == qid for q in out):
                continue
            out.append(Question(id=qid, agent=self.name, field_path="mapping_log." + d.id,
                                text=text, blocking=False,
                                options=[f"{li.label} [{li.id}]" for li in cands] + ["Ignore this line [ignore]"]))
        return out
