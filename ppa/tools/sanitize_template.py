"""Strip hidden baggage from a blank GT template before it is shared or committed.

    python -m ppa.tools.sanitize_template <in.xlsx> <out.xlsx>

GT templates are often cut down from old engagement models, so a "blank" file can still carry
hidden traces of other clients: external links to their workbooks (paths and sheet names),
thousands of leftover named ranges, the author's name and the file's SharePoint path. None of
these are visible on the sheets. This tool removes them by editing the package XML directly, so
sheets, cells, formulas, styles and number formats stay byte-for-byte unchanged.

Removed: external link parts and their references; defined names that point outside the
workbook, are broken (#REF!) or are not used by any cell formula; the absolute save path;
creator / last-modified-by. Kept: everything on the sheets, styles, the sensitivity label.
It refuses to run if a cell formula uses an external link, because removing it would change
what the template computes.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

_EXT_PART = re.compile(r"^xl/externalLinks/")
_SHEET = re.compile(r"^xl/worksheets/sheet\d+\.xml$")


def _formulas(z: zipfile.ZipFile) -> str:
    return " ".join(f for n in z.namelist() if _SHEET.match(n)
                    for f in re.findall(r"<f[^>]*>([^<]*)</f>", z.read(n).decode("utf-8")))


def sanitize(src: Path, dst: Path) -> dict:
    with zipfile.ZipFile(src) as z:
        formulas = _formulas(z)
        if re.search(r"\[\d+\]", formulas):
            raise ValueError("a cell formula uses an external link; not removing links")
        tokens = set(re.findall(r"[A-Za-z_\\][A-Za-z0-9_.\\]*", formulas))
        parts = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}

    stats = {"external_links": 0, "names_removed": 0, "names_kept": 0}
    for n in [n for n in parts if _EXT_PART.match(n)]:
        del parts[n]
        stats["external_links"] += n.endswith(".xml") and "/_rels/" not in n

    wb = parts["xl/workbook.xml"].decode("utf-8")
    wb = re.sub(r"<externalReferences>.*?</externalReferences>", "", wb, flags=re.S)
    wb = re.sub(r"<mc:AlternateContent[^>]*>\s*<mc:Choice[^>]*>\s*<x15ac:absPath[^>]*/>\s*"
                r"</mc:Choice>\s*</mc:AlternateContent>", "", wb, flags=re.S)

    def keep_name(m: re.Match) -> str:
        name, ref = m.group(1), m.group(2)
        bad = re.search(r"\[\d+\]|#REF!", ref) or (name not in tokens and not name.startswith("_xlnm."))
        stats["names_removed" if bad else "names_kept"] += 1
        return "" if bad else m.group(0)

    wb = re.sub(r'<definedName name="([^"]+)"[^>]*>(.*?)</definedName>', keep_name, wb, flags=re.S)
    wb = re.sub(r"<definedNames>\s*</definedNames>", "", wb)
    parts["xl/workbook.xml"] = wb.encode("utf-8")

    rels = parts["xl/_rels/workbook.xml.rels"].decode("utf-8")
    parts["xl/_rels/workbook.xml.rels"] = re.sub(
        r'<Relationship [^>]*Type="[^"]*/externalLink"[^>]*/>', "", rels).encode("utf-8")
    ct = parts["[Content_Types].xml"].decode("utf-8")
    parts["[Content_Types].xml"] = re.sub(
        r'<Override PartName="/xl/externalLinks/[^"]*"[^>]*/>', "", ct).encode("utf-8")
    if "docProps/core.xml" in parts:
        core = parts["docProps/core.xml"].decode("utf-8")
        core = re.sub(r"<dc:creator>.*?</dc:creator>", "<dc:creator></dc:creator>", core)
        core = re.sub(r"<cp:lastModifiedBy>.*?</cp:lastModifiedBy>",
                      "<cp:lastModifiedBy></cp:lastModifiedBy>", core)
        parts["docProps/core.xml"] = core.encode("utf-8")

    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as out:
        for n, data in parts.items():
            info = infos[n]
            info.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(info, data)
    return stats


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(sanitize(Path(sys.argv[1]), Path(sys.argv[2])))
