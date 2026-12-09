"""Generate a fresh, clearly fictional case to try the Data Entry and SPA Reader agents by hand.

    python -m ppa.tools.make_fresh_case [--out fixtures/synthetic/fresh_case]

"Nimbus Polymers Pvt Ltd" acquired by "Orion Industrial Holdings Ltd", closing 30 September 2025.
Deliberately different from the Acme demos:
  - Indian MIS layout in ₹ lakh with "FY 2021-22" style headers, 4 years of actuals
  - balance sheet in "sources / application of funds" style
  - several client lines that need judgement (power & fuel, freight, export incentives)
  - projections in ₹ crore with "(P)" headers
  - an order book (supporting schedule, inventoried only)
  - SPA with locked box, cash + share consideration, a dated deferred payment, a revenue earn-out,
    a holdback carved out of cash, and a retention bonus that is NOT consideration
  - a funds flow statement (tag as "Deal document") with payment dates

Everything is invented and internally consistent: the balance sheet balances, reserves roll forward,
client subtotals add up. Expected results are listed in README.txt next to the files.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from ppa.config import ROOT
from ppa.tools.make_synthetic import write_docx, write_pdf

HEAD = ["FY 2021-22", "FY 2022-23", "FY 2023-24", "FY 2024-25"]
BOLD = Font(bold=True)
FILL = PatternFill("solid", fgColor="DDEBF7")

# ------------------------------------------------------------------------------------- P&L (₹ lakh)
PL = {
    "sales": [9850.0, 11240.0, 12630.0, 14120.0],
    "export_inc": [120.0, 140.0, 160.0, 180.0],
    "other_income": [45.0, 60.0, 55.0, 70.0],
    "rm": [5420.0, 6180.0, 6890.0, 7620.0],
    "stock": [-60.0, -85.0, 40.0, -30.0],          # (increase)/decrease in stock
    "salaries": [1080.0, 1210.0, 1350.0, 1490.0],
    "power": [610.0, 690.0, 760.0, 830.0],
    "freight": [240.0, 275.0, 305.0, 340.0],
    "admin": [690.0, 770.0, 840.0, 920.0],
    "dep": [380.0, 410.0, 450.0, 495.0],
    "interest": [210.0, 190.0, 165.0, 140.0],
}
TAX_RATE = 0.2517
DEF_TAX = [18.0, 20.0, 22.0, 25.0]
DIVIDENDS = [150.0, 180.0, 220.0, 260.0]
OPENING_RESERVES = 4200.0


def pnl() -> dict[str, list[float]]:
    d = dict(PL)
    n = range(4)
    d["ebitda"] = [PL["sales"][i] + PL["export_inc"][i] - sum(PL[k][i] for k in
                   ("rm", "stock", "salaries", "power", "freight", "admin")) for i in n]
    d["pbt"] = [d["ebitda"][i] - PL["dep"][i] + PL["other_income"][i] - PL["interest"][i] for i in n]
    d["cur_tax"] = [round(d["pbt"][i] * TAX_RATE - DEF_TAX[i], 2) for i in n]
    d["def_tax"] = DEF_TAX
    d["pat"] = [round(d["pbt"][i] - d["cur_tax"][i] - DEF_TAX[i], 2) for i in n]
    return d


def balance_sheet() -> dict[str, list[float]]:
    pat = pnl()["pat"]
    res, r = [], OPENING_RESERVES
    for p, dv in zip(pat, DIVIDENDS):
        r = round(r + p - dv, 2)
        res.append(r)
    bs = {
        "share_capital": [500.0] * 4, "reserves": res,
        "term_loans": [1800.0, 1500.0, 1200.0, 900.0], "dtl": [260.0, 280.0, 302.0, 327.0],
        "gratuity": [95.0, 108.0, 120.0, 134.0],
        "cash_credit": [650.0, 600.0, 520.0, 480.0], "creditors": [1150.0, 1290.0, 1420.0, 1560.0],
        "other_cl": [310.0, 340.0, 375.0, 410.0], "tax_prov": [60.0, 70.0, 80.0, 90.0],
        "fixed_assets": [4300.0, 4520.0, 4760.0, 5020.0], "cwip": [180.0, 240.0, 150.0, 210.0],
        "deposits": [140.0, 150.0, 160.0, 170.0],
        "inventories": [1650.0, 1840.0, 1980.0, 2150.0], "debtors": [2050.0, 2320.0, 2610.0, 2890.0],
        "advances": [220.0, 240.0, 260.0, 280.0], "other_ca": [90.0, 100.0, 110.0, 120.0],
    }
    sources = ["share_capital", "reserves", "term_loans", "dtl", "gratuity", "cash_credit", "creditors",
               "other_cl", "tax_prov"]
    apps_ex_cash = ["fixed_assets", "cwip", "deposits", "inventories", "debtors", "advances", "other_ca"]
    tot = [round(sum(bs[k][i] for k in sources), 2) for i in range(4)]
    bs["cash"] = [round(tot[i] - sum(bs[k][i] for k in apps_ex_cash), 2) for i in range(4)]
    assert all(c > 0 for c in bs["cash"]), bs["cash"]
    bs["_total"] = tot
    return bs


def _header(ws, title: str, unit: str, cols: list[str], note_col: bool = False):
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([unit])
    ws["A2"].font = Font(italic=True)
    ws.append([])
    ws.append(["Particulars"] + (["Note"] if note_col else []) + cols)
    for c in ws[4]:
        c.font, c.fill, c.alignment = BOLD, FILL, Alignment(horizontal="center")
    ws.column_dimensions["A"].width = 46
    for col in "BCDEFGH":
        ws.column_dimensions[col].width = 14


def _row(ws, label, vals=None, bold=False, note=None, note_col=False):
    ws.append([label] + ([note] if note_col else []) + ([round(v, 2) for v in vals] if vals else []))
    if bold:
        for c in ws[ws.max_row]:
            c.font = BOLD
    for c in ws[ws.max_row][(2 if note_col else 1):]:
        c.number_format = '#,##0.00;(#,##0.00)'


# ------------------------------------------------------------------- notes to accounts (Rs lakh)
# Each note adds up to its face line, except Note 14 in FY 2023-24 (planted: the note is 10 short).
NOTES = [
    ("5", "Depreciation and amortisation expense", [
        ("Depreciation on property, plant and equipment", [362.0, 390.0, 428.0, 470.0]),
        ("Amortisation of intangible assets", [18.0, 20.0, 22.0, 25.0])]),
    ("6", "Finance costs", [
        ("Interest on term loans", [150.0, 130.0, 108.0, 85.0]),
        ("Interest on working capital loans", [48.0, 47.0, 45.0, 43.0]),
        ("Bank charges", [12.0, 13.0, 12.0, 12.0])]),
    ("12", "Other current liabilities", [
        ("Statutory dues payable", [62.0, 70.0, 78.0, 85.0]),
        ("Salary and wages payable", [88.0, 95.0, 104.0, 112.0]),
        ("Expenses payable", [70.0, 78.0, 86.0, 95.0]),
        ("Advances from customers", [55.0, 58.0, 62.0, 68.0]),
        ("Creditors for capital goods", [35.0, 39.0, 45.0, 50.0])]),
    ("14", "Sundry debtors", [
        ("Outstanding for more than six months", [180.0, 210.0, 240.0, 260.0]),
        ("Others", [1870.0, 2110.0, 2360.0, 2630.0])]),
    ("15", "Loans and advances", [
        ("Advance tax (net of provision)", [70.0, 75.0, 80.0, 85.0]),
        ("Prepaid expenses", [38.0, 42.0, 46.0, 50.0]),
        ("Advances to suppliers", [80.0, 88.0, 96.0, 104.0]),
        ("Loans to employees", [32.0, 35.0, 38.0, 41.0])]),
    ("16", "Other current assets", [
        ("Unbilled revenue", [40.0, 45.0, 50.0, 55.0]),
        ("Interest accrued on deposits", [12.0, 13.0, 14.0, 15.0]),
        ("Export incentives receivable", [38.0, 42.0, 46.0, 50.0])]),
]
FACE_NOTE = {"Depreciation": "5", "Interest and finance charges": "6", "Other current liabilities": "12",
             "Sundry debtors": "14", "Loans and advances": "15", "Other current assets": "16"}


def make_financials(out: Path) -> Path:
    d, bs = pnl(), balance_sheet()
    wb = Workbook()
    ws = wb.active
    ws.title = "P&L"
    _header(ws, "Nimbus Polymers Pvt Ltd - Profit & Loss Statement", "(Rs. in lakhs)", HEAD, note_col=True)
    _row(ws, "Sales (net of GST)", d["sales"], note=FACE_NOTE.get("Sales (net of GST)"), note_col=True)
    _row(ws, "Export incentives", d["export_inc"], note=FACE_NOTE.get("Export incentives"), note_col=True)
    _row(ws, "Raw material consumed", d["rm"], note=FACE_NOTE.get("Raw material consumed"), note_col=True)
    _row(ws, "(Increase)/decrease in stock", d["stock"], note=FACE_NOTE.get("(Increase)/decrease in stock"), note_col=True)
    _row(ws, "Salaries, wages and bonus", d["salaries"], note=FACE_NOTE.get("Salaries, wages and bonus"), note_col=True)
    _row(ws, "Power and fuel", d["power"], note=FACE_NOTE.get("Power and fuel"), note_col=True)
    _row(ws, "Freight outward", d["freight"], note=FACE_NOTE.get("Freight outward"), note_col=True)
    _row(ws, "Administrative and selling expenses", d["admin"], note=FACE_NOTE.get("Administrative and selling expenses"), note_col=True)
    _row(ws, "EBITDA", d["ebitda"], bold=True, note=FACE_NOTE.get("EBITDA"), note_col=True)
    _row(ws, "Depreciation", d["dep"], note=FACE_NOTE.get("Depreciation"), note_col=True)
    _row(ws, "Other income", d["other_income"], note=FACE_NOTE.get("Other income"), note_col=True)
    _row(ws, "Interest and finance charges", d["interest"], note=FACE_NOTE.get("Interest and finance charges"), note_col=True)
    _row(ws, "Profit before tax", d["pbt"], bold=True, note=FACE_NOTE.get("Profit before tax"), note_col=True)
    _row(ws, "Provision for tax - current", d["cur_tax"], note=FACE_NOTE.get("Provision for tax - current"), note_col=True)
    _row(ws, "Deferred tax charge", d["def_tax"], note=FACE_NOTE.get("Deferred tax charge"), note_col=True)
    _row(ws, "Profit after tax", d["pat"], bold=True, note=FACE_NOTE.get("Profit after tax"), note_col=True)
    ws.append([])
    ws.append(["Source: audited financial statements; regrouped by management. Synthetic data for testing."])

    ws = wb.create_sheet("Balance Sheet")
    _header(ws, "Nimbus Polymers Pvt Ltd - Balance Sheet as at 31 March", "(Rs. in lakhs)", HEAD, note_col=True)
    _row(ws, "SOURCES OF FUNDS", bold=True, note=FACE_NOTE.get("SOURCES OF FUNDS"), note_col=True)
    _row(ws, "Share capital", bs["share_capital"], note=FACE_NOTE.get("Share capital"), note_col=True)
    _row(ws, "Reserves & surplus", bs["reserves"], note=FACE_NOTE.get("Reserves & surplus"), note_col=True)
    _row(ws, "Shareholders' funds", [a + b for a, b in zip(bs["share_capital"], bs["reserves"])], bold=True, note=FACE_NOTE.get("Shareholders' funds"), note_col=True)
    _row(ws, "Term loans from banks", bs["term_loans"], note=FACE_NOTE.get("Term loans from banks"), note_col=True)
    _row(ws, "Deferred tax liability (net)", bs["dtl"], note=FACE_NOTE.get("Deferred tax liability (net)"), note_col=True)
    _row(ws, "Provision for gratuity", bs["gratuity"], note=FACE_NOTE.get("Provision for gratuity"), note_col=True)
    _row(ws, "Working capital loans (cash credit)", bs["cash_credit"], note=FACE_NOTE.get("Working capital loans (cash credit)"), note_col=True)
    _row(ws, "Sundry creditors", bs["creditors"], note=FACE_NOTE.get("Sundry creditors"), note_col=True)
    _row(ws, "Other current liabilities", bs["other_cl"], note=FACE_NOTE.get("Other current liabilities"), note_col=True)
    _row(ws, "Provision for tax", bs["tax_prov"], note=FACE_NOTE.get("Provision for tax"), note_col=True)
    _row(ws, "Total sources of funds", bs["_total"], bold=True, note=FACE_NOTE.get("Total sources of funds"), note_col=True)
    ws.append([])
    _row(ws, "APPLICATION OF FUNDS", bold=True, note=FACE_NOTE.get("APPLICATION OF FUNDS"), note_col=True)
    _row(ws, "Net fixed assets", bs["fixed_assets"], note=FACE_NOTE.get("Net fixed assets"), note_col=True)
    _row(ws, "Capital work in progress", bs["cwip"], note=FACE_NOTE.get("Capital work in progress"), note_col=True)
    _row(ws, "Security deposits", bs["deposits"], note=FACE_NOTE.get("Security deposits"), note_col=True)
    _row(ws, "Inventories", bs["inventories"], note=FACE_NOTE.get("Inventories"), note_col=True)
    _row(ws, "Sundry debtors", bs["debtors"], note=FACE_NOTE.get("Sundry debtors"), note_col=True)
    _row(ws, "Cash and bank balances", bs["cash"], note=FACE_NOTE.get("Cash and bank balances"), note_col=True)
    _row(ws, "Loans and advances", bs["advances"], note=FACE_NOTE.get("Loans and advances"), note_col=True)
    _row(ws, "Other current assets", bs["other_ca"], note=FACE_NOTE.get("Other current assets"), note_col=True)
    _row(ws, "Total application of funds", bs["_total"], bold=True, note=FACE_NOTE.get("Total application of funds"), note_col=True)

    ws = wb.create_sheet("Notes")
    _header(ws, "Nimbus Polymers Pvt Ltd - Notes to the financial statements", "(Rs. in lakhs)", HEAD)
    for num, title, lines in NOTES:
        ws.append([])
        _row(ws, f"{num}. {title}", bold=True)
        for label, vals in lines:
            _row(ws, label, vals)
        _row(ws, "Total", [sum(v[i] for _, v in lines) for i in range(4)], bold=True)

    p = out / "Nimbus_Financials_FY22-FY25.xlsx"
    wb.save(p)
    return p


def make_projections(out: Path) -> Path:
    years = [f"FY {2025 + i}-{26 + i} (P)" for i in range(5)]
    growth = [0.13, 0.14, 0.12, 0.10, 0.09]
    sales, s = [], pnl()["sales"][-1]
    for g in growth:
        s *= 1 + g
        sales.append(s)
    cr = lambda xs: [x / 100 for x in xs]           # lakh -> crore
    rows = {
        "Revenue from operations": sales,
        "Export incentives": [x * 0.0125 for x in sales],
        "Material cost": [x * 0.535 for x in sales],
        "Employee cost": [x * 0.104 for x in sales],
        "Other expenses": [x * 0.148 for x in sales],
    }
    rows["EBITDA"] = [rows["Revenue from operations"][i] + rows["Export incentives"][i] - rows["Material cost"][i]
                      - rows["Employee cost"][i] - rows["Other expenses"][i] for i in range(5)]
    rows["Depreciation"] = [x * 0.035 for x in sales]
    rows["Finance cost"] = [115.0, 90.0, 65.0, 45.0, 30.0]
    rows["Profit before tax"] = [rows["EBITDA"][i] - rows["Depreciation"][i] - rows["Finance cost"][i]
                                 for i in range(5)]
    rows["Tax"] = [x * TAX_RATE for x in rows["Profit before tax"]]
    rows["Profit after tax"] = [rows["Profit before tax"][i] - rows["Tax"][i] for i in range(5)]

    wb = Workbook()
    ws = wb.active
    ws.title = "Projections"
    _header(ws, "Nimbus Polymers - Management Projections FY26-FY30", "(Rs. in crore)", years)
    for label, vals in rows.items():
        _row(ws, label, cr(vals), bold=label in ("EBITDA", "Profit before tax", "Profit after tax"))
    ws.append([])
    ws.append(["Key assumptions: volume growth from new extrusion line (FY27); RM prices flat in real terms."])
    p = out / "Nimbus_Management_Projections_FY26-FY30.xlsx"
    wb.save(p)
    return p


def make_order_book(out: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Order Book Sep-25"
    ws.append(["Open order book as at 30 September 2025 (Rs. in lakhs)"])
    ws.append(["Customer", "PO number", "Order date", "Order value", "Executed", "Unexecuted"])
    for c in ws[2]:
        c.font = BOLD
    data = [("Customer A01", 1800, 950), ("Customer A02", 1250, 400), ("Customer B07", 900, 620),
            ("Customer C11", 640, 120), ("Customer D03", 480, 300), ("Others (14 customers)", 1150, 700)]
    for i, (cust, val, done) in enumerate(data, 1):
        ws.append([cust, f"PO-25-{i:04d}", f"2025-0{(i % 8) + 1}-15", val, done, val - done])
    ws.column_dimensions["A"].width = 26
    p = out / "Nimbus_Order_Book_Sep-2025.xlsx"
    wb.save(p)
    return p


# ------------------------------------------------------------------------------------- deal documents
def spa_pages() -> list[list[str]]:
    return [[
        "SHARE PURCHASE AGREEMENT",
        "SYNTHETIC DOCUMENT FOR SOFTWARE TESTING - NOT A REAL TRANSACTION",
        "",
        "This Agreement is executed on 12 August 2025 (the Execution Date) between:",
        "(1) Orion Industrial Holdings Ltd, a company incorporated in India (the Purchaser);",
        "(2) P. Sample Family Trust and Q. Demo Ventures LLP (together, the Sellers); and",
        "(3) Nimbus Polymers Pvt Ltd, a company incorporated in India (the Company).",
        "",
        "1. DEFINITIONS",
        "1.1 In this Agreement:",
        "Closing Date means 30 September 2025.",
        "Locked Box Date means 31 March 2025, the date of the Locked Box Accounts.",
        "Sale Shares means 5,000,000 equity shares of the Company, representing 100% of the issued",
        "and paid-up equity share capital of the Company.",
        "FY27 Revenue means the audited revenue from operations of the Company for the financial year",
        "ending 31 March 2027.",
        "",
        "2. SALE AND PURCHASE",
        "2.1 The Sellers shall sell and the Purchaser shall purchase the Sale Shares with effect from the",
        "Closing Date, free from all Encumbrances.",
    ], [
        "3. CONSIDERATION",
        "3.1 The consideration for the Sale Shares shall comprise the Upfront Cash Consideration, the Share",
        "Consideration, the Deferred Consideration and the Earn-out Consideration (if any).",
        "3.2 Upfront Cash Consideration. On the Closing Date the Purchaser shall pay INR 2,150,000,000",
        "(Indian Rupees two hundred and fifteen crore) in cash to the Sellers.",
        "3.3 Holdback. Out of the Upfront Cash Consideration, the Purchaser shall retain INR 150,000,000",
        "(the Holdback Amount) for twelve (12) months as security for Warranty claims.",
        "3.4 Share Consideration. On the Closing Date the Purchaser shall allot to the Sellers 1,500,000",
        "equity shares of the Purchaser having an agreed value of INR 200,000,000.",
        "3.5 Deferred Consideration. The Purchaser shall pay INR 250,000,000 to the Sellers on",
        "30 September 2026.",
        "3.6 Earn-out Consideration. The Purchaser shall pay the Sellers up to INR 400,000,000 if FY27",
        "Revenue exceeds INR 1,800,000,000, calculated pro rata between FY27 Revenue of",
        "INR 1,800,000,000 (nil) and INR 2,000,000,000 (full amount), payable by 31 August 2027.",
        "",
        "4. LOCKED BOX",
        "4.1 The consideration is fixed by reference to the Locked Box Accounts. There shall be no",
        "completion accounts or post-closing price adjustment, other than for Leakage.",
        "4.2 The Sellers shall pay to the Purchaser an amount equal to any Leakage occurring between the",
        "Locked Box Date and the Closing Date.",
    ], [
        "7. KEY EMPLOYEES",
        "7.1 The Purchaser shall pay a retention bonus of INR 50,000,000 to the Managing Director of the",
        "Company on the second anniversary of the Closing Date, provided that he remains employed by",
        "the Company on that date.",
        "",
        "9. NON-COMPETE",
        "9.1 Each Seller undertakes that for five (5) years from the Closing Date it shall not carry on or",
        "be interested in any business in India that competes with the business of the Company, and",
        "shall not solicit any employee or customer of the Company.",
        "",
        "14. GOVERNING LAW",
        "14.1 This Agreement is governed by the laws of India. Courts at Pune have exclusive jurisdiction.",
        "",
        "IN WITNESS WHEREOF the Parties have executed this Agreement on the Execution Date.",
    ]]


def funds_flow_pages() -> list[list[str]]:
    return [[
        "FUNDS FLOW STATEMENT",
        "SYNTHETIC DOCUMENT FOR SOFTWARE TESTING - NOT A REAL TRANSACTION",
        "Acquisition of Nimbus Polymers Pvt Ltd by Orion Industrial Holdings Ltd",
        "Closing Date: 30 September 2025",
        "",
        "1. Payments at Closing",
        "1.1 Upfront Cash Consideration under clause 3.2 of the SPA: INR 2,150,000,000",
        "1.2 Less Holdback Amount retained by the Purchaser: INR 150,000,000",
        "1.3 Net cash paid to the Sellers on 30 September 2025: INR 2,000,000,000",
        "1.4 Share Consideration: 1,500,000 Purchaser shares allotted on 30 September 2025",
        "",
        "2. Payments after Closing",
        "2.1 Holdback Amount release date: 30 September 2026, subject to Warranty claims",
        "2.2 Deferred Consideration of INR 250,000,000 due on 30 September 2026",
        "2.3 Earn-out Consideration, if any, due by 31 August 2027",
        "",
        "3. Seller split",
        "3.1 P. Sample Family Trust 60% and Q. Demo Ventures LLP 40% of each payment.",
    ]]


README = """FRESH CASE - Nimbus Polymers Pvt Ltd acquired by Orion Industrial Holdings Ltd
(synthetic, invented for testing - not a real company or transaction)

