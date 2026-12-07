"""FastAPI app. Start with run.sh / run.bat, or: python -m ppa serve"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.routes import deals, files, review
from app.web import APP_DIR

app = FastAPI(title="PPA Workbench", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")
app.include_router(deals.router)
app.include_router(files.router)
app.include_router(review.router)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}
