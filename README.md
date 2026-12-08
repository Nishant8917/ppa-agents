# PPA Workbench

Multi-agent assistant that fills GT's PPA template from client files. Spec: `CLAUDE.md`.
Built and ready to vet: **Data Entry** and **SPA Reader**. The other nine agents are specified
(`ppa/agents/specs.py`) but not built yet.

## Dev machine (macOS/Linux)

```sh
./run.sh                      # creates .venv on first run, installs deps, serves http://127.0.0.1:8000
.venv/bin/python -m pytest -q
.venv/bin/python -m ppa.llm.selftest      # one real model call (~$0.01)
git config core.hooksPath .githooks   # once per clone: enables the data guard
```

Needs Python 3.11+ (on this Mac: `PYTHON=~/.local/bin/python3.13 ./run.sh`).

## GT laptop (Windows, Command Prompt)

Coding agent on the laptop: start with `docs/LAPTOP_HANDOFF.md`.

**Get the code** (either way):
- `git clone <repo url>` (preferred: lets you `git pull` updates and export patches), or
- on GitHub, **Code → Download ZIP**, then extract it to e.g. `C:\Users\<you>\ppa-agents`.
  (A ZIP has no git history: to update, download a fresh ZIP and copy your `local\` and `data\` folders across.)

**Set up**
1. Copy `.env.example` to `local\.env`; set `LLM_PROVIDER=claude_code`, `CLAUDE_CODE_PATH` if `claude` is not
   on PATH, `RECALC_BACKEND=xlwings`, and `HTTPS_PROXY`/`CA_BUNDLE` if needed.
2. Double-click `run.bat` (or run it from Command Prompt). No PowerShell, no Docker, no Node.
3. Check model access (one tiny call, prints cost and latency): `.venv\Scripts\python.exe -m ppa.llm.selftest`
4. Open http://127.0.0.1:8000.

**Scanned PDFs**: `run.bat` also installs optional OCR (`requirements-ocr.txt`). If that fails behind the proxy,
the app still runs; scanned SPAs then ask for a text version. Turn OCR off with `OCR=off` in `local\.env`.

**Create a deal**: only the name is required. Set *Client* to a short code (mapping fixes are remembered per
code), *Base unit* to the unit GT's FSA uses, and leave *Valuation date* blank if unknown (the SPA Reader suggests it).

**Vet the two agents**
1. Warm-up on fictional data: create a deal and upload everything in `fixtures\synthetic\fresh_case\`
   (expected results in its `README.txt`), or use the demo buttons on the home page.
2. Real case: create a deal, upload the client files **and GT's blank FSA template** (tag it "GT template"),
   plus the SPA (tag "SPA"). Click **Run all agents**, answer the questions, download the workbook and compare it
   with GT's filled version.
3. Real files stay under `data\` (gitignored). Note what is wrong; mapping fixes saved in the UI are remembered
   per client.
4. Code fixes made on the laptop: `git diff > data\patches\<yyyymmdd>-<topic>.patch`, then carry the patch back
   (never include client names or numbers in a patch).

**Agent Tracker workbook**: `.venv\Scripts\python.exe -m ppa.tools.agent_tracker --out data\Agent_Tracker.xlsx`
regenerates it from the code (one sheet per agent, I/O mapping, external inputs).

## Where things live

| Path | What |
|---|---|
| `app/` | FastAPI + Jinja2 + vendored HTMX UI |
| `ppa/agents/` | eleven agents (`specs.py` = responsibilities/inputs/outputs; `data_entry`, `spa_reader` built) |
| `ppa/orchestrator/` | dependency graph (from reads/writes) and runner |
| `ppa/state/` | deal-state models and JSON store under `data/runs/<deal>/` |
| `ppa/intake/` | profiler, classifier, table extraction, mapper, units, reconciliation, document text |
| `ppa/tools/` | `structure_dump`, `agent_tracker`, `make_synthetic`, `make_fresh_case`, `data_guard` |
| `config/` → `local/` | tracked defaults, overridden by the gitignored laptop overlay |
