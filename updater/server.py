"""Standalone FastAPI app for the GemMiner content updater.

Run with:  python -m updater serve
Default:   http://127.0.0.1:8016/
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import __version__
from .engine import Updater, UpdaterError

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    updater: Updater | None = None,
    *,
    root: Path | str | None = None,
    manifest=None,
    state_dir: Path | str | None = None,
    rollback_dir: Path | str | None = None,
) -> FastAPI:
    app = FastAPI(
        title="GemMiner Content Updater",
        version=__version__,
        description="Standalone check, selective apply and rollback service for GemMiner content.",
    )
    app.state.updater = updater or Updater(
        root=root, manifest=manifest, state_dir=state_dir, rollback_dir=rollback_dir
    )

    def get_updater() -> Updater:
        return app.state.updater

    def _text(payload: dict[str, Any] | None, key: str) -> str | None:
        if not payload:
            return None
        value = payload.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise HTTPException(400, f"{key} must be a string")
        value = value.strip()
        return value or None

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/static/{asset:path}")
    def static_asset(asset: str) -> FileResponse:
        candidate = (STATIC_DIR / asset).resolve()
        if STATIC_DIR.resolve() not in candidate.parents or not candidate.is_file():
            raise HTTPException(404, "Asset not found")
        return FileResponse(candidate)

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        return get_updater().status()

    @app.post("/api/check")
    def api_check(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        updater = get_updater()
        source_path = _text(payload, "source_path")
        patchtable = _text(payload, "patchtable")
        bundle = _text(payload, "bundle")
        client = _text(payload, "client")
        try:
            return updater.check(
                source_path=source_path,
                patchtable=patchtable,
                bundle=bundle,
                client=client,
            )
        except UpdaterError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/apply")
    def api_apply(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        updater = get_updater()
        plan_id = _text(payload, "plan_id")
        try:
            return updater.apply(plan_id)
        except UpdaterError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/rollbacks")
    def api_rollbacks() -> dict[str, Any]:
        return {"rollbacks": get_updater().list_rollbacks()}

    @app.post("/api/rollback")
    def api_rollback(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        updater = get_updater()
        run_id = _text(payload, "run_id")
        if not run_id:
            raise HTTPException(400, "run_id is required")
        try:
            return updater.restore(run_id)
        except UpdaterError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/discard")
    def api_discard(payload: dict[str, Any] | None = Body(default=None)) -> dict[str, Any]:
        updater = get_updater()
        plan_id = _text(payload, "plan_id")
        try:
            return updater.discard_plan(plan_id)
        except UpdaterError as exc:
            raise HTTPException(400, str(exc)) from exc

    return app
