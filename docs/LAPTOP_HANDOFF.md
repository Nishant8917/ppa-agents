# GT laptop session: start here

Brief for the coding agent running on the GT laptop. Read `CLAUDE.md` for the full spec. This file says what
is built today, what this session should do, and what to bring back. Case labels: **Case A** = completed
reference PPA master sheet, **Case B** = minimal inputs + GT's blank FSA template, **Case C** = full client
inputs. Real names stay on the laptop.

## 1. Current state (as of 8 Dec 2026)

| Area | Status |
|---|---|
| M0 scaffold, M1 state/Excel engine/tools, M3 UI | done; all tests pass on the dev machine (`pytest -q`) |
| **Data Entry** agent (M2) | built; vetted on synthetic data only |
| **SPA Reader** agent (M4, first half) | built; vetted on synthetic data only |
| Other nine agents | specified in `ppa/agents/specs.py` (inputs, outputs, checks), **not built** |
| `config/fsa_line_items.yaml` | **provisional** generic Schedule III list; must be replaced from GT's FSA template |
| `template_map.yaml` | only a synthetic example exists: `fixtures/synthetic/fsa_template/template_map.yaml` |

The UI shows only the two built agents (`PPA_VISIBLE_AGENTS=data_entry,spa_reader`, set `all` to see 11).

## 2. This session's goal

Vet Data Entry and SPA Reader on the real cases, using GT's blank FSA template. Don't build new agents in
this session.

### Step 1: environment (record in README if anything differs)
- `run.bat` creates `.venv` and starts the app; `.venv\Scripts\python.exe -m pytest -q` must pass.
- `local\.env`: `LLM_PROVIDER=claude_code`, `RECALC_BACKEND=xlwings` (or `none`), proxy/CA if needed.
- `.venv\Scripts\python.exe -m ppa.llm.selftest` should succeed (one tiny call).
- Warm-up: upload `fixtures\synthetic\fresh_case\*` into a new deal and check results against its `README.txt`.

### Step 2: map GT's FSA template (config only, no code)
1. `.venv\Scripts\python.exe -m ppa.tools.structure_dump data\templates\<GT FSA template>.xlsx --out data\dumps\fsa.json`
   gives sheet names, label column, period header row, input vs formula cells, and subtotal formulas (R1C1).
   It writes no numbers.
2. Write `local\template_map.yaml` in the same shape as the synthetic example:
   `template:` path, `fsa.pnl` and `fsa.bs` with `sheet`, `label_column`, `period_header_row`, and
   `row_labels:` only where GT's label differs from the catalogue label.
3. Write `local\fsa_line_items.yaml` from GT's actual rows (same keys as `config\fsa_line_items.yaml`:
   id, label, statement, section, is_subtotal, subtotal_formula, sign). Subtotals must mirror the template's
   formulas, so reconciliation matches what Excel computes.
4. Generic label variants go in `local\synonyms.yaml`. Client-specific ones are saved automatically to
   `data\clients\<client>\mappings.yaml` when the analyst fixes a mapping in the UI.

How the writer finds cells (`ppa/excel/writer.py`): rows by label (`row_labels` override, then catalogue
label, then synonyms), columns by period header. It refuses to write into formula cells and leaves yellow
`PENDING:` placeholders for gaps.

### Step 3: run Case B, then Case C
- Create a deal in the UI and upload the client files, the GT FSA template (role **GT template**), and the SPA
  (role **SPA**) plus any funds-flow or closing statement (role **Deal document**). Run all and answer questions.
- Check against GT's filled version:
  - Data Entry: units and periods detected, % of lines mapped, mapping errors, reconciliation questions raised,
    FSA tabs filled in the right rows and columns.
  - SPA Reader: every consideration component with its clause and quote, earn-out flagged and not valued,
    holdbacks not double counted, valuation date suggested.
- Optional: structure-dump Case A (`--out data\dumps\case_a.json`) and write a local `docs\case_a_tab_map.md`
  (keep it out of git), which feeds the next agents.

## 3. Rules that matter most here
- No client names, numbers, or line items in any tracked file, prompt, test, or patch. Real files stay in `data\`.
- Prefer config in `local\` over code changes. If code must change, make it generic and export it:
  `git diff > data\patches\<yyyymmdd>-<topic>.patch`, with a one-line summary in `data\patches\README.md`.
  (ZIP download, no git: copy the changed files into `data\patches\<topic>\` and describe the change.)
- The model never computes valuation numbers; it doesn't invent market data; it never overwrites GT formulas.
- Never use `--bare`, `--dangerously-skip-permissions`, or `--setting-sources`. A policy denial is reported,
  not retried with reworded content. No `.ps1` scripts.

## 4. What to bring back (no client data)
1. Patches in `data\patches\` plus their README.
2. A short findings note in plain words: what worked, what broke, mapping accuracy %, questions that were
   wrong or missing, anything the template does differently from `CLAUDE.md`.
3. Sanitised structural facts that are safe to share (e.g. "FSA BS label column C, periods on row 6,
   subtotal rows are formulas"), or a `--mask-labels` dump if GT allows it.
