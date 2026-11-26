import threading
import time
from collections import deque

import numpy as np

from .scoring import (Debounce, OnlineEma, ScoreConfig, aggregate_errors, clip_scaled, dynamic_threshold,
                      feature_norm, window_stack)


class MachineDetector:
    """Streaming scorer for one machine. Keeps the last seq_len-1 rows, the EMA state
    and the rolling score history, so rows can arrive in batches of any size."""

    def __init__(self, artifact, scorer, settings):
        cfg = artifact["config"]
        self.machine_id = artifact["machine_id"]
        self.model_type = artifact.get("model_type", "lstm_autoencoder")
        self.seq_len = int(cfg["seq_len"])
        self.n_features = int(cfg["n_features"])
        self.alpha = float(cfg["ema_alpha"])
        self.k = float(cfg.get("dyn_k", cfg["k"]))
        self.dyn_window = int(cfg["dyn_window"])
        self.feature_names = list(artifact["feature_names"])
        self.static_threshold = float(artifact["thresholds"]["static"])
        self._val_tail = list(artifact["thresholds"]["val_score_tail"])

        # artifacts from before the scoring options existed have no "score" entry
        self.score_cfg = ScoreConfig.from_dict(artifact.get("score"))

        self._shift = np.asarray(artifact["scaler"]["min"], dtype=np.float32)
        self._scale = np.asarray(artifact["scaler"]["scale"], dtype=np.float32)

        self.baseline = np.asarray(artifact["feature_baseline"], dtype=np.float64)
        self._norm = feature_norm(self.baseline)

        self.scorer = scorer
        # server setting wins when set, otherwise what the artifact was tuned with
        self.mode = settings.threshold_mode if settings.threshold_mode != "auto" else cfg.get("mode", "dynamic")
        self.clip_history = settings.dyn_clip_history if settings.dyn_clip_history is not None else cfg.get("dyn_clip", False)
        self.dyn_kind = cfg.get("dyn_kind", "std")
        self.min_run = int(cfg.get("min_run", 1))
        self.hold = int(cfg.get("hold", 0))
        # The API holds this lock across scoring, timestamp assignment, and persistence.
        # RLock lets those operations use the public methods below without releasing it.
        self.lock = threading.RLock()
        self._reset_state()

    def _reset_state(self):
        self._tail = np.empty((0, self.n_features), dtype=np.float32)
        self._ema = OnlineEma(self.alpha)
        # start from normal validation scores so the dynamic threshold works from row one
        self._hist = deque(self._val_tail, maxlen=self.dyn_window)
        self._debounce = Debounce(self.min_run, self.hold)
        self.rows_seen = 0
        self.last_ts = None

    def reset(self):
        with self.lock:
            self._reset_state()

    def checkpoint(self):
        """Capture mutable stream state so a failed write can be rolled back."""
        with self.lock:
            return {
                "tail": self._tail.copy(),
                "ema_num": self._ema.num,
                "ema_den": self._ema.den,
                "history": list(self._hist),
                "debounce_run": self._debounce.run,
                "debounce_since": self._debounce.since,
                "rows_seen": self.rows_seen,
                "last_ts": self.last_ts,
            }

    def restore(self, state):
        """Restore a checkpoint after an unsuccessful request."""
        with self.lock:
            self._tail = state["tail"].copy()
            self._ema = OnlineEma(self.alpha)
            self._ema.num = state["ema_num"]
            self._ema.den = state["ema_den"]
            self._hist = deque(state["history"], maxlen=self.dyn_window)
            self._debounce = Debounce(self.min_run, self.hold)
            self._debounce.run = state["debounce_run"]
            self._debounce.since = state["debounce_since"]
            self.rows_seen = state["rows_seen"]
            self.last_ts = state["last_ts"]

    def info(self):
        return {
            "machine_id": self.machine_id,
            "model_type": self.model_type,
            "n_features": self.n_features,
            "seq_len": self.seq_len,
            "feature_names": self.feature_names,
            "threshold_static": self.static_threshold,
            "threshold_mode": self.mode,
            "ema_alpha": self.alpha,
            "k": self.k,
            "dyn_window": self.dyn_window,
            "rows_seen": self.rows_seen,
            "warmup_remaining": max(0, self.seq_len - len(self._tail)),
            "stream_ready": len(self._tail) == self.seq_len - 1,
            "score_config": self.score_cfg.to_dict(),
        }

    def assign_timestamps(self, n, interval, given=None):
        # explicit timestamps win; otherwise keep a steady clock that continues from the last row
        with self.lock:
            if given is not None:
                stamps = [float(t) for t in given]
            else:
                start = time.time() - (n - 1) * interval if self.last_ts is None else self.last_ts + interval
                stamps = [start + i * interval for i in range(n)]
            self.last_ts = stamps[-1]
            return stamps

    def process(self, readings, top_k=5, reset=False):
        try:
            rows = np.asarray(readings, dtype=np.float32)
        except (ValueError, TypeError):
            raise ValueError("readings must be a rectangular list of numbers")
        if rows.ndim != 2 or rows.shape[1] != self.n_features:
            raise ValueError(f"{self.machine_id} expects {self.n_features} values per row")
        if not np.isfinite(rows).all():
            raise ValueError("readings contain NaN or infinite values")
        with self.lock:
            if reset:
                self._reset_state()
            return self._process(rows, top_k)

    def _process(self, rows, top_k):
        n = len(rows)
        scaled = clip_scaled(rows * self._scale + self._shift, self.score_cfg.clip_margin)
        prev = len(self._tail)
        full = np.concatenate([self._tail, scaled])

        # rows before `first` don't have a full window behind them yet
        first = min(max(0, self.seq_len - 1 - prev), n)
        outcomes = [self._outcome(i, "warming_up") for i in range(first)]

        if first < n:
            windows = window_stack(full, self.seq_len)        # one window per row from `first` on
            feat_err = np.asarray(self.scorer(windows))
            win_err = aggregate_errors(feat_err, self.score_cfg, self._norm)
            for w in range(len(windows)):
                outcomes.append(self._score_row(first + w, float(win_err[w]), feat_err[w], top_k))

        keep = self.seq_len - 1
        # Avoid negative slice indices when len(full) < keep, which would drop earlier warmup rows.
        self._tail = full[-keep:] if keep else full[:0]
        self.rows_seen += n
        return outcomes

    def _score_row(self, index, raw_error, feat_err, top_k):
        score = self._ema.update(raw_error)
        thr_dyn = dynamic_threshold(self._hist, self.k, kind=self.dyn_kind)
        over_static = score > self.static_threshold
        over_dyn = thr_dyn is not None and score > thr_dyn
        is_anomaly = self._debounce.update(self._decide(over_static, over_dyn, thr_dyn))

        # history only ever contains scores from before this row (threshold was taken above)
        clip = self.clip_history and thr_dyn is not None
        self._hist.append(min(score, thr_dyn) if clip else score)

        out = self._outcome(index, "anomaly" if is_anomaly else "normal")
        out.update(raw_error=raw_error, score=float(score), threshold_dynamic=thr_dyn)
        if is_anomaly:
            out["root_causes"] = self._root_causes(feat_err, top_k)
        return out

    def _decide(self, over_static, over_dyn, thr_dyn):
        if self.mode == "static":
            return over_static
        if self.mode == "dynamic":
            return over_dyn if thr_dyn is not None else over_static
        if self.mode == "either":
            return over_static or over_dyn
        return over_static and over_dyn

    def _outcome(self, index, status):
        return {
            "index": index,
            "status": status,
            "raw_error": None,
            "score": None,
            "threshold_dynamic": None,
            "threshold_static": self.static_threshold,
            "is_anomaly": status == "anomaly",
            "root_causes": None,
        }

    def _root_causes(self, feat_err, top_k):
        # rank sensors by how far their error is above that sensor's normal error
        ratio = feat_err / self._norm
        total = float(feat_err.sum()) + 1e-12
        order = np.argsort(ratio)[::-1][:top_k]
        return [
            {
                "sensor_index": int(i),
                "sensor_name": self.feature_names[i],
                "error": float(feat_err[i]),
                "baseline_error": float(self.baseline[i]),
                "ratio": float(ratio[i]),
                "share": float(feat_err[i] / total),
            }
            for i in order
        ]
