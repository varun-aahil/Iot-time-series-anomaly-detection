import numpy as np

from app.detector import MachineDetector

from .helpers import N_FEATURES, SEQ_LEN, fake_scorer, make_artifact, make_settings, signal


def make_detector(**settings):
    return MachineDetector(make_artifact(), fake_scorer, make_settings("unused.db", **settings))


def with_spike():
    x = signal(2000, 300, seed=5)
    x[200:210, 2] += 3.0       # short, big jump on sensor 2
    return x


def test_warmup_then_scored():
    det = make_detector()
    out = det.process(signal(2000, 60))
    assert [o["status"] for o in out[:SEQ_LEN - 1]] == ["warming_up"] * (SEQ_LEN - 1)
    assert all(o["score"] is not None for o in out[SEQ_LEN - 1:])
    assert [o["index"] for o in out] == list(range(60))


def test_batch_size_does_not_change_results():
    x = with_spike()
    whole = make_detector().process(x)

    chunked_det = make_detector()
    chunked = []
    pos = 0
    for size in [1, 7, 30, 5, 100, 157]:
        part = chunked_det.process(x[pos:pos + size])
        for o in part:
            o["index"] += pos
        chunked += part
        pos += size
    assert pos == len(x)

    assert [o["status"] for o in whole] == [o["status"] for o in chunked]
    a = np.array([o["score"] if o["score"] is not None else np.nan for o in whole])
    b = np.array([o["score"] if o["score"] is not None else np.nan for o in chunked])
    assert np.allclose(a, b, equal_nan=True)


def test_small_equal_chunks_finish_warmup_and_score():
    # Chunks smaller than half of (seq_len - 1) previously stalled warmup forever.
    x = with_spike()
    whole = make_detector().process(x)
    chunk_size = 5
    chunked_det = make_detector()
    chunked = []
    for pos in range(0, len(x), chunk_size):
        chunked.extend(chunked_det.process(x[pos:pos + chunk_size]))
    assert [o["status"] for o in whole] == [o["status"] for o in chunked]
    a = np.array([o["score"] if o["score"] is not None else np.nan for o in whole])
    b = np.array([o["score"] if o["score"] is not None else np.nan for o in chunked])
    assert np.allclose(a, b, equal_nan=True)


def test_spike_is_flagged_and_blames_the_right_sensor():
    det = make_detector()
    out = det.process(with_spike())
    flagged = [o for o in out if o["is_anomaly"]]
    assert flagged, "the spike should trigger at least one alert"
    assert all(195 <= o["index"] <= 235 for o in flagged)
    assert all(o["root_causes"][0]["sensor_index"] == 2 for o in flagged)
    assert all(o["status"] == "anomaly" for o in flagged)


def test_normal_data_rarely_alerts():
    det = make_detector()
    out = det.process(signal(2000, 400, seed=7))
    alerts = sum(o["is_anomaly"] for o in out)
    assert alerts / len(out) < 0.05


def test_reset_restarts_warmup():
    det = make_detector()
    det.process(signal(2000, 50))
    out = det.process(signal(2050, 5), reset=True)
    assert all(o["status"] == "warming_up" for o in out)
    assert det.rows_seen == 5


def test_bad_input_is_rejected():
    det = make_detector()
    for bad in (np.ones((5, N_FEATURES + 1)), [[1.0, 2.0], [1.0]], [[np.nan] * N_FEATURES]):
        try:
            det.process(bad)
        except ValueError:
            continue
        raise AssertionError("expected ValueError")


def test_threshold_modes():
    x = with_spike()
    static = sum(o["is_anomaly"] for o in make_detector(threshold_mode="static").process(x))
    either = sum(o["is_anomaly"] for o in make_detector(threshold_mode="either").process(x))
    both = sum(o["is_anomaly"] for o in make_detector(threshold_mode="both").process(x))
    assert static > 0
    assert both <= either


def test_clip_history_keeps_threshold_from_chasing_a_long_anomaly():
    x = signal(2000, 500, seed=9)
    x[100:400, 1] += 2.0       # long sustained shift
    plain = make_detector().process(x)
    clipped = make_detector(dyn_clip_history=True).process(x)
    assert sum(o["is_anomaly"] for o in clipped) >= sum(o["is_anomaly"] for o in plain)


def test_timestamps_continue_between_batches():
    det = make_detector()
    first = det.assign_timestamps(3, 60.0)
    second = det.assign_timestamps(2, 60.0)
    assert np.allclose(np.diff(first), 60.0)
    assert np.isclose(second[0] - first[-1], 60.0)
    explicit = det.assign_timestamps(2, 60.0, [100.0, 130.0])
    assert explicit == [100.0, 130.0]
