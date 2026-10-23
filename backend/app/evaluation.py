"""Offline tools for comparing scoring options on trained models (used from the notebook).
Needs pandas and scikit-learn, which the API itself doesn't."""
from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .scoring import (ScoreConfig, aggregate_errors, clip_scaled, dynamic_threshold, feature_norm, postprocess,
                      pot_threshold, window_view)

ALPHA = 0.25


@dataclass
class MachineErrors:
    val: np.ndarray      # per-sensor error on held-out normal windows   (n_val, n_sensors)
    test: np.ndarray     # per-sensor error on test windows              (n_test, n_sensors)
    labels: np.ndarray   # 0/1 per test window (label of its last row)


@dataclass(frozen=True)
class Rule:
    kind: str                 # "static_k", "static_max", "static_pot" or "dynamic"
    value: float              # k, the max multiplier, the POT risk level, or the dynamic k
    clip_history: bool = False
    min_run: int = 1          # alert needs this many rows over the threshold in a row
    hold: int = 0             # and stays on this many rows after
    window: int = 150         # how many recent scores the dynamic rules look at

    @property
    def name(self):
        if self.kind == "static_k":
            base = f"static k={self.value:g}"
        elif self.kind == "static_max":
            base = f"static max x{self.value:g}"
        elif self.kind == "static_pot":
            base = f"static pot q={self.value:g}"
        elif self.kind == "dyn_quantile":
            base = f"rolling q={self.value:g}"
        elif self.kind == "dyn_iqr":
            base = f"rolling iqr k={self.value:g}"
        else:
            base = f"dynamic k={self.value:g}" + (" clipped" if self.clip_history else "")
        if self.kind in DYNAMIC_KINDS and self.window != 150:
            base += f" w={self.window}"
        return base + (f" run>={self.min_run} hold={self.hold}" if (self.min_run, self.hold) != (1, 0) else "")


DYNAMIC_KINDS = {"dynamic": "std", "dyn_quantile": "quantile", "dyn_iqr": "iqr"}
POSTS = [(1, 0), (2, 0), (3, 0), (3, 5), (5, 10)]


def tuning_rules():
    """Wider grid for the overnight search: threshold rule x debounce."""
    base = ([Rule("static_k", k) for k in (3.0, 5.0, 8.0)]
            + [Rule("static_max", m) for m in (1.0, 1.5, 2.0)]
            + [Rule("static_pot", q) for q in (1e-3, 1e-4)]
            + [Rule("dynamic", k, c) for k in (3.0, 4.0, 5.0, 6.0) for c in (False, True)])
    return [Rule(r.kind, r.value, r.clip_history, mr, h) for r in base for mr, h in POSTS]


def extra_rules():
    """Longer-memory dynamic rules: rolling quantile, IQR fence, and mean+k*std over longer windows."""
    base = ([Rule("dynamic", k, False, 1, 0, w) for k in (4.0, 6.0, 8.0) for w in (500, 1500)]
            + [Rule("dyn_quantile", q, False, 1, 0, w) for q in (0.95, 0.98, 0.99, 0.995) for w in (500, 1500)]
            + [Rule("dyn_iqr", k, False, 1, 0, w) for k in (1.5, 3.0, 5.0, 8.0) for w in (500, 1500)])
    return [Rule(r.kind, r.value, r.clip_history, mr, h, r.window) for r in base for mr, h in POSTS]


def artifact_kwargs(rule):
    """What to pass to build_artifact so the API serves exactly this rule."""
    kw = {"min_run": rule.min_run, "hold": rule.hold, "dyn_window": rule.window}
    if rule.kind in DYNAMIC_KINDS:
        kw.update(mode="dynamic", dyn_k=rule.value, dyn_clip=rule.clip_history, dyn_kind=DYNAMIC_KINDS[rule.kind])
    else:
        kw["mode"] = "static"
        if rule.kind == "static_k":
            kw["k"] = rule.value
        elif rule.kind == "static_max":
            kw["static_max_mult"] = rule.value
        else:
            kw["static_pot_q"] = rule.value
    return kw