HOW TO RUN IT
1. In the app, click "+ New deal". Name: Nimbus Polymers. Client: nimbus. Target: Nimbus Polymers Pvt Ltd.
   Acquirer: Orion Industrial Holdings Ltd. Standard: Ind AS 103. Base unit: Rs million. Leave the
   valuation date empty (the SPA Reader suggests it).
2. Upload all files in this folder (drag them onto the Files box). Check the tag on each:
     Nimbus_Financials_FY22-FY25.xlsx            Client data
     Nimbus_Management_Projections_FY26-FY30.xlsx Client data
     Nimbus_Order_Book_Sep-2025.xlsx             Client data
     Nimbus_SPA.pdf                              SPA
     Nimbus_SPA.docx                             Other   (same agreement; only one SPA is read)
     Nimbus_Funds_Flow_Statement.pdf             Deal document
3. Click "Run all agents". Answer the questions, then download the workbook.

WHAT YOU SHOULD SEE (all in Rs million)
Data Entry
- Units detected: P&L and balance sheet in Rs lakh, projections in Rs crore; all converted to Rs million.
- Actuals FY22A-FY25A, projections FY26E-FY30E.
- FY25A Revenue Segment 1 {rev:,.1f} (sales + export incentives); EBITDA {ebitda:,.1f}; profit after tax {pat:,.2f}.
- Power and fuel, freight outward and administrative expenses all land in Other expenses.
- Balance sheet balances in every year; FY25A total assets {tot:,.2f} ({tot_lakh:,.2f} lakh).
- Order book recognised as a supporting schedule (not read as financials).
- Notes to accounts (Notes sheet) split face lines into GT's rows, e.g. Note 12 Other current liabilities ->
  Salary payables, Accrued Expenses (expenses payable), Unearned revenues (advances from customers) and
  Other current liabilities (statutory dues, capital creditors); Note 15 Loans and advances -> Advance Tax,
  Prepaid Expenses, Short-term Loans and Advances, Loan Receivables; Note 5 splits depreciation from
  amortisation of intangibles.
