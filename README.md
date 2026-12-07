# PPA Workbench

Multi-agent assistant that fills GT's PPA template from client files. Spec: `CLAUDE.md`.
Sprint plan: `KICKOFF_PROMPT.md`.

## Dev machine (macOS/Linux)

```sh
./run.sh                      # creates .venv on first run, installs deps, serves http://127.0.0.1:8000
.venv/bin/python -m pytest -q
.venv/bin/python -m ppa.llm.selftest      # one real model call (~$0.01)
git config core.hooksPath .githooks   # once per clone: enables the data guard
```

Needs Python 3.11+ (on this Mac: `PYTHON=~/.local/bin/python3.13 ./run.sh`).

## GT laptop (Windows, Command Prompt)

1. Clone with the read-only token. Copy `.env.example` to `local\.env`; set `LLM_PROVIDER=claude_code`,
   `CLAUDE_CODE_PATH` if `claude` is not on PATH, `RECALC_BACKEND=xlwings`, and `HTTPS_PROXY`/`CA_BUNDLE` if needed.
2. Double-click `run.bat` (or run it from Command Prompt). No PowerShell, no Docker, no Node.
3. Check model access (one tiny call, prints cost and latency):
   `.venv\Scripts\python.exe -m ppa.llm.selftest`
4. Open http://127.0.0.1:8000, create a deal and upload the client files. Real files stay under `data\` (gitignored).
5. Code fixes made on the laptop: `git diff > data\patches\<yyyymmdd>-<topic>.patch`, then carry the patch back.

## Where things live

| Path | What |
|---|---|
| `app/` | FastAPI + Jinja2 + vendored HTMX UI |
| `ppa/agents/` | the ten agents (`registry.py`); Sprint 1 builds `data_entry`, `spa_reader` |
| `ppa/orchestrator/` | dependency graph (from reads/writes) and runner |
| `ppa/state/` | deal-state models and JSON store under `data/runs/<deal>/` |
| `ppa/intake/` | profiler/classifier (mapper, normaliser, reconcile in Step 4) |
| `config/` → `local/` | tracked defaults, overridden by the gitignored laptop overlay |