def default_configs():
    return [ScoreConfig(c, t, n, k)
            for c in (None, 1.0, 0.25)
            for t in (None, 10, 1)
            for n in (False, True)
            for k in (None, 3)]


def default_rules():
    return [Rule("static_k", 3.0), Rule("static_k", 5.0), Rule("static_k", 8.0),
            Rule("static_max", 1.0), Rule("static_max", 1.5),
            Rule("dynamic", 3.0), Rule("dynamic", 5.0),
            Rule("dynamic", 3.0, True), Rule("dynamic", 5.0, True)]


def collect_errors(val_scaled, test_scaled, labels, seq_len, clip, tails, errors_fn):
    """errors_fn(windows, tails) -> {tail: (n_windows, n_sensors)}. One call serves all tails."""
    ev = errors_fn(window_view(clip_scaled(val_scaled, clip), seq_len), tails)
    et = errors_fn(window_view(clip_scaled(test_scaled, clip), seq_len), tails)
    y = np.asarray(labels).astype(int)[seq_len - 1:]
    return {t: MachineErrors(ev[t], et[t], y) for t in tails}


def ema(x, alpha=ALPHA):
    return pd.Series(x).ewm(alpha=alpha).mean().to_numpy()


def scores(errs, cfg, alpha=ALPHA):
    norm = feature_norm(errs.val.mean(axis=0))
    return (ema(aggregate_errors(errs.val, cfg, norm), alpha),
            ema(aggregate_errors(errs.test, cfg, norm), alpha))


def flags(rule, val_score, test_score, window=None):
    return postprocess(_over(rule, val_score, test_score, window), rule.min_run, rule.hold)


def _over(rule, val_score, test_score, window=None):
    window = window or rule.window
    if rule.kind == "static_k":
        return test_score > val_score.mean() + rule.value * val_score.std()
    if rule.kind == "static_max":
        return test_score > val_score.max() * rule.value
    if rule.kind == "static_pot":
        return test_score > pot_threshold(val_score, rule.value)
    kind = DYNAMIC_KINDS[rule.kind]
    hist = deque(val_score[-window:], maxlen=window)
    out = np.zeros(len(test_score), dtype=bool)
    for i, s in enumerate(test_score):
        thr = dynamic_threshold(hist, rule.value, kind=kind)
        out[i] = thr is not None and s > thr
        hist.append(min(s, thr) if rule.clip_history and thr is not None else s)
    return out


def point_adjust(pred, labels):
    # a whole true anomaly segment counts as caught if any point in it was flagged
    pred = np.asarray(pred, dtype=bool).copy()
    lab = np.asarray(labels).astype(bool)
    edges = np.diff(np.concatenate(([0], lab.astype(np.int8), [0])))
    for s, e in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
        if pred[s:e].any():
            pred[s:e] = True
    return pred


def prf(pred, labels):
    pred = np.asarray(pred, dtype=bool)
    lab = np.asarray(labels).astype(bool)
    tp = int((pred & lab).sum())
    p = tp / pred.sum() if pred.sum() else 0.0
    r = tp / lab.sum() if lab.sum() else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def average_precision(labels, score):
    from sklearn.metrics import average_precision_score
    labels = np.asarray(labels).astype(int)
    return float(average_precision_score(labels, score)) if labels.any() else float("nan")


def evaluate(errs, cfg, rule, alpha=ALPHA):
    v, t = scores(errs, cfg, alpha)
    pred = flags(rule, v, t)
    p, r, f1 = prf(pred, errs.labels)
    return {"ap": average_precision(errs.labels, t), "prec": p, "rec": r, "f1": f1,
            "pa_f1": prf(point_adjust(pred, errs.labels), errs.labels)[2],
            "flagged": float(pred.mean())}