- Planted error: Note 14 (Sundry debtors) is 10 lakh short in FY 2023-24 -> a question; the face amount is
  kept for that year and the note lines are used for the other years.
SPA Reader
- Closing date 30 September 2025 -> suggested valuation date. 100% acquired. Locked box.
- Upfront cash 2,150.0 (holdback 150.0 is inside it, not added), shares 200.0, deferred 250.0
  due 30 September 2026 -> total excluding contingent consideration 2,600.0.
- Earn-out up to 400.0 on FY27 revenue: flagged, fair value needed (not added).
- Retention bonus 50.0 should NOT be consideration (post-combination remuneration): expect it as an
  open point / question.
- Non-compete: Sellers, five years.
"""


def make(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = [make_financials(out), make_projections(out), make_order_book(out)]
    p = out / "Nimbus_SPA.pdf"
    write_pdf(p, spa_pages())
    paths.append(p)
    p = out / "Nimbus_SPA.docx"
    write_docx(p, spa_pages())
    paths.append(p)
    p = out / "Nimbus_Funds_Flow_Statement.pdf"
    write_pdf(p, funds_flow_pages())
    paths.append(p)
    p = out / "README.txt"
    d, bs = pnl(), balance_sheet()
    p.write_text(README.format(rev=(d["sales"][-1] + d["export_inc"][-1]) / 10, ebitda=d["ebitda"][-1] / 10, pat=d["pat"][-1] / 10,
                               tot=bs["_total"][-1] / 10, tot_lakh=bs["_total"][-1]), encoding="utf-8")
    paths.append(p)
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "fixtures" / "synthetic" / "fresh_case"))
    a = ap.parse_args(argv)
    for p in make(Path(a.out)):
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
