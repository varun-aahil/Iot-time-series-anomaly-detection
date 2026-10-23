def build_incidents(rows, gap_rows=5):
    """Group flagged rows into incidents.

    rows: oldest-first dicts with id, ts, score, is_anomaly, root_causes.
    A run of flagged rows stays one incident until more than gap_rows normal rows pass.
    """
    groups, current, quiet = [], None, 0
    for r in rows:
        if r["is_anomaly"]:
            if current is None:
                current = []
            current.append(r)
            quiet = 0
        elif current is not None:
            quiet += 1
            if quiet > gap_rows:
                groups.append(current)
                current, quiet = None, 0
    if current:
        groups.append(current)
    return [_summarise(i + 1, g) for i, g in enumerate(groups)]


def _summarise(number, group):
    peak = max(group, key=lambda r: r["score"] if r["score"] is not None else float("-inf"))
    sensors = {}
    for r in group:
        for c in r["root_causes"] or []:
            s = sensors.setdefault(
                c["sensor_index"], {"sensor_index": c["sensor_index"], "sensor_name": c["sensor_name"], "total": 0.0, "n": 0}
            )
            s["total"] += c["ratio"]
            s["n"] += 1
    ranked = sorted(sensors.values(), key=lambda s: s["total"], reverse=True)[:5]
    return {
        "id": number,
        "start_ts": group[0]["ts"],
        "end_ts": group[-1]["ts"],
        "n_points": len(group),
        "peak_score": peak["score"],
        "peak_ts": peak["ts"],
        "top_sensors": [
            {
                "sensor_index": s["sensor_index"],
                "sensor_name": s["sensor_name"],
                "mean_ratio": s["total"] / s["n"],
                "flagged_rows": s["n"],
            }
            for s in ranked
        ],
    }