def rank_configs(errs_by_pair, configs, alpha=ALPHA):
    """Threshold-free comparison (average precision), so no threshold choice is mixed in.
    errs_by_pair[(clip, tail)] = {machine: MachineErrors}"""
    rows = []
    for cfg in configs:
        per_machine = errs_by_pair[(cfg.clip_margin, cfg.tail)]
        aps = [average_precision(e.labels, scores(e, cfg, alpha)[1]) for e in per_machine.values()]
        rows.append({"config": cfg.label(), "clip": cfg.clip_margin, "tail": cfg.tail, "normalize": cfg.normalize,
                     "topk": cfg.topk, "mean_ap": float(np.nanmean(aps)), "cfg": cfg})
    return pd.DataFrame(rows).sort_values("mean_ap", ascending=False).reset_index(drop=True)


def rank_alphas(per_machine, cfg, alphas=(1.0, 0.5, 0.25, 0.1)):
    """How much smoothing helps. alpha=1.0 means none; smaller smooths more but smears short spikes."""
    rows = []
    for a in alphas:
        aps = [average_precision(e.labels, scores(e, cfg, a)[1]) for e in per_machine.values()]
        rows.append({"alpha": a, "mean_ap": float(np.nanmean(aps))})
    return pd.DataFrame(rows).sort_values("mean_ap", ascending=False).reset_index(drop=True)


def rank_rules(per_machine, cfg, rules, alpha=ALPHA):
    rows = []
    for rule in rules:
        res = [evaluate(e, cfg, rule, alpha) for e in per_machine.values()]
        rows.append({"rule": rule.name, "f1": np.mean([r["f1"] for r in res]),
                     "pa_f1": np.mean([r["pa_f1"] for r in res]),
                     "prec": np.mean([r["prec"] for r in res]), "rec": np.mean([r["rec"] for r in res]),
                     "flagged": np.mean([r["flagged"] for r in res]), "rule_obj": rule})
    return pd.DataFrame(rows).sort_values("f1", ascending=False).reset_index(drop=True)


def rank_rule_grid(per_machine, cfg, rules, alpha=ALPHA):
    """Same as rank_rules but scores each machine once, so a big grid stays cheap."""
    prepared = [(scores(e, cfg, alpha), e.labels, {}) for e in per_machine.values()]
    rows = []
    for rule in rules:
        res = []
        for (v, t), y, cache in prepared:
            key = (rule.kind, rule.value, rule.clip_history, rule.window)   # the debounce variants share one pass
            if key not in cache:
                cache[key] = _over(rule, v, t)
            pred = postprocess(cache[key], rule.min_run, rule.hold)
            p, r, f1 = prf(pred, y)
            res.append((p, r, f1, prf(point_adjust(pred, y), y)[2], pred.mean()))
        m = np.mean(res, axis=0)
        rows.append({"rule": rule.name, "f1": m[2], "pa_f1": m[3], "prec": m[0], "rec": m[1],
                     "flagged": m[4], "rule_obj": rule})
    return pd.DataFrame(rows).sort_values("f1", ascending=False).reset_index(drop=True)


def final_report(base_errs, new_errs, base_cfg, base_rule, new_cfg, new_rule, new_alpha=ALPHA, base_alpha=ALPHA):
    """Before / after per machine. Run it on machines that were NOT used to pick new_cfg / new_rule."""
    rows = []
    for name in new_errs:
        b = evaluate(base_errs[name], base_cfg, base_rule, base_alpha)
        a = evaluate(new_errs[name], new_cfg, new_rule, new_alpha)
        rows.append({"machine": name,
                     "f1_before": b["f1"], "f1_after": a["f1"],
                     "pa_f1_before": b["pa_f1"], "pa_f1_after": a["pa_f1"],
                     "ap_before": b["ap"], "ap_after": a["ap"]})
    return pd.DataFrame(rows).set_index("machine")


# ---- protocol comparison: best-F1 sweeps (how many published results are scored) ----

def segments(labels):
    lab = np.asarray(labels).astype(np.int8)
    edges = np.diff(np.concatenate(([0], lab, [0])))
    return np.where(edges == 1)[0], np.where(edges == -1)[0]          # start, end (exclusive)


