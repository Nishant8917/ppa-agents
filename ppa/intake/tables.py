"""Find line-item tables in client files (deterministic).

Works out, per sheet or PDF page: the header row/column holding period labels, whether periods
run across columns or down rows, the label column, units, actual-vs-estimate, and every line
row as (label, {period: value}, {period: cell}). Headings (rows without numbers) give context.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openpyxl.utils import get_column_letter

from ppa.intake.classifier import classify_sheet
from ppa.intake.periods import Period, parse_period
from ppa.intake.units import detect_unit

DERIVED_LABEL = re.compile(r"(%|\bmargin\b|\bgrowth\b|\bratio\b|per share|\beps\b|\bdays\b|\byoy\b|\bcagr\b)", re.I)
KIND_CELL = re.compile(r"^\s*\(?(actuals?|audited|reported|a|projected|projections?|proj|forecast|budget|"
                       r"estimated?|e|p|f|plan)\)?\s*$", re.I)


@dataclass
class SourceRow:
    key: str
    label: str
    values: dict[str, float]
    cells: dict[str, str]
    heading: str = ""
    prev_label: str = ""
    next_label: str = ""


@dataclass
class SourceTable:
    file: str
    sheet: str | None
    page: int | None
    orientation: str                      # columns | rows
    unit: str | None
    unit_evidence: str | None
    periods: list[str]                    # GT labels, in source order
    rows: list[SourceRow] = field(default_factory=list)
    classification: str = "other"
    classification_confidence: str = "low"
    title: str = ""

    @property
    def where(self) -> str:
        return f"{self.file} › {self.sheet}" if self.sheet else f"{self.file} p.{self.page}"


def parse_number(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    t = v.strip().replace("₹", "").replace("Rs.", "").replace(",", "").replace(" ", "")
    if t in ("-", "–", "—", "nil", "Nil", "NIL"):
        return 0.0
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if t.endswith("%"):
        return None
    try:
        n = float(t)
    except ValueError:
        return None
    return -n if neg else n


def _text(v: Any) -> str:
    return "" if v is None else str(v).strip()


# --------------------------------------------------------------------------- grid -> table

def _period_cells(cells: list[Any]) -> dict[int, Period]:
    found = {i: p for i, c in enumerate(cells) if (p := parse_period(c)) is not None}
    # A bare number (e.g. 2023) only counts as a period if neighbours are periods too.
    if len(found) < 2:
        return {}
    numeric = [i for i, c in enumerate(cells) if i in found and isinstance(c, (int, float))]
    if numeric and len(numeric) == len(found):
        years = [found[i].fy for i in numeric]
        if years != sorted(years) and years != sorted(years, reverse=True):
            return {}
    return found


def extract_grid(grid: list[list[Any]], file: str, sheet: str | None, page: int | None,
                 coord: Callable[[int, int], str], default_kind: str = "A") -> SourceTable | None:
    if not grid:
        return None
    width = max((len(r) for r in grid), default=0)
    grid = [list(r) + [None] * (width - len(r)) for r in grid]

    # Header row (periods across columns) vs header column (periods down rows).
    best_row, best_row_n = None, 1
    for r in range(min(40, len(grid))):
        n = len(_period_cells(grid[r]))
        if n > best_row_n:
            best_row, best_row_n = r, n
    best_col, best_col_n = None, 1
    for c in range(min(8, width)):
        n = len(_period_cells([grid[r][c] for r in range(min(80, len(grid)))]))
        if n > best_col_n:
            best_col, best_col_n = c, n

    if best_col is not None and best_col_n > best_row_n:
        transposed = [[grid[r][c] for r in range(len(grid))] for c in range(width)]
        t = _extract_across(transposed, best_col, file, sheet, page,
                            lambda r, c: coord(c, r), default_kind, grid)
        if t:
            t.orientation = "rows"
        return t
    if best_row is None:
        return None
    return _extract_across(grid, best_row, file, sheet, page, coord, default_kind, grid)


def _extract_across(grid, h, file, sheet, page, coord, default_kind, original) -> SourceTable | None:
    pcols = _period_cells(grid[h])
    if not pcols:
        return None
    first_pcol = min(pcols)

    # Actual/estimate markers in the row just below or above the header.
    kinds: dict[int, str] = {}
    for rr in (h + 1, h - 1):
        if 0 <= rr < len(grid):
            for c in pcols:
                m = KIND_CELL.match(_text(grid[rr][c]))
                if m:
                    w = m.group(1).lower()
                    kinds[c] = "A" if w in ("actual", "actuals", "audited", "reported", "a") else "E"
    labels: dict[int, str] = {}
    seen_actual = False
    for c in sorted(pcols):
        p = pcols[c]
        kind = p.kind or kinds.get(c)
        if kind == "A":
            seen_actual = True
        if kind is None:
            kind = "E" if (seen_actual and default_kind == "A" and any(
                (pcols[x].kind or kinds.get(x)) == "A" for x in pcols)) else default_kind
        lab = Period(p.fy, kind).label()
        if lab in labels.values():
            continue
        labels[c] = lab

    # Label column: left of the first period column, most text cells below the header.
    best_c, best_n = 0, -1
    for c in range(0, max(first_pcol, 1)):
        n = sum(1 for r in range(h + 1, len(grid)) if isinstance(grid[r][c], str)
                and parse_number(grid[r][c]) is None and len(grid[r][c].strip()) > 1)
        if n > best_n:
            best_c, best_n = c, n

    texts = [_text(v) for row in original[:12] for v in row if isinstance(v, str)]
    texts += [_text(grid[r][best_c]) for r in range(min(h + 1, len(grid)))]
    unit = detect_unit(texts)
    unit_ev = next((t for t in texts if t and detect_unit([t]) == unit), None) if unit else None
    title = next((t for t in texts if len(t) > 6), "")

    rows: list[SourceRow] = []
    heading = ""
    for r in range(h + 1, len(grid)):
        label = _text(grid[r][best_c])
        if not label:
            label = next((_text(grid[r][c]) for c in range(first_pcol) if isinstance(grid[r][c], str)
                          and parse_number(grid[r][c]) is None), "")
        vals, cells = {}, {}
        for c, lab in labels.items():
            n = parse_number(grid[r][c])
            if n is not None:
                vals[lab], cells[lab] = n, coord(r, c)
        if not label:
            continue
        if not vals:
            heading = label
            continue
        if DERIVED_LABEL.search(label):
            continue
        rows.append(SourceRow(key=f"{file}|{sheet or page}|{coord(r, best_c)}", label=label, values=vals,
                              cells=cells, heading=heading))
    for i, row in enumerate(rows):
        row.prev_label = rows[i - 1].label if i else ""
        row.next_label = rows[i + 1].label if i + 1 < len(rows) else ""
    if len(rows) < 2:
        return None
    return SourceTable(file=file, sheet=sheet, page=page, orientation="columns", unit=unit,
                       unit_evidence=unit_ev, periods=list(labels.values()), rows=rows, title=title)


# --------------------------------------------------------------------------- file readers

def tables_from_file(path: Path, display_name: str, sheet_overrides: dict[str, str] | None = None
                     ) -> tuple[list[SourceTable], list[str]]:
    """Return (tables, notes). sheet_overrides: sheet name -> classification set by the analyst."""
    ext = path.suffix.lower()
    notes: list[str] = []
    tables: list[SourceTable] = []
    sheet_overrides = sheet_overrides or {}
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True, read_only=False)
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                notes.append(f"Skipped hidden sheet '{ws.title}' in {display_name}.")
                continue
            if sheet_overrides.get(ws.title) == "ignore":
                continue
            grid = [list(r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 400),
                                                  max_col=min(ws.max_column, 60), values_only=True)]
            t = extract_grid(grid, display_name, ws.title, None,
                             lambda r, c: f"{get_column_letter(c + 1)}{r + 1}",
                             default_kind=_default_kind(ws.title, sheet_overrides.get(ws.title)))
            if t:
                tables.append(_classify(t, sheet_overrides.get(ws.title)))
    elif ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(str(path))
        for sh in book.sheets():
            if sh.visibility:
                notes.append(f"Skipped hidden sheet '{sh.name}' in {display_name}.")
                continue
            grid = [[sh.cell_value(r, c) for c in range(min(sh.ncols, 60))] for r in range(min(sh.nrows, 400))]
            t = extract_grid(grid, display_name, sh.name, None,
                             lambda r, c: f"{get_column_letter(c + 1)}{r + 1}",
                             default_kind=_default_kind(sh.name, sheet_overrides.get(sh.name)))
            if t:
                tables.append(_classify(t, sheet_overrides.get(sh.name)))
    elif ext == ".csv":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as fh:
            grid = [row[:60] for _, row in zip(range(400), csv.reader(fh))]
        t = extract_grid(grid, display_name, path.stem, None,
                         lambda r, c: f"{get_column_letter(c + 1)}{r + 1}", _default_kind(path.stem, None))
        if t:
            tables.append(_classify(t, None))
    elif ext == ".pdf":
        tables.extend(_tables_from_pdf(path, display_name))
    return tables, notes


def _default_kind(name: str, override: str | None) -> str:
    if override == "projections":
        return "E"
    return "E" if re.search(r"projection|forecast|budget|plan|bp\b|pfi", name, re.I) else "A"


def _classify(t: SourceTable, override: str | None) -> SourceTable:
    if override and override != "ignore":
        t.classification, t.classification_confidence = override, "high"
        return t
    labels = [r.label for r in t.rows]
    cls, conf = classify_sheet(t.sheet or t.title, labels, labels)
    if all(p.endswith("E") for p in t.periods) and cls in ("pnl", "bs", "other"):
        cls, conf = "projections", conf
    t.classification, t.classification_confidence = cls, conf
    return t


_PDF_PERIOD = re.compile(r"((?:FY\s?)?\b\d{4}\s?[-–]\s?\d{2,4}\b|FY\s?'?\d{2,4}\s?[AEP]?|\b(?:Mar|March)[\s-]'?\d{2,4}\b|"
                         r"\b31[./-]0?3[./-]\d{4}\b|\b(?:19|20)\d{2}\b)", re.I)
_PDF_NUM = re.compile(r"\(?-?\d[\d,]*(?:\.\d+)?\)?|(?<=\s)[-–—](?=\s|$)")


def _tables_from_pdf(path: Path, display_name: str) -> list[SourceTable]:
    import pdfplumber
    out = []
    with pdfplumber.open(str(path)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            lines = (page.extract_text() or "").splitlines()
            header_idx, periods = None, []
            for i, line in enumerate(lines[:40]):
                found = [parse_period(m.group(0)) for m in _PDF_PERIOD.finditer(line)]
                found = [p for p in found if p]
                if len(found) >= 2 and len(found) > len(periods):
                    header_idx, periods = i, found
            if header_idx is None:
                continue
            default_kind = _default_kind(" ".join(lines[:5]), None)
            labels = [p.label(default_kind) for p in periods]
            unit = detect_unit(lines[:header_idx + 2])
            rows, heading = [], ""
            for i, line in enumerate(lines[header_idx + 1:], start=header_idx + 2):
                nums = list(_PDF_NUM.finditer(" " + line))
                if len(nums) < len(labels):
                    if line.strip() and not nums:
                        heading = line.strip()
                    continue
                tail = nums[-len(labels):]
                label = (" " + line)[:tail[0].start()].strip(" .:")
                label = re.sub(r"\s+\d{1,2}(?:\.\d+)?$", "", label).strip()   # drop a trailing note number
                if not label or DERIVED_LABEL.search(label):
                    continue
                vals = {lab: parse_number(m.group(0)) for lab, m in zip(labels, tail)}
                vals = {k: v for k, v in vals.items() if v is not None}
                rows.append(SourceRow(key=f"{display_name}|p{pno}|L{i}", label=label, values=vals,
                                      cells={k: f"p{pno} line {i}" for k in vals}, heading=heading))
            for j, row in enumerate(rows):
                row.prev_label = rows[j - 1].label if j else ""
                row.next_label = rows[j + 1].label if j + 1 < len(rows) else ""
            if len(rows) >= 2:
                t = SourceTable(file=display_name, sheet=None, page=pno, orientation="columns", unit=unit,
                                unit_evidence=next((l for l in lines[:header_idx + 2] if detect_unit([l])), None),
                                periods=labels, rows=rows, title=(lines[0] if lines else ""))
                out.append(_classify(t, None))
    return out
