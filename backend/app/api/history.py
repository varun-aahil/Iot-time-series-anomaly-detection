from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..deps import get_current_user
from ..timeutil import to_dt, to_epoch
from ..incidents import build_incidents
from ..schemas import HistoryResponse

router = APIRouter(tags=["history"])


@router.get("/history", response_model=HistoryResponse)
def history(
    request: Request,
    machine_id: str = Query(...),
    model_type: Literal["lstm_autoencoder", "omnianomaly"] = "lstm_autoencoder",
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
    after_id: Optional[int] = Query(None, ge=0, description="only rows newer than this id (for live polling)"),
    limit: int = Query(500, ge=1, le=5000),
    only_anomalies: bool = False,
    include_values: bool = True,
    user: dict = Depends(get_current_user),
):
    state = request.app.state
    if state.registry.get(machine_id, model_type) is None:
        raise HTTPException(status_code=404, detail=f"Unknown machine '{machine_id}'")

    t0 = to_epoch(start) if start else None
    t1 = to_epoch(end) if end else None

    rows = state.db.fetch_readings(machine_id, t0, t1, after_id, limit, only_anomalies, model_type)
    scan = state.db.fetch_incident_rows(machine_id, t0, t1, state.settings.incident_scan_limit, model_type)
    incidents = build_incidents(scan, state.settings.incident_gap_rows)

    readings = [
        {
            "id": r["id"],
            "model_type": r["model_type"],
            "timestamp": to_dt(r["ts"]),
            "values": r["values"] if include_values else None,
            "raw_error": r["raw_error"],
            "score": r["score"],
            "threshold_dynamic": r["thr_dynamic"],
            "threshold_static": r["thr_static"],
            "is_anomaly": r["is_anomaly"],
            "root_causes": r["root_causes"],
        }
        for r in rows
    ]
    incident_out = [
        {
            "id": i["id"],
            "start": to_dt(i["start_ts"]),
            "end": to_dt(i["end_ts"]),
            "duration_seconds": i["end_ts"] - i["start_ts"],
            "n_points": i["n_points"],
            "peak_score": i["peak_score"],
            "peak_time": to_dt(i["peak_ts"]),
            "top_sensors": i["top_sensors"],
        }
        for i in incidents
    ]
    return {
        "machine_id": machine_id,
        "model_type": model_type,
        "count": len(readings),
        "last_id": rows[-1]["id"] if rows else after_id,
        "readings": readings,
        "incidents": incident_out,
    }