def f1_counts(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def counts_at(pred, labels, pa):
    pred = np.asarray(pred, dtype=bool)
    if pa:
        pred = point_adjust(pred, labels)
    lab = np.asarray(labels).astype(bool)
    return int((pred & lab).sum()), int((pred & ~lab).sum()), int((~pred & lab).sum())


def best_f1(score, labels, pa=True, n_thresholds=500):
    """Highest F1 over all thresholds, using the test labels to pick it (an oracle, not deployable).
    pa=True is the point-adjusted version that the usual SMD tables use."""
    s = np.asarray(score, dtype=np.float64)
    lab = np.asarray(labels).astype(bool)
    if not lab.any():
        return dict(f1=0.0, prec=0.0, rec=0.0, thr=float("nan"), tp=0, fp=0, fn=0)
    cand = np.unique(np.quantile(s, np.linspace(0.0, 1.0, n_thresholds)))
    out_sorted = np.sort(s[~lab])
    in_sorted = np.sort(s[lab])
    total_pos = int(lab.sum())
    if pa:
        starts, ends = segments(lab)
        seg_max = np.array([s[a:b].max() for a, b in zip(starts, ends)])
        seg_len = ends - starts
    best = dict(f1=-1.0)
    for t in cand:
        fp = len(out_sorted) - int(np.searchsorted(out_sorted, t, side="right"))
        if pa:
            caught = seg_max > t
            tp = int(seg_len[caught].sum())
        else:
            tp = len(in_sorted) - int(np.searchsorted(in_sorted, t, side="right"))
        fn = total_pos - tp
        p, r, f1 = f1_counts(tp, fp, fn)
        if f1 > best["f1"]:
            best = dict(f1=f1, prec=p, rec=r, thr=float(t), tp=tp, fp=fp, fn=fn)
    return best


def segment_recall(pred, labels):
    starts, ends = segments(labels)
    if len(starts) == 0:
        return float("nan")
    pred = np.asarray(pred, dtype=bool)
    return float(np.mean([pred[a:b].any() for a, b in zip(starts, ends)]))


def pooled_f1(rows):
    """rows: dicts with tp, fp, fn per machine -> one F1 from the summed counts."""
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
    return f1_counts(tp, fp, fn)


def zscore_baseline(train, test, alpha=ALPHA):
    # no model at all: how far the readings are from their normal range
    mu, sd = train.mean(axis=0), train.std(axis=0) + 1e-6
    return ema(np.abs((test - mu) / sd).mean(axis=1), alpha)


def evaluate_scores(val_score, test_score, labels, rule):
    """Like evaluate(), for scores that were already built (ensembles, blends)."""
    pred = flags(rule, val_score, test_score)
    p, r, f1 = prf(pred, labels)
    return {"ap": average_precision(labels, test_score), "prec": p, "rec": r, "f1": f1,
            "pa_f1": prf(point_adjust(pred, labels), labels)[2], "flagged": float(pred.mean())}


def grid_on_scores(items, rules):
    """items: list of (val_score, test_score, labels), one per machine. Same table as rank_rule_grid."""
    prepared = [((v, t), y, {}) for v, t, y in items]
    rows = []
    for rule in rules:
        res = []
        for (v, t), y, cache in prepared:
            key = (rule.kind, rule.value, rule.clip_history, rule.window)
            if key not in cache:
                cache[key] = _over(rule, v, t)
            pred = postprocess(cache[key], rule.min_run, rule.hold)
            p, r, f1 = prf(pred, y)
            res.append((p, r, f1, prf(point_adjust(pred, y), y)[2], pred.mean()))
        m = np.mean(res, axis=0)
        rows.append({"rule": rule.name, "f1": m[2], "pa_f1": m[3], "prec": m[0], "rec": m[1],
                     "flagged": m[4], "rule_obj": rule})
    return pd.DataFrame(rows).sort_values("f1", ascending=False).reset_index(drop=True)
