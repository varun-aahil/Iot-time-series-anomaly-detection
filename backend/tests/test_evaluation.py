import numpy as np
import pytest

pytest.importorskip("pandas")
pytest.importorskip("sklearn")

from app.artifacts import build_artifact
from app.detector import MachineDetector
from app.evaluation import (Rule, artifact_kwargs, collect_errors, default_configs, default_rules, final_report, flags,
                            point_adjust, prf, rank_alphas, rank_configs, rank_rule_grid, rank_rules, scores, tuning_rules)
from app.scoring import ScoreConfig

from .helpers import N_FEATURES, SEQ_LEN, make_settings, signal


def tail_errors_fn(windows, tails):
    # stand-in for the model: every window "should" be a flat 0.5 signal, tail-aware like the real one
    se = (np.asarray(windows) - 0.5) ** 2
    return {t: (se if t is None else se[:, -t:, :]).mean(axis=1) for t in tails}


def test_point_adjust_and_prf():
    labels = np.array([0, 1, 1, 1, 0, 0, 1, 1, 0])
    pred = np.array([0, 0, 1, 0, 0, 1, 0, 0, 0])
    assert point_adjust(pred, labels).tolist() == [0, 1, 1, 1, 0, 1, 0, 0, 0]
    assert point_adjust(np.zeros(9), labels).sum() == 0
    p, r, f = prf(pred, labels)
    assert np.isclose(p, 0.5) and np.isclose(r, 0.2) and np.isclose(f, 2 * 0.5 * 0.2 / 0.7)
    assert prf(np.zeros(5), np.zeros(5)) == (0.0, 0.0, 0.0)


def test_collect_errors_clips_and_aligns_labels():
    val, test = signal(0, 300, seed=1), signal(500, 200, seed=2)
    test[50, 1] = 40.0
    seen = {}

    def spy(windows, tails):
        seen["max"] = max(seen.get("max", 0), float(np.max(windows)))
        return tail_errors_fn(windows, tails)

    labels = np.zeros(200); labels[50] = 1
    out = collect_errors(val, test, labels, SEQ_LEN, 1.0, (None, 1), spy)
    assert seen["max"] <= 2.0                                   # clip margin 1.0 -> values capped at 2
    assert out[1].test.shape == (200 - SEQ_LEN + 1, N_FEATURES)
    assert len(out[None].labels) == len(out[None].test)
    assert out[None].labels.sum() == 1


def spike_machine():
    # single-row spikes: only a tail-aware score can pin them to the right window
    val = signal(0, 600, seed=1)
    test = signal(1000, 600, seed=2)
    labels = np.zeros(600, dtype=int)
    for row in (100, 300, 500):
        test[row, 1] += 3.0
        labels[row] = 1
    return val, test, labels


def test_rank_configs_prefers_the_tail_score_for_point_spikes():
    val, test, labels = spike_machine()
    got = collect_errors(val, test, labels, SEQ_LEN, None, (None, 1), tail_errors_fn)
    pairs = {(None, None): {"m": got[None]}, (None, 1): {"m": got[1]}}
    table = rank_configs(pairs, [ScoreConfig(), ScoreConfig(tail=1)])
    assert table.loc[0, "tail"] == 1 and table.loc[0, "mean_ap"] > 0.7
    assert table.loc[1, "mean_ap"] < table.loc[0, "mean_ap"] - 0.5


def test_rank_rules_and_flags():
    val, test, labels = spike_machine()
    errs = collect_errors(val, test, labels, SEQ_LEN, None, (1,), tail_errors_fn)[1]
    table = rank_rules({"m": errs}, ScoreConfig(tail=1), default_rules(), alpha=1.0)   # no smoothing
    assert len(table) == len(default_rules()) and table["f1"].is_monotonic_decreasing
    assert table.loc[0, "f1"] > 0.8

    v, t = scores(errs, ScoreConfig(tail=1))
    assert flags(Rule("static_k", 3.0), v, t).sum() > 0
    assert flags(Rule("static_max", 1e9), v, t).sum() == 0


def test_smoothing_smears_short_spikes():
    val, test, labels = spike_machine()
    errs = collect_errors(val, test, labels, SEQ_LEN, None, (1,), tail_errors_fn)[1]
    table = rank_alphas({"m": errs}, ScoreConfig(tail=1))
    assert table.loc[0, "alpha"] == 1.0 and table.loc[0, "mean_ap"] > 0.99
    assert table["mean_ap"].is_monotonic_decreasing


