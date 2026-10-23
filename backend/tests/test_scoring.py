from collections import deque

import numpy as np

from app.scoring import OnlineEma, dynamic_threshold, ema_offline, window_stack


def test_ema_matches_pandas():
    import pandas as pd

    x = np.random.default_rng(0).random(300)
    expected = pd.Series(x).ewm(alpha=0.25).mean().to_numpy()
    assert np.allclose(ema_offline(x, 0.25), expected)


def test_online_ema_matches_offline():
    x = np.random.default_rng(1).random(200)
    ema = OnlineEma(0.25)
    online = np.array([ema.update(v) for v in x])
    assert np.allclose(online, ema_offline(x, 0.25))


def test_dynamic_threshold_matches_pandas_rolling():
    import pandas as pd

    x = np.random.default_rng(2).random(400)
    s = pd.Series(x)
    expected = (s.rolling(150, min_periods=10).mean().shift(1) + 3 * s.rolling(150, min_periods=10).std().shift(1)).to_numpy()

    hist, got = deque(maxlen=150), []
    for v in x:
        got.append(dynamic_threshold(hist, 3.0))
        hist.append(v)
    got = np.array([np.nan if g is None else g for g in got])
    assert np.array_equal(np.isnan(got), np.isnan(expected))
    assert np.allclose(got[~np.isnan(got)], expected[~np.isnan(expected)])


def test_dynamic_threshold_needs_history():
    assert dynamic_threshold([0.1] * 5, 3.0) is None


def test_window_stack_includes_last_window():
    a = np.arange(60, dtype=np.float32).reshape(30, 2)
    w = window_stack(a, 10)
    assert w.shape == (21, 10, 2)
    assert np.array_equal(w[0], a[:10])
    assert np.array_equal(w[-1], a[-10:])
