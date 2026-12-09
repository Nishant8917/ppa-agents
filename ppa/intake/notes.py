"""Notes to accounts: split a line on the face of the statements into its constituents (deterministic).

A Schedule III face shows e.g. "Other current liabilities ... Note 12 ... 410". Note 12 lists what is
inside (statutory dues, salary payable, expenses payable, advances from customers). GT's FSA has rows for
several of those, so the Data Entry agent uses the note lines instead of the face total, but only when the
note lines add up to the face amount (checked here, in Python). The model never adds anything up.

Finding notes: tables classified "notes" (a sheet named Notes/Schedules, or a table whose headings are
"Note 12 ..."). Rows are grouped by the heading they sit under. Linking a note to a face line: by note
number (a "Note" column or "(Note 12)" in the label), else by the note's title matching the face label.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from ppa.intake import mapper
from ppa.intake.reconcile import TOTAL_LABEL
from ppa.intake.tables import SourceRow, SourceTable

HEADING = re.compile(r"^\s*(?:note|schedule)?\s*(?:no\.?\s*)?(\d{1,2}(?:\.\d{1,2})?)\s*[:.)\-–]?\s+(\S.*)$", re.I)
EXPLICIT = re.compile(r"^\s*(?:note|schedule)\s*(?:no\.?\s*)?\d", re.I)
NOTES_NAME = re.compile(r"\b(notes?|schedules?)\b", re.I)


@dataclass
class NoteBlock:
    table: SourceTable
    heading: str
    number: str | None
    title: str
    lines: list[SourceRow] = field(default_factory=list)
    total: SourceRow | None = None

    @property
    def ref(self) -> str:
        return f"Note {self.number}" if self.number else f"note '{self.title}'"


def parse_heading(h: str) -> tuple[str | None, str]:
    m = HEADING.match(h or "")
    if m:
        return m.group(1), m.group(2).strip(" :-–")
    return None, (h or "").strip()


def looks_like_notes(t: SourceTable) -> bool:
    if NOTES_NAME.search(t.sheet or "") or re.search(r"notes to (the )?(financial statements|accounts)", t.title or "", re.I):
        return True
    explicit = {r.heading for r in t.rows if EXPLICIT.match(r.heading or "")}
    return len(explicit) >= 2


def blocks(tables: list[SourceTable]) -> list[NoteBlock]:
    out: list[NoteBlock] = []
    for t in tables:
        cur: NoteBlock | None = None
        for row in t.rows:
            if cur is None or row.heading != cur.heading:
                num, title = parse_heading(row.heading)
                cur = NoteBlock(table=t, heading=row.heading, number=num, title=title)
                out.append(cur)
            if TOTAL_LABEL.match(row.label):
                cur.total = row
            else:
                cur.lines.append(row)
    return [b for b in out if len(b.lines) >= 2 and (b.number or b.title)]


def link(face_tables: list[SourceTable], note_blocks: list[NoteBlock]) -> dict[str, NoteBlock]:
    """face row key -> the note block that breaks it down."""
    by_num: dict[str, list[NoteBlock]] = {}
    for b in note_blocks:
        if b.number:
            by_num.setdefault(b.number, []).append(b)
    out: dict[str, NoteBlock] = {}
    used: set[int] = set()
    for t in face_tables:
        for row in t.rows:
            if row.note and not re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?", row.note.strip()):
                continue      # "6 (ii)" / "3 & 32": only part of a note, or several notes; keep the face amount
            cands = by_num.get((row.note or "").strip(), [])
            if not cands:
                n = mapper.normalise_label(row.label)
                cands = [b for b in note_blocks if n and (mapper.normalise_label(b.title) == n or
                         fuzz.token_sort_ratio(mapper.normalise_label(b.title), n) >= 92)]
            cands = [b for b in cands if id(b) not in used]
            cands = [b for b in cands if b.total] or cands     # the note's main table ends in its total
            if not cands:
                continue
            same_file = [b for b in cands if b.table.file == t.file]
            b = (same_file or cands)[0]
            out[row.key] = b
            used.add(id(b))
    return out
