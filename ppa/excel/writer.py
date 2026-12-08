"""Write the deal state into an FSA workbook (CLAUDE.md section 9).

Template choice, first match wins:
  1. a file the analyst uploaded and tagged "GT template"
  2. `template:` in template_map.yaml (config/ with the local/ overlay)
  3. a generated GT-style FSA P&L / FSA BS with live subtotal formulas (demo / no template yet)

Rules: GT's template is the authority. Only input cells are written: rows are found by label
(template_map `row_labels` override > catalog label > synonyms), columns by period header. A
target cell holding a formula is never overwritten (recorded as skipped instead). Every written
cell gets a comment naming its source; a gap inside a line's history gets the placeholder style.
Extra sheets (Checks, Mapping, Questions, Consideration) are appended; nothing in the template is
renamed, moved or deleted.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ppa import config
from ppa.intake import fsa, mapper, units
from ppa.intake.periods import parse_period
from ppa.state.models import DealState

NUM_FMT = '#,##0.0;(#,##0.0);"-"'
HEAD_FILL = PatternFill("solid", fgColor="4F2D7F")
HEAD_FONT = Font(bold=True, color="FFFFFF")
SHEET_NAMES = {"pnl": "FSA-PL", "bs": "FSA -BS"}     # GT's sheet names
BAND_FILL = PatternFill("solid", fgColor="000000")      # GT's black header band


@dataclass
class WriteReport:
    template: str
    written: int = 0
    placeholders: list[str] = field(default_factory=list)
    skipped_formula: list[str] = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)      # fsa ids with values but no template row

    def summary(self) -> str:
        s = f"Wrote {self.written} input cells into {self.template}"
        if self.placeholders:
            s += f"; {len(self.placeholders)} placeholder(s)"
        if self.skipped_formula:
            s += f"; skipped {len(self.skipped_formula)} formula cell(s)"
        if self.unplaced:
            s += f"; no template row for: {', '.join(self.unplaced)}"
        return s + "."


def is_formula(cell) -> bool:
    return cell.data_type == "f" or (isinstance(cell.value, str) and cell.value.startswith("="))


# ----------------------------------------------------------------------------- template discovery
def template_map() -> dict:
    return config.load_yaml("template_map")


def _resolve_template(state: DealState, upload_dir: Path) -> Path | None:
    for f in state.files:
        if f.role == "template" and f.kind == "excel":
            p = upload_dir / f.name
            if p.exists():
                return p
    t = template_map().get("template")
    if t:
        for base in (config.ROOT, config.DATA_DIR / "templates", config.LOCAL_DIR):
            p = (base / t) if not Path(t).is_absolute() else Path(t)
            if p.exists():
                return p
    return None


def _find_sheet(wb, stmt: str, spec: dict):
    if spec.get("sheet") in wb.sheetnames:
        return wb[spec["sheet"]]
    pat = r"(p\s*&\s*l|\bpl\b|profit|income)" if stmt == "pnl" else r"(\bbs\b|balance)"
    for name in wb.sheetnames:
        if re.search(pat, name, re.I) and re.search(r"fsa", name, re.I):
            return wb[name]
    for name in wb.sheetnames:
        if re.search(pat, name, re.I):
            return wb[name]
    return None


def _header_row(ws, spec: dict) -> tuple[int, dict[int, tuple[int, str | None]]]:
    """Return (row, {col: (fy, kind)})."""
    rows = [spec["period_header_row"]] if spec.get("period_header_row") else range(1, min(ws.max_row, 30) + 1)
    best, best_cols = 0, {}
    for r in rows:
        cols = {}
        for c in range(1, min(ws.max_column, 80) + 1):
            p = parse_period(ws.cell(row=r, column=c).value)
            if p:
                cols[c] = (p.fy, p.kind)
        if len(cols) > len(best_cols):
            best, best_cols = r, cols
    return best, best_cols


def _label_keys(text: str) -> list[str]:
    """Ways a template label can match: as written, without bracketed notes ("(specify nature in
    column Q)"), and the part before a trailing dash note ("ROU Depreciation- to be kept blank ...")."""
    keys = [mapper.normalise_label(text), mapper.normalise_label(re.sub(r"\([^)]*\)", " ", text))]
    head = re.split(r"(?<=\w)-\s+|\s+-\s+(?=to\b|if\b)", text, maxsplit=1)[0]
    keys.append(mapper.normalise_label(head))
    return [k for i, k in enumerate(keys) if k and k not in keys[:i]]


