from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..deps import get_current_user
from ..schemas import MachineInfo

router = APIRouter(tags=["machines"])


@router.get("/machines", response_model=list[MachineInfo])
def machines(
    request: Request,
    model_type: Literal["lstm_autoencoder", "omnianomaly"] = Query("lstm_autoencoder"),
    user: dict = Depends(get_current_user),
):
    return request.app.state.registry.list_info(model_type)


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
