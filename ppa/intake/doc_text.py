"""Text from legal documents (PDF / Word) as clause-numbered passages with page numbers.

Used by the SPA reader: search by section first, send only relevant clauses to the model, then
verify every quote the model returns against the real text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CLAUSE = re.compile(r"^\s*(?:clause\s+|article\s+|section\s+)?(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(\S.*)$", re.I)
SCHEDULE = re.compile(r"^\s*(schedule|annex(?:ure)?|appendix)\s+([0-9A-Z]{1,3})\b", re.I)


@dataclass
class Passage:
    page: int | None
    clause: str | None
    text: str

    @property
    def ref(self) -> str:
        bits = []
        if self.clause:
            bits.append(f"clause {self.clause}")
        if self.page:
            bits.append(f"p.{self.page}")
        return ", ".join(bits) or "preamble"


def pages_of(path: Path) -> list[tuple[int, str]]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pdfplumber
        with pdfplumber.open(str(path)) as pdf:
            return [(i, page.extract_text() or "") for i, page in enumerate(pdf.pages, 1)]
    if ext == ".docx":
        from docx import Document
        doc = Document(str(path))
        pages, cur, n = [], [], 1
        for para in doc.paragraphs:
            if para.text.strip():
                cur.append(para.text)
            if any(br.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type") == "page"
                   for br in para._p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br")):
                pages.append((n, "\n".join(cur)))
                cur, n = [], n + 1
        for table in doc.tables:
            for row in table.rows:
                cur.append(" | ".join(c.text for c in row.cells))
        pages.append((n, "\n".join(cur)))
        return pages
    if ext in (".txt", ".md"):
        return [(1, path.read_text(encoding="utf-8", errors="replace"))]
    raise ValueError(f"unsupported document type: {ext}")


def passages(pages: list[tuple[int, str]]) -> list[Passage]:
    out: list[Passage] = []
    cur = Passage(page=pages[0][0] if pages else None, clause=None, text="")
    for pno, text in pages:
        for line in text.splitlines():
            m = CLAUSE.match(line)
            s = SCHEDULE.match(line)
            if m and len(m.group(1)) <= 8 and not re.match(r"^\d{1,2}\s+(?:months?|years?|days?|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", line.strip(), re.I):
                if cur.text.strip():
                    out.append(cur)
                cur = Passage(page=pno, clause=m.group(1), text=line.strip())
            elif s:
                if cur.text.strip():
                    out.append(cur)
                cur = Passage(page=pno, clause=f"{s.group(1).title()} {s.group(2)}", text=line.strip())
            else:
                if not cur.text:
                    cur.page = pno
                cur.text += ("\n" if cur.text else "") + line.strip()
    if cur.text.strip():
        out.append(cur)
    return out


def full_text(pages: list[tuple[int, str]]) -> str:
    return "\n".join(t for _, t in pages)


def norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def locate(quote: str, pages: list[tuple[int, str]]) -> int | None:
    """Page number on which the quote appears verbatim (whitespace/quote-style tolerant), else None."""
    q = norm(quote).strip(" .\"'…")
    if len(q) < 6:
        return None
    for pno, text in pages:
        if q in norm(text):
            return pno
    joined = norm(" ".join(t for _, t in pages))   # quote spanning a page break
    if q in joined:
        return pages[-1][0] if pages else None
    return None


def score(p: Passage, keywords: dict[str, float]) -> float:
    t = p.text.lower()
    return sum(w for k, w in keywords.items() if k in t)
