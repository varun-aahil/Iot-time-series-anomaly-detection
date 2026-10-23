import pytest

torch = pytest.importorskip("torch")

import numpy as np

from app.artifacts import build_artifact, load_artifact, save_artifact
from app.config import Settings
from app.model import LSTMAutoencoder, TorchScorer, per_feature_errors
from app.registry import ModelRegistry
from app.scoring import ScoreConfig

from .helpers import N_FEATURES, SEQ_LEN, signal


def tiny_artifact(score=None):
    torch.manual_seed(0)
    model = LSTMAutoencoder(SEQ_LEN, N_FEATURES, 8)
    art = build_artifact(
        TorchScorer(model, tail=score.tail if score else None), np.zeros(N_FEATURES), np.ones(N_FEATURES),
        signal(0, 600), machine_id="torch-machine", seq_len=SEQ_LEN, hidden=8, dyn_window=100,
        state_dict=model.state_dict(), score=score,
    )
    return model, art


def test_scorer_shapes():
    model, _ = tiny_artifact()
    windows = np.random.default_rng(0).random((7, SEQ_LEN, N_FEATURES)).astype(np.float32)
    per_feature = TorchScorer(model)(windows)
    assert per_feature.shape == (7, N_FEATURES)


def test_tail_errors():
    model, _ = tiny_artifact()
    windows = np.random.default_rng(0).random((5, SEQ_LEN, N_FEATURES)).astype(np.float32)
    out = per_feature_errors(model, windows, tails=(None, 1, 10))
    with torch.no_grad():
        x = torch.tensor(windows)
        se = ((model(x) - x) ** 2).numpy()
    assert np.allclose(out[None], se.mean(axis=1), atol=1e-6)
    assert np.allclose(out[1], se[:, -1, :], atol=1e-6)
    assert np.allclose(out[10], se[:, -10:, :].mean(axis=1), atol=1e-6)
    assert np.allclose(TorchScorer(model, tail=1)(windows), out[1], atol=1e-6)


def test_artifact_roundtrip_and_registry(tmp_path):
    cfg = ScoreConfig(clip_margin=1.0, tail=1, normalize=True, topk=2)
    model, art = tiny_artifact(cfg)
    save_artifact(tmp_path / "torch-machine.pt", art)

    loaded = load_artifact(tmp_path / "torch-machine.pt")      # weights_only load must succeed
    assert loaded["config"]["n_features"] == N_FEATURES

    registry = ModelRegistry(Settings(artifact_dir=tmp_path, secret_key="x", admin_password="x"))
    registry.load_all()
    detector = registry.get("torch-machine")
    assert detector is not None

    out = detector.process(signal(1000, 60))
    assert sum(o["score"] is not None for o in out) == 60 - (SEQ_LEN - 1)

    # served model must reproduce what the notebook-side model computes
    windows = np.stack([signal(1000, 60)[i:i + SEQ_LEN] for i in range(3)])
    expected = TorchScorer(model, tail=1)(windows)
    again = detector.scorer(windows)
    assert np.allclose(expected, again, atol=1e-6)
    assert detector.score_cfg == cfg
    # and it really is the last-step error, not the whole-window one
    assert not np.allclose(again, TorchScorer(model)(windows), atol=1e-6)


@pytest.mark.parametrize("opts", [dict(), dict(layers=2, dropout=0.1), dict(bidirectional=True),
                                  dict(layers=2, bidirectional=True, latent=4)])
def test_architecture_options_roundtrip(opts, tmp_path):
    torch.manual_seed(0)
    model = LSTMAutoencoder(SEQ_LEN, N_FEATURES, 8, **opts)
    x = torch.rand(3, SEQ_LEN, N_FEATURES)
    assert model(x).shape == x.shape
    art = build_artifact(TorchScorer(model), np.zeros(N_FEATURES), np.ones(N_FEATURES), signal(0, 600),
                         machine_id="arch-machine", seq_len=SEQ_LEN, hidden=8, dyn_window=100,
                         state_dict=model.state_dict(), arch={"layers": opts.get("layers", 1),
                         "bidirectional": opts.get("bidirectional", False), "latent": opts.get("latent")})
    save_artifact(tmp_path / "arch-machine.pt", art)
    registry = ModelRegistry(Settings(artifact_dir=tmp_path, secret_key="x", admin_password="x"))
    registry.load_all()
    w = np.random.default_rng(0).random((2, SEQ_LEN, N_FEATURES)).astype(np.float32)
    assert np.allclose(registry.get("arch-machine").scorer(w), TorchScorer(model)(w), atol=1e-6)
