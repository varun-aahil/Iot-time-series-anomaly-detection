from pathlib import Path

import numpy as np

from .scoring import (ScoreConfig, aggregate_errors, clip_scaled, ema_offline, feature_norm, pot_threshold,
                      window_stack)


def build_artifact(scorer, scaler_min, scaler_scale, val_scaled, machine_id, seq_len, hidden,
                   ema_alpha=0.25, k=3.0, dyn_window=150, feature_names=None, state_dict=None,
                   score=None, static_max_mult=None, dyn_k=None, dyn_clip=None, mode=None,
                   arch=None, static_pot_q=None, min_run=1, hold=0, dyn_kind="std"):
    """Everything the API needs to serve one machine, as a plain dict.

    scorer: callable windows -> per-sensor squared error (n_windows, n_features), already using
            the tail from `score`
    val_scaled: held-out normal data, scaled with the train-fitted scaler (not clipped yet)
    score: ScoreConfig (clip / tail / normalise / top-k), None keeps the original behaviour
    static_max_mult: if set, static threshold = max validation score * this, instead of mean + k*std
    dyn_k, dyn_clip: dynamic threshold settings (dyn_k defaults to k)
    mode: dynamic | static | either | both, None leaves it to the server setting
    static_pot_q: if set, static threshold comes from a peaks-over-threshold fit with this risk level
    min_run, hold: an alert needs min_run rows over the threshold in a row, then stays on for hold more
    dyn_kind: std | quantile | iqr, how the dynamic threshold is built from recent scores (dyn_k is its parameter)
    arch: model shape {layers, bidirectional, latent}, so the API can rebuild the network
    """
    cfg = score or ScoreConfig()
    val_scaled = clip_scaled(np.asarray(val_scaled, dtype=np.float32), cfg.clip_margin)
    if len(val_scaled) < seq_len + 10:
        raise ValueError("validation data is too short to calibrate thresholds")

    feat_err = np.asarray(scorer(window_stack(val_scaled, seq_len)))
    baseline = feat_err.mean(axis=0)
    win_err = aggregate_errors(feat_err, cfg, feature_norm(baseline))
    val_score = ema_offline(win_err, ema_alpha)
    n_features = val_scaled.shape[1]

    if static_pot_q:
        static = float(pot_threshold(val_score, static_pot_q))
    elif static_max_mult:
        static = float(val_score.max() * static_max_mult)
    else:
        static = float(val_score.mean() + k * val_score.std())      # same rule as the notebook (ddof=0)

    config = {
        "seq_len": int(seq_len),
        "n_features": int(n_features),
        "hidden": int(hidden),
        "ema_alpha": float(ema_alpha),
        "k": float(k),
        "dyn_k": float(dyn_k if dyn_k is not None else k),
        "dyn_window": int(dyn_window),
    }
    config["min_run"] = int(min_run)
    config["hold"] = int(hold)
    if dyn_kind != "std":
        config["dyn_kind"] = dyn_kind
    if arch:
        config.update({key: arch[key] for key in ("layers", "bidirectional", "latent") if key in arch})
    if dyn_clip is not None:
        config["dyn_clip"] = bool(dyn_clip)
    if mode is not None:
        config["mode"] = mode

    artifact = {
        "machine_id": machine_id,
        "config": config,
        "score": cfg.to_dict(),
        "feature_names": list(feature_names) if feature_names else [f"sensor_{i}" for i in range(n_features)],
        "scaler": {
            "min": np.asarray(scaler_min, dtype=np.float64).tolist(),
            "scale": np.asarray(scaler_scale, dtype=np.float64).tolist(),
        },
        "thresholds": {"static": static, "val_score_tail": val_score[-dyn_window:].tolist()},
        "feature_baseline": baseline.tolist(),
    }
    if state_dict is not None:
        artifact["state_dict"] = {name: t.detach().cpu() for name, t in state_dict.items()}
    return artifact


def save_artifact(path, artifact):
    import torch
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(artifact, path)


def load_artifact(path):
    import torch
    return torch.load(path, map_location="cpu", weights_only=True)
