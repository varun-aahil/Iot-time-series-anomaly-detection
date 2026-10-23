import numpy as np

from app.artifacts import build_artifact
from app.detector import MachineDetector
from app.scoring import ScoreConfig, aggregate_errors, clip_scaled, ema_offline, feature_norm, window_stack

from .helpers import N_FEATURES, SEQ_LEN, fake_scorer, make_artifact, make_settings, signal


def test_aggregate_topk_and_normalize():
    err = np.array([[1.0, 2.0, 10.0, 3.0]])
    norm = np.array([1.0, 2.0, 5.0, 1.0])
    assert np.isclose(aggregate_errors(err, ScoreConfig(), norm)[0], 4.0)
    assert np.isclose(aggregate_errors(err, ScoreConfig(topk=2), norm)[0], 6.5)           # (10 + 3) / 2
    assert np.isclose(aggregate_errors(err, ScoreConfig(normalize=True), norm)[0], 1.75)  # (1 + 1 + 2 + 3) / 4
    assert np.isclose(aggregate_errors(err, ScoreConfig(normalize=True, topk=1), norm)[0], 3.0)
    assert np.isclose(aggregate_errors(err, ScoreConfig(topk=99), norm)[0], 4.0)           # k bigger than sensors


def test_clip_and_norm_floor():
    x = np.array([-5.0, 0.5, 7.0])
    assert np.array_equal(clip_scaled(x, None), x)
    assert np.array_equal(clip_scaled(x, 0.25), [-0.25, 0.5, 1.25])
    floored = feature_norm([1e-9, 0.01, 0.01, 0.01])
    assert floored[0] > 1e-4          # a near-perfect sensor can't get a tiny denominator


def test_config_roundtrip():
    cfg = ScoreConfig(1.0, 10, True, 3)
    assert ScoreConfig.from_dict(cfg.to_dict()) == cfg
    assert ScoreConfig.from_dict(None) == ScoreConfig()


def test_old_artifact_without_score_entry_still_loads():
    art = make_artifact()
    art.pop("score")
    det = MachineDetector(art, fake_scorer, make_settings("unused.db"))
    assert det.score_cfg == ScoreConfig()
    assert len(det.process(signal(2000, 40))) == 40


def test_static_max_multiplier_and_separate_dynamic_k():
    val = signal(0, 800, seed=1)
    z, o = np.zeros(N_FEATURES), np.ones(N_FEATURES)
    plain = build_artifact(fake_scorer, z, o, val, "m", SEQ_LEN, 8)
    mult = build_artifact(fake_scorer, z, o, val, "m", SEQ_LEN, 8, static_max_mult=1.5, dyn_k=6.0, dyn_clip=True, mode="static")

    scores = ema_offline(fake_scorer(window_stack(val, SEQ_LEN)).mean(axis=1), 0.25)
    assert np.isclose(plain["thresholds"]["static"], scores.mean() + 3 * scores.std())
    assert np.isclose(mult["thresholds"]["static"], scores.max() * 1.5)
    assert mult["config"]["dyn_k"] == 6.0 and mult["config"]["k"] == 3.0 and mult["config"]["dyn_clip"] is True


def test_mode_comes_from_artifact_unless_server_overrides():
    z, o = np.zeros(N_FEATURES), np.ones(N_FEATURES)
    art = build_artifact(fake_scorer, z, o, signal(0, 800, seed=1), "m", SEQ_LEN, 8, mode="static", dyn_clip=True)
    assert MachineDetector(art, fake_scorer, make_settings("x.db")).mode == "static"
    assert MachineDetector(art, fake_scorer, make_settings("x.db", threshold_mode="either")).mode == "either"
    assert MachineDetector(art, fake_scorer, make_settings("x.db")).clip_history is True
    assert MachineDetector(art, fake_scorer, make_settings("x.db", dyn_clip_history=False)).clip_history is False
    assert MachineDetector(make_artifact(), fake_scorer, make_settings("x.db")).mode == "dynamic"   # default


def test_clipping_stops_an_out_of_range_reading_from_blowing_up_the_score():
    z, o = np.zeros(N_FEATURES), np.ones(N_FEATURES)
    val = signal(0, 800, seed=1)
    x = signal(2000, 60, seed=2)
    x[40, 0] = 1e4                      # sensor reading far outside anything seen in training

    unclipped = MachineDetector(build_artifact(fake_scorer, z, o, val, "m", SEQ_LEN, 8), fake_scorer, make_settings("x.db"))
    clipped = MachineDetector(build_artifact(fake_scorer, z, o, val, "m", SEQ_LEN, 8, score=ScoreConfig(clip_margin=1.0)),
                              fake_scorer, make_settings("x.db"))
    worst_raw = max(r["raw_error"] for r in unclipped.process(x) if r["raw_error"] is not None)
    worst_clipped = max(r["raw_error"] for r in clipped.process(x) if r["raw_error"] is not None)
    assert worst_raw > 1e5
    assert worst_clipped < 10
