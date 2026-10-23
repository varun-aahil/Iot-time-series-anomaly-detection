import time

from fastapi import APIRouter, Depends, HTTPException, Request

from ..deps import get_current_user
from ..timeutil import to_dt, to_epoch
from ..schemas import PredictRequest, PredictResponse, RowResult

router = APIRouter(tags=["inference"])


@router.post("/predict", response_model=PredictResponse)
def predict(body: PredictRequest, request: Request, user: dict = Depends(get_current_user)):
    started = time.perf_counter()
    settings = request.app.state.settings
    db = request.app.state.db

    detector = request.app.state.registry.get(body.machine_id)
    if detector is None:
        raise HTTPException(status_code=404, detail=f"Unknown machine '{body.machine_id}'")

    n = len(body.readings)
    if n > settings.max_rows_per_request:
        raise HTTPException(status_code=413, detail=f"At most {settings.max_rows_per_request} rows per request")
    if body.timestamps is not None and len(body.timestamps) != n:
        raise HTTPException(status_code=422, detail="timestamps needs one entry per reading row")

    try:
        outcomes = detector.process(body.readings, body.top_k, reset=body.reset)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))

    given = [to_epoch(t) for t in body.timestamps] if body.timestamps else None
    stamps = detector.assign_timestamps(n, settings.sample_interval_seconds, given)

    if body.persist:
        db.insert_readings(
            body.machine_id,
            [
                {
                    "ts": stamps[o["index"]],
                    "values": body.readings[o["index"]],
                    "raw_error": o["raw_error"],
                    "score": o["score"],
                    "thr_dynamic": o["threshold_dynamic"],
                    "thr_static": o["threshold_static"],
                    "is_anomaly": o["is_anomaly"],
                    "root_causes": o["root_causes"],
                }
                for o in outcomes
            ],
        )

    results = [RowResult(timestamp=to_dt(stamps[o["index"]]), **o) for o in outcomes]
    n_warmup = sum(1 for o in outcomes if o["status"] == "warming_up")
    return PredictResponse(
        machine_id=body.machine_id,
        n_rows=n,
        n_scored=n - n_warmup,
        n_warmup=n_warmup,
        n_anomalies=sum(1 for o in outcomes if o["is_anomaly"]),
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        results=results,
    )
