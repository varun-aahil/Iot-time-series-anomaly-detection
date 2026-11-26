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

    registry = request.app.state.registry
    if registry.get(body.machine_id) is None and registry.get(body.machine_id, "omnianomaly") is None:
        raise HTTPException(status_code=404, detail=f"Unknown machine '{body.machine_id}'")
    detector = registry.get(body.machine_id, body.model_type)
    if detector is None:
        raise HTTPException(status_code=409, detail=f"{body.model_type} is not trained for '{body.machine_id}'")

    n = len(body.readings)
    if n > settings.max_rows_per_request:
        raise HTTPException(status_code=413, detail=f"At most {settings.max_rows_per_request} rows per request")
    if body.timestamps is not None and len(body.timestamps) != n:
        raise HTTPException(status_code=422, detail="timestamps needs one entry per reading row")

    given = [to_epoch(t) for t in body.timestamps] if body.timestamps else None
    if given is not None and any(right <= left for left, right in zip(given, given[1:])):
        raise HTTPException(status_code=422, detail="timestamps must be strictly increasing")

    try:
        # Keep one machine's state, timestamps, and stored rows in request order. If
        # inference or the SQLite write fails, restore the in-memory stream state.
        with detector.lock:
            if (
                given
                and not body.reset
                and detector.last_ts is not None
                and given[0] <= detector.last_ts
            ):
                raise HTTPException(status_code=422, detail="timestamps must follow the previous row for this machine")
            checkpoint = detector.checkpoint()
            try:
                outcomes = detector.process(body.readings, body.top_k, reset=body.reset)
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
                        model_type=body.model_type,
                    )
            except Exception:
                detector.restore(checkpoint)
                raise
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err))

    results = [RowResult(timestamp=to_dt(stamps[o["index"]]), **o) for o in outcomes]
    n_warmup = sum(1 for o in outcomes if o["status"] == "warming_up")
    return PredictResponse(
        machine_id=body.machine_id,
        model_type=body.model_type,
        n_rows=n,
        n_scored=n - n_warmup,
        n_warmup=n_warmup,
        n_anomalies=sum(1 for o in outcomes if o["is_anomaly"]),
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        results=results,
    )