def test_clipped_history_catches_more_of_a_long_anomaly():
    rng = np.random.default_rng(0)
    val = 0.08 + 0.002 * rng.standard_normal(500)
    test = 0.08 + 0.002 * rng.standard_normal(1000)
    test[400:600] += 0.02
    plain = flags(Rule("dynamic", 3.0), val, test)[400:600].mean()
    clipped = flags(Rule("dynamic", 3.0, True), val, test)[400:600].mean()
    assert clipped > plain


def test_final_report_columns():
    val, test, labels = spike_machine()
    base = collect_errors(val, test, labels, SEQ_LEN, None, (None,), tail_errors_fn)[None]
    new = collect_errors(val, test, labels, SEQ_LEN, None, (1,), tail_errors_fn)[1]
    rep = final_report({"m": base}, {"m": new}, ScoreConfig(), Rule("static_k", 3.0), ScoreConfig(tail=1), Rule("dynamic", 3.0))
    assert list(rep.columns) == ["f1_before", "f1_after", "pa_f1_before", "pa_f1_after", "ap_before", "ap_after"]
    assert rep.loc["m", "ap_after"] > rep.loc["m", "ap_before"]


def test_default_grids_are_sane():
    assert len(default_configs()) == 36 and ScoreConfig() in default_configs()
    assert len({r.name for r in default_rules()}) == len(default_rules())


@pytest.mark.parametrize("cfg", [ScoreConfig(), ScoreConfig(clip_margin=1.0, normalize=True, topk=2)])
@pytest.mark.parametrize("rule", [Rule("dynamic", 3.0), Rule("dynamic", 3.0, True), Rule("static_k", 3.0), Rule("static_max", 1.5),
                                  Rule("static_pot", 1e-3), Rule("static_k", 3.0, False, 3, 5),
                                  Rule("dynamic", 3.0, True, 2, 3)])
def test_notebook_evaluation_matches_what_the_api_serves(cfg, rule):
    # the alerts the comparison tool counts must be the alerts the detector raises
    val = signal(0, 1500, seed=1)
    test = signal(2000, 300, seed=5)
    test[200:210, 2] += 3.0
    test[100, 0] = 60.0                       # out-of-range reading, where clipping matters

    errs = collect_errors(val, test, np.zeros(300), SEQ_LEN, cfg.clip_margin, (cfg.tail,), tail_errors_fn)[cfg.tail]
    v, t = scores(errs, cfg)
    expected = flags(rule, v, t)

    kw = {"score": cfg, "dyn_window": 150, **artifact_kwargs(rule)}
    art = build_artifact(lambda w: tail_errors_fn(w, (cfg.tail,))[cfg.tail], np.zeros(N_FEATURES), np.ones(N_FEATURES),
                         val, "m", SEQ_LEN, 8, **kw)
    det = MachineDetector(art, lambda w: tail_errors_fn(w, (cfg.tail,))[cfg.tail], make_settings("unused.db"))

    got = np.array([o["is_anomaly"] for o in det.process(test)[SEQ_LEN - 1:]])
    assert len(got) == len(expected)
    assert np.array_equal(got, expected)
    assert expected.any()


def test_debounce_matches_offline_and_filters_blips():
    from app.scoring import Debounce, postprocess
    over = np.array([0, 1, 0, 1, 1, 1, 0, 0, 0, 0, 1, 0], dtype=bool)
    assert postprocess(over, 3, 0).tolist() == [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0]
    assert postprocess(over, 3, 2).tolist() == [0, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0]
    d = Debounce(2, 1)
    assert [d.update(bool(o)) for o in over] == postprocess(over, 2, 1).tolist()
    assert postprocess(over).tolist() == over.tolist()


def test_pot_threshold_sits_above_the_bulk():
    pytest.importorskip("scipy")
    from app.scoring import pot_threshold
    x = np.random.default_rng(0).gamma(2.0, 1.0, 5000)
    assert pot_threshold(x, 1e-3) > np.quantile(x, 0.98)
    assert pot_threshold(np.ones(5), 1e-3) == 1.0           # too little data falls back to the max


def test_rule_grid_and_names():
    rules = tuning_rules()
    assert len({r.name for r in rules}) == len(rules)
    val, test, labels = spike_machine()
    errs = collect_errors(val, test, labels, SEQ_LEN, 1.0, (1,), tail_errors_fn)[1]
    df = rank_rule_grid({"m": errs}, ScoreConfig(1.0, 1, True, None), rules[:15])
    assert len(df) == 15 and df["f1"].between(0, 1).all()
