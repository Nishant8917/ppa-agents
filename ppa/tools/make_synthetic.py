"""Generate clearly fictional demo fixtures (CLAUDE.md section 12).

    python -m ppa.tools.make_synthetic [--out fixtures/synthetic]

Company "Acme Components Pvt Ltd" acquired by "Zenith Holdings Inc". All numbers are invented and
internally consistent (balance sheets balance, retained earnings roll forward), apart from one
deliberately planted error in acme_minimal: the FY23 "Total Expenses" row is overstated by ₹50 lakh.

  acme_minimal/  one messy workbook: P&L in ₹ lakh (periods across), BS in absolute ₹ (periods
                 down rows), odd labels, a hidden sheet, the planted subtotal error, no projections.
  acme_full/     audited financials (₹ Mn, Schedule III layout), audited P&L as a PDF (₹ lakh),
                 7-year business plan (₹ crore), customer revenue list, fixed asset register,
                 and the SPA as PDF and DOCX (cash, deferred, earn-out, escrow, adjustments, non-compete).
  fsa_template/  a GT-style FSA P&L / FSA BS skeleton with live subtotal formulas, plus the
                 template_map.yaml that points the writer at it.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from ppa.config import ROOT

YEARS = ["FY22", "FY23", "FY24"]
DATES = [datetime(2022, 3, 31), datetime(2023, 3, 31), datetime(2024, 3, 31)]

# ----------------------------------------------------------------------------- the company (₹ Mn)
PL = {
    "revenue": [820.0, 945.0, 1080.0],
    "scrap": [12.0, 15.0, 18.0],
    "other_income": [6.0, 8.0, 9.0],
    "materials": [410.0, 468.0, 530.0],
    "chg_inv": [-8.0, -10.0, 6.0],
    "employee": [98.0, 112.0, 128.0],
    "finance": [14.0, 12.0, 10.0],
    "dep": [28.0, 32.0, 36.0],
    "other_exp": [120.0, 138.0, 155.0],
    "cur_tax": [42.0, 52.0, 58.0],
    "def_tax": [2.0, 2.5, 3.0],
}
DIVIDENDS = [20.0, 25.0, 30.0]
OPENING_RESERVES = 300.0


def _pl_derived():
    d = {}
    d["total_income"] = [a + b + c for a, b, c in zip(PL["revenue"], PL["scrap"], PL["other_income"])]
    d["total_exp"] = [sum(PL[k][i] for k in ("materials", "chg_inv", "employee", "finance", "dep", "other_exp"))
                      for i in range(3)]
    d["pbt"] = [ti - te for ti, te in zip(d["total_income"], d["total_exp"])]
    d["pat"] = [p - c - t for p, c, t in zip(d["pbt"], PL["cur_tax"], PL["def_tax"])]
    return d


def _bs():
    pat = _pl_derived()["pat"]
    reserves, r = [], OPENING_RESERVES
    for p, dv in zip(pat, DIVIDENDS):
        r = r + p - dv
        reserves.append(round(r, 4))
    bs = {
        "share_capital": [50.0, 50.0, 50.0], "reserves": reserves,
        "lt_borrowings": [120.0, 95.0, 70.0], "dtl": [18.0, 20.5, 23.5], "lt_provisions": [10.0, 12.0, 13.0],
        "st_borrowings": [40.0, 35.0, 30.0], "payables": [95.0, 108.0, 122.0], "other_cl": [30.0, 34.0, 38.0],
        "st_provisions": [8.0, 9.0, 10.0],
        "ppe": [310.0, 335.0, 360.0], "cwip": [15.0, 10.0, 20.0], "lt_loans": [12.0, 14.0, 15.0],
        "inventories": [140.0, 155.0, 160.0], "receivables": [160.0, 185.0, 210.0],
        "st_loans": [20.0, 22.0, 25.0], "other_ca": [11.0, 13.0, 15.0],
    }
    liab = ["share_capital", "reserves", "lt_borrowings", "dtl", "lt_provisions", "st_borrowings", "payables",
            "other_cl", "st_provisions"]
    assets_ex_cash = ["ppe", "cwip", "lt_loans", "inventories", "receivables", "st_loans", "other_ca"]
    tel = [sum(bs[k][i] for k in liab) for i in range(3)]
    bs["cash"] = [round(tel[i] - sum(bs[k][i] for k in assets_ex_cash), 4) for i in range(3)]
    bs["_tel"] = tel
    return bs


def _bold(ws, row):
    for c in ws[row]:
        c.font = Font(bold=True)


# ----------------------------------------------------------------------------- acme_minimal
def make_minimal(out: Path) -> Path:
    d, bs = _pl_derived(), _bs()
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    lakh = lambda xs: [round(x * 10, 2) for x in xs]   # 1 Mn = 10 lakh
    ws.append(["Acme Components Pvt Ltd"])
    ws.append(["Statement of Profit and Loss"])
    ws.append(["(Rs. in lakhs)"])
    ws.append([])
    ws.append(["Particulars", "Note", "FY 2021-22", "FY 2022-23", "FY 2023-24"])
    _bold(ws, 5)
    total_exp = lakh(d["total_exp"])
    total_exp[1] += 50.0                                # planted error: FY23 total overstated by 50 lakh
    rows = [
        ("Income", None, None),
        ("Turnover", "18", lakh(PL["revenue"])),
        ("Scrap sales", "18", lakh(PL["scrap"])),
        ("Other income", "19", lakh(PL["other_income"])),
        ("Total Income", None, lakh(d["total_income"])),
        ("Expenses", None, None),
        ("Raw material consumed", "20", lakh(PL["materials"])),
        ("Changes in inventories of FG & WIP", "21", lakh(PL["chg_inv"])),
        ("Employee benefit exp.", "22", lakh(PL["employee"])),
        ("Finance cost", "23", lakh(PL["finance"])),
        ("Depreciation", "11", lakh(PL["dep"])),
        ("Other expenses", "24", lakh(PL["other_exp"])),
        ("Total Expenses", None, total_exp),
        ("Profit before tax", None, lakh(d["pbt"])),
        ("Tax expense", None, None),
        ("Current tax", None, lakh(PL["cur_tax"])),
        ("Deferred tax", None, lakh(PL["def_tax"])),
        ("Profit for the year", None, lakh(d["pat"])),
        ("EBITDA margin %", None, [0.2, 0.21, 0.2]),
    ]
    for label, note, vals in rows:
        ws.append([label, note] + (vals or []))
        if label.startswith(("Total", "Profit")) or vals is None:
            _bold(ws, ws.max_row)
    for r in ws.iter_rows(min_row=6, min_col=3, max_col=5):
        for c in r:
            c.number_format = "#,##0.00;(#,##0.00)"
    ws.column_dimensions["A"].width = 38

    # Balance sheet: periods DOWN rows, absolute rupees, old-style labels
    ws2 = wb.create_sheet("Balance Sheet")
    ws2.append(["Acme Components Pvt Ltd — Balance Sheet"])
    ws2.append(["Amount in Rs."])
    cols = [
        ("Share Capital", bs["share_capital"]), ("Reserves & Surplus", bs["reserves"]),
        ("Total Equity", [a + b for a, b in zip(bs["share_capital"], bs["reserves"])]),
        ("Long term borrowings", bs["lt_borrowings"]), ("Deferred tax liability (net)", bs["dtl"]),
        ("Long-term provisions", bs["lt_provisions"]),
        ("Total Non-Current Liabilities", [a + b + c for a, b, c in zip(bs["lt_borrowings"], bs["dtl"], bs["lt_provisions"])]),
        ("Short term borrowings", bs["st_borrowings"]), ("Sundry Creditors", bs["payables"]),
        ("Other current liabilities", bs["other_cl"]), ("Short-term provisions", bs["st_provisions"]),
        ("Total Current Liabilities", [sum(x) for x in zip(bs["st_borrowings"], bs["payables"], bs["other_cl"], bs["st_provisions"])]),
        ("Total Equity & Liabilities", bs["_tel"]),
        ("Fixed Assets (net block)", bs["ppe"]), ("Capital WIP", bs["cwip"]),
        ("Long term loans & advances", bs["lt_loans"]),
        ("Total Non-Current Assets", [sum(x) for x in zip(bs["ppe"], bs["cwip"], bs["lt_loans"])]),
        ("Inventories", bs["inventories"]), ("Sundry Debtors", bs["receivables"]),
        ("Cash & bank balances", bs["cash"]), ("Short-term loans & advances", bs["st_loans"]),
        ("Other current assets", bs["other_ca"]),
        ("Total Current Assets", [sum(x) for x in zip(bs["inventories"], bs["receivables"], bs["cash"], bs["st_loans"], bs["other_ca"])]),
        ("Total Assets", bs["_tel"]),
    ]
    ws2.append(["As at"] + [c[0] for c in cols])
    _bold(ws2, 3)
    for i, dt in enumerate(DATES):
        ws2.append([dt] + [round(c[1][i] * 1_000_000) for c in cols])
        ws2.cell(row=ws2.max_row, column=1).number_format = "dd-mmm-yyyy"
    for r in ws2.iter_rows(min_row=4, min_col=2):
        for c in r:
            c.number_format = "#,##0"

    ws3 = wb.create_sheet("Workings")
    ws3.append(["Internal workings — not for circulation"])
    ws3.append(["Scratch", "FY23", "FY24"])
    ws3.append(["Old estimate", 1, 2])
    ws3.append(["Another", 3, 4])
    ws3.sheet_state = "hidden"

    out.mkdir(parents=True, exist_ok=True)
    p = out / "acme_financials_messy.xlsx"
    wb.save(p)
    return p


# ----------------------------------------------------------------------------- acme_full
def _projection_rows():
    rev0, out = 1080.0, {}
    years = [f"FY{y}E" for y in range(25, 32)]
    growth = [0.14, 0.13, 0.12, 0.11, 0.10, 0.09, 0.08]
    rev = []
    for g in growth:
        rev0 = rev0 * (1 + g)
        rev.append(rev0)
    out["Revenue from operations"] = rev
    out["Other operating income"] = [r * 0.016 for r in rev]
    out["Cost of materials consumed"] = [r * 0.49 for r in rev]
    out["Employee benefits expense"] = [r * 0.118 for r in rev]
    out["Other expenses"] = [r * 0.142 for r in rev]
    ebitda = [a + b - c - d - e for a, b, c, d, e in zip(rev, out["Other operating income"], out["Cost of materials consumed"],
                                                          out["Employee benefits expense"], out["Other expenses"])]
    out["EBITDA"] = ebitda
    out["Depreciation and amortisation"] = [r * 0.034 for r in rev]
    out["Finance costs"] = [9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0]
    pbt = [e - d - f for e, d, f in zip(ebitda, out["Depreciation and amortisation"], out["Finance costs"])]
    out["Profit before tax"] = pbt
    out["Tax expense"] = [p * 0.2517 for p in pbt]
    out["Profit after tax"] = [p - t for p, t in zip(pbt, out["Tax expense"])]
    out["Capital expenditure"] = [r * 0.04 for r in rev]
    return years, out


def make_full(out: Path) -> list[Path]:
    d, bs = _pl_derived(), _bs()
    out.mkdir(parents=True, exist_ok=True)
    paths = []

    # 1. audited financials, ₹ Mn, Schedule III layout, periods across as real dates
    wb = Workbook()
    ws = wb.active
    ws.title = "Profit and Loss"
    ws.append(["Acme Components Pvt Ltd"])
    ws.append(["Statement of Profit and Loss for the year ended"])
    ws.append(["All amounts in ₹ Million unless stated otherwise"])
    ws.append(["Particulars", "Note"] + DATES)
    _bold(ws, 4)
    for c in ws[4][2:]:
        c.number_format = "dd-mmm-yy"
    pl_rows = [
        ("Revenue from operations", "21", PL["revenue"]), ("Other operating revenue", "21", PL["scrap"]),
        ("Other income", "22", PL["other_income"]), ("Total income", None, d["total_income"]),
        ("Expenses", None, None),
        ("Cost of materials consumed", "23", PL["materials"]),
        ("Changes in inventories of finished goods and work-in-progress", "24", PL["chg_inv"]),
        ("Employee benefits expense", "25", PL["employee"]), ("Finance costs", "26", PL["finance"]),
        ("Depreciation and amortisation expense", "3", PL["dep"]), ("Other expenses", "27", PL["other_exp"]),
        ("Total expenses", None, d["total_exp"]), ("Profit before tax", None, d["pbt"]),
        ("Current tax", None, PL["cur_tax"]), ("Deferred tax", None, PL["def_tax"]),
        ("Profit for the year", None, d["pat"]),
    ]
    for label, note, vals in pl_rows:
        ws.append([label, note] + ([round(v, 2) for v in vals] if vals else []))
    ws.column_dimensions["A"].width = 55

    ws2 = wb.create_sheet("Balance Sheet")
    ws2.append(["Acme Components Pvt Ltd"])
    ws2.append(["Balance Sheet as at"])
    ws2.append(["All amounts in ₹ Million unless stated otherwise"])
    ws2.append(["Particulars", "Note"] + DATES)
    _bold(ws2, 4)
    tnca = [sum(x) for x in zip(bs["ppe"], bs["cwip"], bs["lt_loans"])]
    tca = [sum(x) for x in zip(bs["inventories"], bs["receivables"], bs["cash"], bs["st_loans"], bs["other_ca"])]
    bs_rows = [
        ("ASSETS", None, None), ("Non-current assets", None, None),
        ("Property, plant and equipment", "3", bs["ppe"]), ("Capital work-in-progress", "3", bs["cwip"]),
        ("Long-term loans and advances", "4", bs["lt_loans"]), ("Total non-current assets", None, tnca),
        ("Current assets", None, None),
        ("Inventories", "5", bs["inventories"]), ("Trade receivables", "6", bs["receivables"]),
        ("Cash and cash equivalents", "7", bs["cash"]), ("Short-term loans and advances", "8", bs["st_loans"]),
        ("Other current assets", "9", bs["other_ca"]), ("Total current assets", None, tca),
        ("Total assets", None, bs["_tel"]),
        ("EQUITY AND LIABILITIES", None, None), ("Equity", None, None),
        ("Equity share capital", "10", bs["share_capital"]), ("Other equity", "11", bs["reserves"]),
        ("Total equity", None, [a + b for a, b in zip(bs["share_capital"], bs["reserves"])]),
        ("Non-current liabilities", None, None),
        ("Borrowings", "12", bs["lt_borrowings"]), ("Deferred tax liabilities (net)", "13", bs["dtl"]),
        ("Provisions", "14", bs["lt_provisions"]),
        ("Total non-current liabilities", None, [sum(x) for x in zip(bs["lt_borrowings"], bs["dtl"], bs["lt_provisions"])]),
        ("Current liabilities", None, None),
        ("Borrowings", "15", bs["st_borrowings"]), ("Trade payables", "16", bs["payables"]),
        ("Other current liabilities", "17", bs["other_cl"]), ("Provisions", "14", bs["st_provisions"]),
        ("Total current liabilities", None, [sum(x) for x in zip(bs["st_borrowings"], bs["payables"], bs["other_cl"], bs["st_provisions"])]),
        ("Total equity and liabilities", None, bs["_tel"]),
    ]
    for label, note, vals in bs_rows:
        ws2.append([label, note] + ([round(v, 2) for v in vals] if vals else []))
    ws2.column_dimensions["A"].width = 40
    p = out / "Acme_Audited_Financials_FY22-FY24.xlsx"
    wb.save(p)
    paths.append(p)

    # 2. business plan, ₹ crore
    years, proj = _projection_rows()
    wb = Workbook()
    ws = wb.active
    ws.title = "Business Plan FY25-31"
    ws.append(["Acme Components — Management Business Plan"])
    ws.append(["₹ Crore"])
    ws.append(["Line item"] + years)
    _bold(ws, 3)
    for label, vals in proj.items():
        ws.append([label] + [round(v / 10, 2) for v in vals])
        if label == "EBITDA":
            ws.append(["EBITDA margin %"] + [round(e / r, 4) for e, r in zip(vals, proj["Revenue from operations"])])
    ws.column_dimensions["A"].width = 34
    p = out / "Acme_Business_Plan_FY25-FY31.xlsx"
    wb.save(p)
    paths.append(p)

    # 3. audited P&L as PDF, ₹ lakh, latest year first
    lk = lambda v: f"{v * 10:,.2f}" if v >= 0 else f"({-v * 10:,.2f})"
    lines = ["Acme Components Pvt Ltd", "Statement of Profit and Loss for the year ended 31 March 2024",
             "(Rs. in lakhs)", "", "Particulars Note FY 2023-24 FY 2022-23", ""]
    pdf_rows = [
        ("Revenue from operations", "21", "revenue"), ("Other operating revenue", "21", "scrap"),
        ("Other income", "22", "other_income"), ("Total income", "", "total_income"), ("Expenses", "", None),
        ("Cost of materials consumed", "23", "materials"),
        ("Changes in inventories of finished goods and work-in-progress", "24", "chg_inv"),
        ("Employee benefits expense", "25", "employee"), ("Finance costs", "26", "finance"),
        ("Depreciation and amortisation expense", "3", "dep"), ("Other expenses", "27", "other_exp"),
        ("Total expenses", "", "total_exp"), ("Profit before tax", "", "pbt"),
        ("Current tax", "", "cur_tax"), ("Deferred tax", "", "def_tax"), ("Profit for the year", "", "pat"),
    ]
    src = {**PL, **d}
    for label, note, key in pdf_rows:
        if key is None:
            lines.append(label)
            continue
        lines.append(f"{label} {note} {lk(src[key][2])} {lk(src[key][1])}".replace("  ", " "))
    lines += ["", "The accompanying notes form an integral part of these financial statements.",
              "This is a synthetic document generated for software testing."]
    p = out / "Acme_Audited_PL_FY24.pdf"
    write_pdf(p, [lines])
    paths.append(p)

    # 4. customer revenue list (for attrition later)
    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Revenue"
    ws.append(["Customer revenue by year (₹ Mn)"])
    ws.append(["Customer", "Segment"] + YEARS)
    shares = [0.18, 0.14, 0.11, 0.09, 0.08, 0.07, 0.06, 0.05, 0.05, 0.04]
    for i, s in enumerate(shares, 1):
        churned = i == 9
        vals = [round(PL["revenue"][y] * s * (1 + 0.02 * i * y), 1) for y in range(3)]
        if churned:
            vals[2] = 0.0
        ws.append([f"Customer {i:03d}", "OEM" if i % 2 else "Aftermarket"] + vals)
    ws.append(["Others (long tail)", "Mixed"] + [round(PL["revenue"][y] * 0.13, 1) for y in range(3)])
    p = out / "Acme_Customer_Revenue.xlsx"
    wb.save(p)
    paths.append(p)

    # 5. fixed asset register (no period columns)
    wb = Workbook()
    ws = wb.active
    ws.title = "FAR"
    ws.append(["Asset ID", "Description", "Class", "Capitalised on", "Gross block (₹ Mn)", "Net block (₹ Mn)"])
    for i, (desc, cls, gb, nb) in enumerate([("CNC machining centre", "Plant & machinery", 85.0, 52.0),
                                             ("Press line 2", "Plant & machinery", 120.0, 88.0),
                                             ("Factory building", "Buildings", 140.0, 118.0),
                                             ("ERP licence", "Software", 12.0, 4.0),
                                             ("Forklifts (4)", "Vehicles", 9.0, 3.0)], 1):
        ws.append([f"FA-{i:04d}", desc, cls, datetime(2015 + i, 6, 1), gb, nb])
    p = out / "Acme_Fixed_Asset_Register.xlsx"
    wb.save(p)
    paths.append(p)

    # 6. SPA (PDF + DOCX)
    pages = spa_pages()
    p = out / "Acme_SPA.pdf"
    write_pdf(p, pages)
    paths.append(p)
    p = out / "Acme_SPA.docx"
    write_docx(p, pages)
    paths.append(p)
    return paths


# ----------------------------------------------------------------------------- SPA text
def spa_pages() -> list[list[str]]:
    return [[
        "SHARE PURCHASE AGREEMENT",
        "SYNTHETIC DOCUMENT FOR SOFTWARE TESTING - NOT A REAL TRANSACTION",
        "",
        "This Share Purchase Agreement is made on 20 June 2024 (the Execution Date) between:",
        "(1) Zenith Holdings Inc, a company incorporated in Delaware (the Purchaser);",
        "(2) R. Example and S. Specimen (together, the Sellers); and",
        "(3) Acme Components Pvt Ltd, a company incorporated in India (the Company).",
        "",
        "1. DEFINITIONS AND INTERPRETATION",
        "1.1 In this Agreement:",
        "Closing Date means 15 July 2024 or such other date as the Parties agree in writing.",
        "Sale Shares means 1,000,000 equity shares of the Company, representing 100% of its",
        "issued and paid-up share capital on a fully diluted basis.",
        "Target Working Capital means INR 180,000,000.",
        "FY26 EBITDA means the audited EBITDA of the Company for the financial year ending",
        "31 March 2026, computed in accordance with Schedule 4.",
        "",
        "2. SALE AND PURCHASE",
        "2.1 Subject to the terms of this Agreement, the Sellers shall sell and the Purchaser",
        "shall purchase the Sale Shares, free from all Encumbrances, with effect from the Closing Date.",
    ], [
        "3. PURCHASE PRICE",
        "3.1 The aggregate consideration for the Sale Shares (the Purchase Price) shall be the sum of",
        "the Closing Payment, the Deferred Consideration and the Earn-out Consideration (if any).",
        "3.2 Closing Payment. On the Closing Date the Purchaser shall pay to the Sellers",
        "INR 1,250,000,000 (Indian Rupees one hundred and twenty five crore) in cash, subject to",
        "adjustment under Clause 4.",
        "3.3 Deferred Consideration. The Purchaser shall pay to the Sellers INR 150,000,000 on the",
        "date falling twelve (12) months after the Closing Date. No interest accrues on this amount.",
        "3.4 Earn-out Consideration. If FY26 EBITDA is equal to or greater than INR 320,000,000, the",
        "Purchaser shall pay to the Sellers an additional amount of up to INR 200,000,000, calculated",
        "on a straight-line basis between FY26 EBITDA of INR 320,000,000 (nil) and INR 380,000,000",
        "(the full amount), payable within 60 days of the audited FY26 accounts.",
        "3.5 Escrow. Out of the Closing Payment, INR 125,000,000 shall be deposited with the Escrow",
        "Agent and held for eighteen (18) months as security for claims under the Warranties.",
        "",
        "4. PRICE ADJUSTMENT",
        "4.1 The Closing Payment shall be increased (or decreased) rupee for rupee by the amount by",
        "which Closing Working Capital exceeds (or falls short of) Target Working Capital.",
        "4.2 The Closing Payment shall be decreased by Closing Net Debt, as shown in the Completion",
        "Accounts prepared under Schedule 3 within 60 days after the Closing Date.",
    ], [
        "5. CONDITIONS PRECEDENT",
        "5.1 Closing is conditional on the approval of the Competition Commission of India, if required.",
        "",
        "9. RESTRICTIVE COVENANTS",
        "9.1 Each Seller undertakes that for a period of three (3) years from the Closing Date it shall",
        "not, directly or indirectly, carry on or be engaged in any business that competes with the",
        "business of the Company in India, nor solicit any customer or employee of the Company.",
        "",
        "12. GOVERNING LAW",
        "12.1 This Agreement is governed by the laws of India. Courts at Mumbai have jurisdiction.",
        "",
        "IN WITNESS WHEREOF the Parties have executed this Agreement on the Execution Date.",
    ]]


# ----------------------------------------------------------------------------- minimal writers
def _pdf_escape(s: str) -> str:
    return s.encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: Path, pages: list[list[str]]) -> None:
    """Tiny text-only PDF writer (Helvetica, A4), enough for pdfplumber to extract lines."""
    objs: list[bytes] = []
    n_pages = len(pages)
    page_ids = [4 + 2 * i for i in range(n_pages)]
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {n_pages} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i, lines in enumerate(pages):
        stream = ["BT", "/F1 10 Tf", "14 TL", "50 800 Td"]
        for line in lines:
            stream.append(f"({_pdf_escape(line)}) Tj T*")
        stream.append("ET")
        data = "\n".join(stream).encode("latin-1")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {page_ids[i] + 1} 0 R >>".encode())
        objs.append(b"<< /Length " + str(len(data)).encode() + b" >>\nstream\n" + data + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def write_docx(path: Path, pages: list[list[str]]) -> None:
    from docx import Document
    doc = Document()
    for i, lines in enumerate(pages):
        for line in lines:
            if line and line.upper() == line and any(ch.isalpha() for ch in line):
                doc.add_heading(line.title() if i else line, level=1 if i else 0)
            elif line:
                doc.add_paragraph(line)
        if i < len(pages) - 1:
            doc.add_page_break()
    doc.save(str(path))


# ----------------------------------------------------------------------------- GT-style FSA template
def make_fsa_template(out: Path) -> Path:
    """A skeleton shaped like a GT FSA sheet: labels in column B, periods in row 5, inputs blank,
    subtotals as live formulas. Stands in for the real template until it is mapped on the GT laptop."""
    from openpyxl.utils import get_column_letter
    from ppa.intake import fsa
    wb = Workbook()
    wb.remove(wb.active)
    periods = ["FY22A", "FY23A", "FY24A", "FY25E", "FY26E", "FY27E", "FY28E", "FY29E", "FY30E", "FY31E"]
    for stmt, title in (("pnl", "FSA P&L"), ("bs", "FSA BS")):
        ws = wb.create_sheet(title)
        ws["B2"] = "[Target name]"
        ws["B3"] = "Financial statement analysis — " + ("profit and loss" if stmt == "pnl" else "balance sheet")
        ws["B4"] = "INR Mn"
        ws.cell(row=5, column=2, value="Particulars").font = Font(bold=True)
        for j, p in enumerate(periods):
            ws.cell(row=5, column=4 + j, value=p).font = Font(bold=True)
        row_of: dict[str, int] = {}
        r = 6
        for li in fsa.items(stmt):
            row_of[li.id] = r
            ws.cell(row=r, column=2, value=li.label)
            if li.is_subtotal:
                ws.cell(row=r, column=2).font = Font(bold=True)
                for j in range(len(periods)):
                    col = get_column_letter(4 + j)
                    expr = "".join(("+" if s > 0 else "-") + f"{col}{row_of[t]}" for s, t in li.formula)
                    ws.cell(row=r, column=4 + j, value="=" + expr.lstrip("+")).font = Font(bold=True)
            r += 1
        if stmt == "bs":
            ws.cell(row=r + 1, column=2, value="Check: assets - (equity + liabilities)")
            for j in range(len(periods)):
                col = get_column_letter(4 + j)
                ws.cell(row=r + 1, column=4 + j,
                        value=f"={col}{row_of['total_assets']}-{col}{row_of['total_equity_and_liabilities']}")
        ws.column_dimensions["B"].width = 48
    out.mkdir(parents=True, exist_ok=True)
    p = out / "FSA_template.xlsx"
    wb.save(p)
    (out / "template_map.yaml").write_text(
        "# Example FSA section of template_map.yaml for the synthetic template. On the GT laptop, copy\n"
        "# this shape into local/template_map.yaml and point it at the real GT FSA template.\n"
        "template: fixtures/synthetic/fsa_template/FSA_template.xlsx\n"
        "fsa:\n"
        "  pnl: {sheet: \"FSA P&L\", label_column: B, period_header_row: 5}\n"
        "  bs: {sheet: \"FSA BS\", label_column: B, period_header_row: 5}\n"
        "  # row_labels: {fsa_id: \"label as written in the template\"}  # only where labels differ\n"
        "placeholder_style:\n"
        "  fill: FFF2CC\n"
        "  comment_prefix: \"PENDING: \"\n", encoding="utf-8")
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "fixtures" / "synthetic"))
    a = ap.parse_args(argv)
    out = Path(a.out)
    made = [make_minimal(out / "acme_minimal"), *make_full(out / "acme_full"), make_fsa_template(out / "fsa_template")]
    for p in made:
        print(p.relative_to(out.parent) if p.is_relative_to(out.parent) else p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
