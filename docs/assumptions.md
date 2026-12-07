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
