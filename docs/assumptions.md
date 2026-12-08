# Assumptions

Conventions chosen where GT's practice was not yet confirmed. Each is configurable or easy to change.

## Agent workflow (from GT's master-sheet structure, Dec 2026)

- **Eleven agents, not ten.** Earn-out valuation (Consideration, Earnout and its discount-rate workpapers)
  had no owner, and the DCF's IRR is solved against total consideration including the earn-out. Added
  `consideration_fv` (CLAUDE.md 8.11).
- **RFR runs before MPEEM.** Customer relationships carry a brand contributory asset charge at the
  post-tax royalty rate, so `mpeem` reads `intangibles.rfr`.
- **Earn-out discount rates come from WACC/Ke, not the IRR.** This breaks the potential circularity
  (IRR needs consideration at FV). If GT derives them from the IRR, a second pass is needed.
- **Assembled workforce and contributory asset charges belong to MPEEM.** They are used only as charges
  against CR/CC; the workforce stays in goodwill.
- **Data Entry only inventories supporting schedules** (customer list, order book, headcount, fixed asset
  register); the consuming agent parses them, so nothing is processed twice.
- **Single tax rate source:** `wacc.capital_structure.tax_rate`, analyst-confirmed, read by DCF, RFR, MPEEM.
- **Non-compete (with-and-without)** has no owning agent yet; analyst enters the value until agreed.
- **No DTL line in the allocation** in GT's sheet: Assembly follows the template, not CLAUDE.md's default.

## FSA layout (from screenshots of GT's populated FSA template, 8 Dec 2026)
- `config/fsa_line_items.yaml` follows GT's FSA-PL and FSA -BS row order and wording; the generated workbook
  reproduces GT's layout (header band on row 10, labels in column B, BS rows 11–79, BS Check on row 79).
- Client revenue goes to **Revenue Segment 1**; "other operating income" folds into it (GT has no separate row).
  Segments 2/3 are filled only when the analyst re-maps lines in the UI.
- Operating expenses are written **negative** on FSA-PL (GT's EBITDA = Total Revenue + Total Expenses);
  depreciation, finance cost and tax are written positive. Verify with `structure_dump` on the real template.
- Total D&A goes to **Depreciation on PPE** and total finance cost to **Finance Cost other than ROU**; ROU
  depreciation/interest stay blank unless the client splits them (EBITDA pre/post Ind AS then differ).
- Net deferred tax goes to **DTL** (a credit appears negative); DTA is left for the analyst.
- Exceptional items have no GT row: kept so the client's PBT reconciles, and listed as "no template row".
- Other bank balances / fixed deposits fold into **Cash and cash equivalents**.
- A file that gives only a total (e.g. one "Tax" line, or only "Total expenses") is carried on that total's
  main input line (Current tax / Other expenses) so the statements still add up; the cell comment says so.
- Expense detail rows between Total Revenue and EBITDA are not visible on GT's screenshots; the generic
  Schedule III lines are used until the real template's hidden rows are dumped.
