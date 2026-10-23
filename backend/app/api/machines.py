from fastapi import APIRouter, Depends, Request

from ..deps import get_current_user
from ..schemas import MachineInfo

router = APIRouter(tags=["machines"])


@router.get("/machines", response_model=list[MachineInfo])
def machines(request: Request, user: dict = Depends(get_current_user)):
    return request.app.state.registry.list_info()


@router.get("/health")
def health(request: Request):
    return {"status": "ok", "machines_loaded": len(request.app.state.registry)}