def _row_index(ws, stmt: str, header_row: int, spec: dict) -> dict[str, int]:
    """fsa id -> row number, by label. GT repeats some labels ("Lease liabilities", "Provisions" under
    both non-current and current liabilities); repeats are assigned top-down in catalogue order."""
    overrides = {mapper.normalise_label(v): k for k, v in (spec.get("row_labels") or {}).items()}
    labels: dict[str, list[str]] = {}
    for li in fsa.items(stmt):
        for k in _label_keys(li.label):
            labels.setdefault(k, []).append(li.id)
    syn = {k: v for k, v in mapper.synonym_index().items() if fsa.by_id()[v].statement == stmt}
    cols = [ord(spec["label_column"].upper()) - 64] if spec.get("label_column") else range(1, 6)
    found: dict[str, int] = {}
    for c in cols:
        for r in range(header_row + 1, ws.max_row + 1):
            v = ws.cell(row=r, column=c).value
            if not isinstance(v, str):
                continue
            fid = None
            for k in _label_keys(v):
                cands = [overrides[k]] if k in overrides else labels.get(k) or ([syn[k]] if k in syn else [])
                fid = next((x for x in cands if x not in found), None)
                if fid:
                    break
            if fid:
                found[fid] = r
    return found


# ----------------------------------------------------------------------------- default template
# Spacer and heading rows that reproduce GT's FSA row layout (GT's FSA -BS: PPE on row 11, BS Check on 79).
_BLANK_BEFORE = {"ebitda", "d_and_a", "ebit", "pbt", "pat", "loan_receivables_non_current",
                 "total_non_current_assets", "inventories", "total_current_assets", "share_capital",
                 "long_term_borrowings", "total_non_current_liabilities", "short_term_borrowings",
                 "total_current_liabilities"}
_HEADING_BEFORE = {"loan_receivables_non_current": "Non-current Asset", "inventories": "Current Assets",
                   "short_term_borrowings": "Current Liabilities"}


def _fy_text(p: str, stmt: str) -> str:
    year = f"FY 20{p[2:4]}"
    return year + "\n12 Months" if stmt == "pnl" else year


def build_default_template(path: Path, periods: list[str], target: str, unit: str) -> Path:
    """A blank workbook laid out like GT's FSA-PL / FSA -BS: header band on row 10, labels in column B,
    actual years from column C, then LTM/YTD columns, then projected years; subtotals are live formulas."""
    actual = [p for p in periods if not p.endswith("E")]
    proj = [p for p in periods if p.endswith("E")]
    wb = Workbook()
    wb.remove(wb.active)
    thin = Font(italic=True, size=8, color="808080")
    for stmt, title in SHEET_NAMES.items():
        ws = wb.create_sheet(title)
        ws["B2"] = target or "Target"
        ws["B2"].font = Font(bold=True, size=13)
        ws["B3"] = "Financial statement analysis: " + ("profit and loss" if stmt == "pnl" else "balance sheet")
        ws["B4"] = units.LABELS.get(unit, unit)
        extra = ["LTM Year\n12 Months", "YTD Year\nMonths"] if stmt == "pnl" else ["YTD BS- Period"]
        heads = [_fy_text(p, stmt) for p in actual] + extra + [_fy_text(p, stmt) for p in proj]
        col_of = {p: 3 + i for i, p in enumerate(actual)}
        col_of.update({p: 3 + len(actual) + len(extra) + i for i, p in enumerate(proj)})
        ws.cell(row=10, column=2, value="Profit & Loss" if stmt == "pnl" else "Balance Sheet")
        for j, h in enumerate(heads):
            ws.cell(row=10, column=3 + j, value=h)
        last = 2 + len(heads)
        for c in range(2, last + 1):
            cell = ws.cell(row=10, column=c)
            cell.fill, cell.font = BAND_FILL, HEAD_FONT
            cell.alignment = Alignment(horizontal="center" if c > 2 else "left", vertical="center", wrap_text=True)
        ws.row_dimensions[10].height = 28
        for name, cols in (("Actual", [col_of[p] for p in actual]), ("Projected", [col_of[p] for p in proj])):
            if cols:
                ws.cell(row=9, column=cols[0], value=name).font = Font(bold=True, italic=True)
                ws.cell(row=9, column=cols[0]).alignment = Alignment(horizontal="center")
                if len(cols) > 1:
                    ws.merge_cells(start_row=9, start_column=cols[0], end_row=9, end_column=cols[-1])
        row_of: dict[str, int] = {}
        r = 11
        for li in fsa.items(stmt):
            if li.id in _BLANK_BEFORE:
                r += 1
            if li.id in _HEADING_BEFORE:
                ws.cell(row=r, column=2, value=_HEADING_BEFORE[li.id]).font = Font(bold=True)
                if stmt == "bs":
                    ws.cell(row=r, column=1, value=r - 10).font = thin
                r += 1
            row_of[li.id] = r
            ws.cell(row=r, column=2, value=li.label)
            if stmt == "bs":
                ws.cell(row=r, column=1, value=r - 10).font = thin
            if li.is_subtotal:
                ws.cell(row=r, column=2).font = Font(bold=True)
                for p, c in col_of.items():
                    col = get_column_letter(c)
                    expr = "".join(
                        ("+" if s * li.template_sign * fsa.by_id()[ref].template_sign > 0 else "-") + f"{col}{row_of[ref]}"
                        for s, ref in li.formula)
                    cell = ws.cell(row=r, column=c, value="=" + expr.lstrip("+"))
                    cell.font, cell.number_format = Font(bold=True), NUM_FMT
            r += 1
        if stmt == "bs":
            r += 1
            ws.cell(row=r, column=2, value="BS Check").font = Font(italic=True, color="C00000")
            for p, c in col_of.items():
                col = get_column_letter(c)
                cell = ws.cell(row=r, column=c,
                               value=f"={col}{row_of['total_assets']}-{col}{row_of['total_equity_and_liabilities']}")
                cell.number_format, cell.font = NUM_FMT, Font(italic=True, color="C00000")
        ws.column_dimensions["A"].width = 4
        ws.column_dimensions["B"].width = 46
        for c in range(3, last + 1):
            ws.column_dimensions[get_column_letter(c)].width = 11
        ws.freeze_panes = "C11"
    wb.save(path)
    return path


