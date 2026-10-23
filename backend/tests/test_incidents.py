from app.incidents import build_incidents


def row(i, flagged, sensor=0, score=1.0):
    causes = [{"sensor_index": sensor, "sensor_name": f"s{sensor}", "ratio": 5.0}] if flagged else None
    return {"id": i, "ts": float(i * 60), "score": score, "is_anomaly": flagged, "root_causes": causes}


def test_nearby_alerts_merge_into_one_incident():
    flags = [0, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
    rows = [row(i, bool(f)) for i, f in enumerate(flags)]
    incidents = build_incidents(rows, gap_rows=5)
    assert len(incidents) == 1
    assert incidents[0]["n_points"] == 3
    assert incidents[0]["start_ts"] == 60.0
    assert incidents[0]["end_ts"] == 300.0


def test_long_quiet_gap_splits_incidents():
    flags = [1, 1] + [0] * 8 + [1]
    incidents = build_incidents([row(i, bool(f)) for i, f in enumerate(flags)], gap_rows=3)
    assert [i["n_points"] for i in incidents] == [2, 1]


def test_top_sensors_and_peak():
    rows = [row(0, True, sensor=3, score=1.0), row(1, True, sensor=3, score=9.0), row(2, True, sensor=1, score=2.0)]
    incident = build_incidents(rows)[0]
    assert incident["peak_score"] == 9.0
    assert incident["peak_ts"] == 60.0
    assert incident["top_sensors"][0]["sensor_index"] == 3
    assert incident["top_sensors"][0]["flagged_rows"] == 2


def test_no_alerts_no_incidents():
    assert build_incidents([row(i, False) for i in range(20)]) == []
