from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..deps import get_current_user
from ..schemas import MachineInfo, StreamSourceResponse

router = APIRouter(tags=["machines"])


@lru_cache(maxsize=4)
def _load_test_rows(path_str: str, _mtime_ns: int) -> tuple[tuple[float, ...], ...]:
    lines = Path(path_str).read_text(encoding="utf-8-sig").splitlines()
    return tuple(tuple(float(v) for v in line.split(",")) for line in lines if line.strip())


@router.get("/machines", response_model=list[MachineInfo])
def machines(
    request: Request,
    model_type: Literal["lstm_autoencoder", "omnianomaly"] = Query("lstm_autoencoder"),
    user: dict = Depends(get_current_user),
):
    return request.app.state.registry.list_info(model_type)


@router.get("/stream-source", response_model=StreamSourceResponse)
def stream_source(
    request: Request,
    machine_id: str = Query(...),
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=500),
    user: dict = Depends(get_current_user),
):
    registry = request.app.state.registry
    if registry.get(machine_id) is None and registry.get(machine_id, "omnianomaly") is None:
        raise HTTPException(status_code=404, detail=f"Unknown machine '{machine_id}'")
    if Path(machine_id).name != machine_id:
        raise HTTPException(status_code=400, detail="Invalid machine_id")
    path = request.app.state.settings.smd_dir / "test" / f"{machine_id}.txt"
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"No stream dataset file found for '{machine_id}'")
    rows = _load_test_rows(str(path), path.stat().st_mtime_ns)
    total = len(rows)
    end = min(offset + limit, total)
    batch = [list(row) for row in rows[offset:end]] if offset < total else []
    return StreamSourceResponse(
        machine_id=machine_id,
        offset=offset,
        next_offset=end,
        total_rows=total,
        has_more=end < total,
        readings=batch,
    )


@router.get("/health")
def health(request: Request):
    # Liveness only: this remains green while the API process is running.
    return {"status": "ok", "machines_loaded": len(request.app.state.registry)}


@router.get("/ready")
def ready(request: Request):
    registry = request.app.state.registry
    loaded = len(registry)
    failures = len(registry.load_failures)
    if loaded == 0 or failures:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "machines_loaded": loaded,
                "artifact_failures": failures,
            },
        )
    return {"status": "ready", "machines_loaded": loaded, "artifact_failures": 0}