# ----------------------------------------------------------------------------- main entry
def export(state: DealState, upload_dir: Path, out_path: Path) -> WriteReport:
    fin = state.financials
    periods = fin.periods_actual + fin.periods_estimate
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tpl = _resolve_template(state, upload_dir)
    generated = tpl is None
    if tpl is not None:
        shutil.copyfile(tpl, out_path)
        report = WriteReport(template=tpl.name)
    else:
        build_default_template(out_path, periods, state.deal.target or state.deal.name, fin.unit or state.deal.base_unit)
        report = WriteReport(template="generated GT-style FSA layout")
    wb = load_workbook(out_path)
    tmap = template_map()
    style = tmap.get("placeholder_style") or {}
    ph_fill = PatternFill("solid", fgColor=style.get("fill", "FFF2CC"))
    prefix = style.get("comment_prefix", "PENDING: ")
    open_q = [q for q in state.questions if q.agent == "data_entry" and not q.answer]

    for stmt in ("pnl", "bs"):
        spec = (tmap.get("fsa") or {}).get(stmt) or {}
        ws = _find_sheet(wb, stmt, spec)
        if ws is None:
            continue
        hrow, pcols = _header_row(ws, spec)
        rows = _row_index(ws, stmt, hrow, spec)
        for li in fsa.items(stmt, inputs_only=True):
            series = {**fin.historicals.get(li.id, {}), **fin.projections.get(li.id, {})}
            if not series:
                continue
            r = rows.get(li.id)
            if r is None:
                report.unplaced.append(li.id)
                continue
            have = [p for p in periods if p in series]
            for c, (fy, kind) in pcols.items():
                label = next((p for p in periods if int(p[2:4]) == fy % 100 and (kind is None or p.endswith(kind))), None)
                if label is None:
                    continue
                cell = ws.cell(row=r, column=c)
                ref = f"{ws.title}!{cell.coordinate}"
                if is_formula(cell):
                    report.skipped_formula.append(ref)
                    continue
                v = series.get(label)
                if v is None or v.value is None:
                    # a gap inside this line's own history/projection run -> placeholder
                    if have and have[0] < label < have[-1] and label[-1] == have[0][-1]:
                        cell.fill = ph_fill
                        cell.comment = Comment(prefix + f"no value found for {li.label} {label}.", "PPA")
                        report.placeholders.append(ref)
                    continue
                cell.value = round(float(v.value) * li.template_sign, 6)
                cell.number_format = NUM_FMT
                report.written += 1
                src = v.sources[0] if v.sources else None
                if src:
                    where = src.file + (f" › {src.sheet}" if src.sheet else "") + (f" {src.cell}" if src.cell else "") \
                        + (f" p.{src.page}" if src.page and not src.sheet else "")
                    text = f"Source: {where}\n{src.quote or ''}"
                    if v.reasoning:
                        text += f"\n{v.reasoning}"
                    if len(v.sources) > 1:
                        text += f"\n(+{len(v.sources) - 1} more source line(s))"
                    cell.comment = Comment(text[:900], "PPA")
        # pending questions about this statement -> note next to the header
        stmt_q = [q for q in open_q if stmt in q.id or ("check" in q.id and stmt == "pnl")]
        if stmt_q and hrow and generated:          # never write notes into GT's own template
            c = ws.cell(row=max(hrow - 3, 1), column=2)
            if c.value is None and not is_formula(c):
                c.value = f"{len(stmt_q)} open question(s): see the Questions sheet"
                c.fill, c.font = ph_fill, Font(italic=True)

    _append_sheets(wb, state)
    wb.save(out_path)
    return report


