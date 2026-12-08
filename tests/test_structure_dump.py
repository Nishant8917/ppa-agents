import json

from openpyxl import Workbook

from ppa.tools.structure_dump import dump, hardcoded_numbers, summary_md, to_r1c1


def _wb(tmp_path):
    wb = Workbook()
    a = wb.active
    a.title = "Inputs"
    a["B2"], a["C1"], a["D1"] = "Revenue", "FY24A", "FY25E"
    a["C2"], a["D2"] = 987654.321, 123456.789
    b = wb.create_sheet("Calc")
    b["B2"] = "Tax"
    for col in "CD":
        b[f"{col}2"] = f"=Inputs!{col}2*0.2517"
    b["C3"] = "=SUM(C2:D2)*$A$1"
    wb.create_sheet("Hidden").sheet_state = "hidden"
    p = tmp_path / "t.xlsx"
    wb.save(p)
    return p


def test_dump_has_structure_but_no_values(tmp_path):
    d = dump(_wb(tmp_path))
    text = json.dumps(d) + summary_md(d)
    assert "987654" not in text and "123456" not in text
    calc = next(s for s in d["sheets"] if s["name"] == "Calc")
    assert calc["feeds_from"] == {"Inputs": 2}
    assert calc["formulas"][0] == {"r1c1": "=Inputs!RC*0.2517", "count": 2, "cells": "C2 … D2"}
    assert calc["hardcoded_in_formulas"]["C2"] == ["0.2517"]
    assert d["sheet_graph"] == {"Calc": ["Inputs"]}
    inputs = d["sheets"][0]
    assert inputs["input_cells"] == {"count": 2, "ranges": ["C2:D2"]}
    assert inputs["header_rows"][0]["periods"] == ["FY24A", "FY25E"]
    assert next(s for s in d["sheets"] if s["name"] == "Hidden")["visibility"] == "hidden"


def test_mask_labels_hides_text(tmp_path):
    text = json.dumps(dump(_wb(tmp_path), masked=True))
    assert "Revenue" not in text and "Inputs" not in text and "FY24A" not in text


def test_r1c1_and_constants():
    assert to_r1c1("=SUM(C2:D2)*$A$1", 3, 3) == "=SUM(R[-1]C:R[-1]C[1])*R1C1"
    assert to_r1c1('="C2"&C2', 2, 3) == '="C2"&RC'
    assert hardcoded_numbers("=A1*1.18+B2/100+'FY 25'!C3") == ["1.18"]
