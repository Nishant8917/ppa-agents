"""Workbook structure extractor (CLAUDE.md section 11). Safe to share: it never outputs numeric cell values.

    python -m ppa.tools.structure_dump <path.xlsx> --out data/dumps/<name>.json [--mask-labels]

Per sheet: name, visibility, used range, header rows with detected periods, row labels from the first
three text columns, input (constant) cells vs formula cells, formulas in normalised R1C1 form with
repeats collapsed, cross-sheet references, and numbers hard-coded inside formulas. Plus workbook named
ranges and a sheet -> sheet feed graph. A one-paragraph-per-sheet `.md` summary is written next to the JSON.

`--mask-labels` replaces every label, period text, sheet name inside formulas, and named-range name with
a stable hash, so the structure can be shared without content.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from ppa.intake.periods import parse_period

CELL_RE = re.compile(r"(?<![A-Za-z_\d.])(\$?)([A-Z]{1,3})(\$?)(\d{1,7})(?![\d(A-Za-z_])")
SHEET_REF_RE = re.compile(r"(?:'((?:[^']|'')+)'|([A-Za-z_][\w.]*))!")
STRING_RE = re.compile(r'"(?:[^"]|"")*"')
NUM_RE = re.compile(r"(?<![A-Za-z_\d.$])(\d+\.?\d*(?:[eE][+-]?\d+)?)(?![\d(A-Za-z_])")
TRIVIAL_NUMS = {"0", "1", "-1", "100"}


def mask(text: str, on: bool) -> str:
    if not on or not text:
        return text
    return "L_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def to_r1c1(formula: str, row: int, col: int) -> str:
    """Relative refs become R[dr]C[dc], absolute ones R5C3, so a filled-across formula collapses to one form."""
    parts = re.split(r'("(?:[^"]|"")*")', formula)  # leave string literals alone

    def conv(m: re.Match) -> str:
        cabs, letters, rabs, digits = m.groups()
        c = 0
        for ch in letters:
            c = c * 26 + ord(ch) - 64
        r = int(digits)
        rs = f"R{r}" if rabs else ("R" if r == row else f"R[{r - row}]")
        cs = f"C{c}" if cabs else ("C" if c == col else f"C[{c - col}]")
        return rs + cs

    return "".join(p if p.startswith('"') else CELL_RE.sub(conv, p) for p in parts)


def sheet_refs(formula: str) -> set[str]:
    body = STRING_RE.sub('""', formula)
    return {(q.replace("''", "'") if q else u) for q, u in SHEET_REF_RE.findall(body)}


def hardcoded_numbers(formula: str) -> list[str]:
    body = STRING_RE.sub('""', formula)
    body = SHEET_REF_RE.sub("", body)
    body = CELL_RE.sub("", body)
    return [n for n in NUM_RE.findall(body) if n not in TRIVIAL_NUMS]


def _ranges(cells: list[tuple[int, int]]) -> list[str]:
    """Compress (row, col) cells into per-row runs like C5:H5."""
    by_row: dict[int, list[int]] = defaultdict(list)
    for r, c in cells:
        by_row[r].append(c)
    out = []
    for r in sorted(by_row):
        cols = sorted(by_row[r])
        start = prev = cols[0]
        for c in cols[1:] + [None]:
            if c is not None and c == prev + 1:
                prev = c
                continue
            a, b = f"{get_column_letter(start)}{r}", f"{get_column_letter(prev)}{r}"
            out.append(a if a == b else f"{a}:{b}")
            if c is not None:
                start = prev = c
    return out


def dump_sheet(ws, masked: bool) -> dict:
    formulas: dict[str, list[str]] = defaultdict(list)
    feeds: Counter = Counter()
    hard: dict[str, list[str]] = {}
    inputs: list[tuple[int, int]] = []
    labels: dict[int, list[str]] = {}
    text_cols: Counter = Counter()
    period_rows: dict[int, list[str]] = {}
    n_formula = 0

    for row in ws.iter_rows():
        row_periods = []
        for cell in row:
            v = cell.value
            if v is None:
                continue
            r, c = cell.row, cell.column
            if isinstance(v, str) and v.startswith("="):
                n_formula += 1
                formulas[to_r1c1(v, r, c)].append(cell.coordinate)
                for s in sheet_refs(v):
                    feeds[s] += 1
                nums = hardcoded_numbers(v)
                if nums:
                    hard[cell.coordinate] = nums
                continue
            p = parse_period(v)
            if p is not None:
                row_periods.append(p.label() if p.kind else f"FY{p.fy % 100:02d}")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                inputs.append((r, c))  # position only, never the value
            elif isinstance(v, str) and v.strip() and p is None:
                text_cols[c] += 1
                labels.setdefault(r, [])
                labels[r].append((c, v.strip()))
            elif p is None:
                inputs.append((r, c))  # dates / booleans: constants too
            # text or dates that parse as periods are headers, not inputs
        if len(row_periods) >= 2:
            period_rows[row[0].row] = row_periods

    label_cols = sorted(c for c, _ in text_cols.most_common(3))
    row_labels = []
    for r in sorted(labels):
        texts = [t for c, t in sorted(labels[r]) if c in label_cols]
        if texts:
            row_labels.append({"row": r, "labels": [mask(t, masked) for t in texts]})

    collapsed = [
        {"r1c1": _mask_formula(f, masked), "count": len(cells),
         "cells": cells[0] if len(cells) == 1 else f"{cells[0]} … {cells[-1]}"}
        for f, cells in sorted(formulas.items(), key=lambda kv: -len(kv[1]))
    ]
    return {
        "name": ws.title,
        "visibility": ws.sheet_state,
        "used_range": ws.dimensions,
        "header_rows": [{"row": r, "periods": [mask(p, masked) for p in ps]} for r, ps in period_rows.items()],
        "label_columns": [get_column_letter(c) for c in label_cols],
        "row_labels": row_labels,
        "input_cells": {"count": len(inputs), "ranges": _ranges(inputs)},
        "formula_cells": {"count": n_formula, "distinct": len(formulas)},
        "formulas": collapsed,
        "feeds_from": {mask(s, masked): n for s, n in feeds.most_common()},
        "hardcoded_in_formulas": hard,
    }


def _mask_formula(f: str, masked: bool) -> str:
    if not masked:
        return f
    f = STRING_RE.sub(lambda m: '"' + mask(m.group(0)[1:-1], True) + '"', f)
    return SHEET_REF_RE.sub(lambda m: mask((m.group(1) or m.group(2)).replace("''", "'"), True) + "!", f)


def named_ranges(wb, masked: bool) -> list[dict]:
    out = []
    try:
        items = list(wb.defined_names.items())
    except AttributeError:  # older openpyxl
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for name, d in items:
        dest = d.attr_text or ""
        out.append({"name": mask(name, masked), "refers_to": _mask_formula(dest, masked)})
    for ws in wb.worksheets:  # sheet-scoped names
        for name, d in getattr(ws, "defined_names", {}).items():
            out.append({"name": mask(name, masked), "sheet": mask(ws.title, masked),
                        "refers_to": _mask_formula(d.attr_text or "", masked)})
    return out


def dump(path: Path, masked: bool = False) -> dict:
    wb = load_workbook(path, data_only=False)
    sheets = [dump_sheet(ws, masked) for ws in wb.worksheets]
    graph = {s["name"]: sorted(s["feeds_from"]) for s in sheets if s["feeds_from"]}
    if masked:
        for s in sheets:
            s["name"] = mask(s["name"], True)
        graph = {mask(k, True): v for k, v in graph.items()}
    return {"file": mask(path.name, masked), "masked": masked, "sheets": sheets,
            "named_ranges": named_ranges(wb, masked), "sheet_graph": graph}


def summary_md(d: dict) -> str:
    lines = [f"# Structure of {d['file']}", "",
             f"{len(d['sheets'])} sheets, {len(d['named_ranges'])} named ranges. No cell values included.", ""]
    for s in d["sheets"]:
        periods = s["header_rows"][0]["periods"] if s["header_rows"] else []
        top = ", ".join(f"`{f['r1c1']}` ×{f['count']}" for f in s["formulas"][:3]) or "none"
        lines += [
            f"## {s['name']}" + ("" if s["visibility"] == "visible" else f" ({s['visibility']})"), "",
            f"Used range {s['used_range']}; {len(s['row_labels'])} labelled rows "
            f"(label columns {', '.join(s['label_columns']) or '–'}). "
            f"{s['input_cells']['count']} input cells and {s['formula_cells']['count']} formula cells "
            f"({s['formula_cells']['distinct']} distinct formulas). "
            + (f"Periods on row {s['header_rows'][0]['row']}: {', '.join(periods)}. " if periods else "No period header found. ")
            + (f"Fed by: {', '.join(s['feeds_from'])}. " if s["feeds_from"] else "No cross-sheet inputs. ")
            + f"Most repeated formulas: {top}."
            + (f" {len(s['hardcoded_in_formulas'])} formulas contain hard-coded numbers." if s["hardcoded_in_formulas"] else ""),
            "",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", type=Path)
    ap.add_argument("--out", type=Path, help="JSON output (default data/dumps/<stem>.json)")
    ap.add_argument("--mask-labels", action="store_true")
    a = ap.parse_args(argv)
    out = a.out or Path("data/dumps") / f"{a.path.stem}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    d = dump(a.path, a.mask_labels)
    out.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    out.with_suffix(".md").write_text(summary_md(d), encoding="utf-8")
    print(f"wrote {out} and {out.with_suffix('.md')} ({len(d['sheets'])} sheets)")


if __name__ == "__main__":
    main()