def _sheet(wb, title: str, headers: list[str], widths: list[int]):
    name = title
    i = 2
    while name in wb.sheetnames:            # never touch an existing template sheet
        name = f"{title} ({i})"
        i += 1
    ws = wb.create_sheet(name)
    ws.append(headers)
    for i, w in enumerate(widths, 1):
        ws.cell(row=1, column=i).fill, ws.cell(row=1, column=i).font = HEAD_FILL, HEAD_FONT
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    return ws


def _append_sheets(wb, state: DealState) -> None:
    fin = state.financials
    if fin.checks:
        ws = _sheet(wb, "Checks", ["Status", "Check", "Period", "Expected", "Actual", "Difference", "Detail"],
                    [8, 34, 9, 14, 14, 12, 90])
        for c in sorted(fin.checks, key=lambda c: (c.status == "pass", c.id)):
            ws.append([c.status.upper(), c.name, c.period, c.expected, c.actual, c.diff, c.message])
            if c.status == "fail":
                ws.cell(row=ws.max_row, column=1).fill = PatternFill("solid", fgColor="F8CBAD")
        for row in ws.iter_rows(min_row=2, min_col=4, max_col=6):
            for cell in row:
                cell.number_format = NUM_FMT
    if state.mapping_log:
        ws = _sheet(wb, "Mapping", ["Source file", "Sheet / page", "Cell", "Source label", "FSA line", "Method",
                                    "Confidence", "Reasoning"], [32, 22, 8, 40, 32, 13, 11, 70])
        for d in state.mapping_log:
            li = fsa.by_id().get(d.fsa_id or "")
            ws.append([d.source.file, d.source.sheet or (f"p.{d.source.page}" if d.source.page else ""), d.source.cell,
                       d.source_label, li.label if li else (d.fsa_id or "unmapped"), d.method, d.confidence,
                       d.reasoning])
    if state.questions:
        ws = _sheet(wb, "Questions", ["Agent", "Blocking", "Question", "Answer", "Answered by"], [12, 9, 100, 40, 14])
        for q in sorted(state.questions, key=lambda q: (q.answer is not None, not q.blocking)):
            ws.append([q.agent, "yes" if q.blocking else "", q.text, q.answer, q.answered_by])
            ws.cell(row=ws.max_row, column=3).alignment = Alignment(wrap_text=True, vertical="top")
    con = state.consideration
    if con.items or con.parties:
        ws = _sheet(wb, "Consideration", ["Component", "Amount", "Unit", "Timing / conditions", "Clause", "Page",
                                          "Quote", "Status"], [26, 14, 10, 50, 9, 6, 70, 12])
        for k, v in con.parties.items():
            ws.append([k.title(), v])
        for label, val in (("Signing date", con.signing_date), ("Closing date", con.closing_date)):
            if val and val.value:
                s = val.sources[0] if val.sources else None
                ws.append([label, val.value, None, None, s.clause if s else None, s.page if s else None,
                           s.quote if s else None, val.status])
        if con.pct_acquired and con.pct_acquired.value is not None:
            s = con.pct_acquired.sources[0] if con.pct_acquired.sources else None
            ws.append(["% acquired", con.pct_acquired.value, "%", None, s.clause if s else None,
                       s.page if s else None, s.quote if s else None, con.pct_acquired.status])
        ws.append([])
        for it in con.items:
            s = it.amount.sources[0] if it.amount.sources else None
            ws.append([it.description or it.type, it.amount.value, units.LABELS.get(it.amount.unit or "", it.amount.unit),
                       "; ".join(x for x in (it.timing, it.conditions) if x), s.clause if s else None,
                       s.page if s else None, s.quote if s else None,
                       "FAIR VALUE NEEDED" if it.needs_fair_value else it.amount.status])
            ws.cell(row=ws.max_row, column=2).number_format = NUM_FMT
        ws.append([])
        for label, val in (("Total excl. contingent (Python sum)", con.total_excl_contingent),
                           ("Earn-out maximum (face value, not fair value)", con.contingent_max)):
            if val and val.value is not None:
                ws.append([label, val.value, units.LABELS.get(val.unit or "", val.unit), val.reasoning])
                ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
                ws.cell(row=ws.max_row, column=2).number_format = NUM_FMT
