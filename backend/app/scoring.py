from dataclasses import dataclass
from typing import Optional

import numpy as np


def window_view(x, seq_len):
    # (rows, features) -> (windows, seq_len, features), stride 1, no copy
    return np.lib.stride_tricks.sliding_window_view(x, seq_len, axis=0).transpose(0, 2, 1)


def window_stack(x, seq_len):
    return np.ascontiguousarray(window_view(x, seq_len))


def ema_offline(values, alpha):
    # same numbers as pd.Series(values).ewm(alpha=alpha).mean() (adjust=True)
    out = np.empty(len(values))
    num = den = 0.0
    for i, v in enumerate(values):
        num = float(v) + (1 - alpha) * num
        den = 1.0 + (1 - alpha) * den
        out[i] = num / den
    return out


class OnlineEma:
    # one value at a time, matches ema_offline exactly
    def __init__(self, alpha):
        self.alpha = alpha
        self.num = 0.0
        self.den = 0.0

    def update(self, value):
        self.num = float(value) + (1 - self.alpha) * self.num
        self.den = 1.0 + (1 - self.alpha) * self.den
        return self.num / self.den


def dynamic_threshold(history, k, min_points=10, kind="std"):
    # threshold from the recent scores. std: mean + k*std (ddof=1, like pandas rolling)
    # quantile: the k-quantile (k=0.99 -> top 1%). iqr: Q3 + k*(Q3-Q1), a fence that outliers can't stretch much
    if len(history) < min_points:
        return None
    h = np.asarray(history, dtype=np.float64)
    if kind == "quantile":
        return float(np.quantile(h, k))
    if kind == "iqr":
        q1, q3 = np.quantile(h, [0.25, 0.75])
        return float(q3 + k * (q3 - q1))
    return float(h.mean() + k * h.std(ddof=1))


@dataclass(frozen=True)
class ScoreConfig:
    """How per-sensor reconstruction errors become one score per window.
    The notebook comparison and the API both use this, so what you measure is what gets served."""

    clip_margin: Optional[float] = None   # clip scaled readings to [-m, 1+m] before the model sees them
    tail: Optional[int] = None            # only score the last `tail` time steps of each window
    normalize: bool = False               # divide each sensor's error by its own normal error
    topk: Optional[int] = None            # average only the k worst sensors (None = all)

    def to_dict(self):
        return {"clip_margin": self.clip_margin, "tail": self.tail,
                "normalize": self.normalize, "topk": self.topk}

    @classmethod
    def from_dict(cls, d):
        return cls(**d) if d else cls()

    def label(self):
        return (f"clip={self.clip_margin} tail={self.tail} "
                f"norm={'y' if self.normalize else 'n'} topk={self.topk}")


def clip_scaled(x, margin):
    return x if margin is None else np.clip(x, -margin, 1.0 + margin)


def feature_norm(baseline):
    # a sensor that is almost perfectly reconstructed in validation would otherwise get a
    # tiny denominator, so floor it at a tenth of the average sensor error
    b = np.asarray(baseline, dtype=np.float64)
    return np.maximum(b, 0.1 * b.mean() + 1e-8)


def aggregate_errors(feat_err, cfg, norm):
    # (..., n_sensors) -> (...,)
    e = np.asarray(feat_err, dtype=np.float64)
    if cfg.normalize:
        e = e / norm
    if cfg.topk is None or cfg.topk >= e.shape[-1]:
        return e.mean(axis=-1)
    return np.partition(e, -cfg.topk, axis=-1)[..., -cfg.topk:].mean(axis=-1)


class Debounce:
    """Turns "score is over the threshold" into alerts. An alert needs `min_run` over-threshold rows in a
    row (isolated blips are ignored) and then stays on for `hold` more rows (covers the tail of an
    anomaly). Works one row at a time, so the API and the notebook share the same logic."""

    def __init__(self, min_run=1, hold=0):
        self.min_run = int(min_run)
        self.hold = int(hold)
        self.run = 0
        self.since = 10 ** 9

    def update(self, over):
        self.run = self.run + 1 if over else 0
        if self.run >= self.min_run:
            self.since = 0
            return True
        self.since = min(self.since + 1, 10 ** 9)
        return self.since <= self.hold


def postprocess(over, min_run=1, hold=0):
    over = np.asarray(over, dtype=bool)
    if min_run <= 1 and hold <= 0:
        return over
    d = Debounce(min_run, hold)
    return np.fromiter((d.update(bool(o)) for o in over), dtype=bool, count=len(over))


def pot_threshold(scores, q=1e-3, level=0.98):
    """Peaks-over-threshold, the method OmniAnomaly's SPOT uses: fit a generalised Pareto to the upper
    tail of normal scores and return the score that would be exceeded with probability q.
    Needs scipy, but only where artifacts are built, never in the API."""
    s = np.asarray(scores, dtype=np.float64)
    t = float(np.quantile(s, level))
    peaks = s[s > t] - t
    if len(peaks) < 10:
        return float(s.max())
    try:
        from scipy.stats import genpareto
        xi, _, sigma = genpareto.fit(peaks, floc=0)
    except Exception:
        return float(s.max())
    r = q * len(s) / len(peaks)
    z = t - sigma * np.log(r) if abs(xi) < 1e-6 else t + (sigma / xi) * (r ** (-xi) - 1)
    return float(max(z, t)) if np.isfinite(z) else float(s.max())
