import numpy as np

from app.artifacts import build_artifact
from app.config import Settings

N_FEATURES = 4
SEQ_LEN = 20


def fake_scorer(windows):
    # stand-in for the LSTM: pretends every window should look like a flat 0.5 signal
    return ((windows - 0.5) ** 2).mean(axis=1)


def signal(start, n, seed=0):
    # four noisy sine "sensors" with short periods, scaled into roughly 0..1
    t = np.arange(start, start + n)[:, None]
    periods = np.array([7.0, 9.0, 11.0, 13.0])
    noise = np.random.default_rng(seed).normal(0, 0.01, (n, N_FEATURES))
    return (0.5 + 0.4 * np.sin(2 * np.pi * t / periods + np.arange(N_FEATURES)) + noise).astype(np.float32)


def make_artifact(machine_id="test-machine"):
    return build_artifact(
        fake_scorer,
        scaler_min=np.zeros(N_FEATURES),
        scaler_scale=np.ones(N_FEATURES),
        val_scaled=signal(0, 1500, seed=1),
        machine_id=machine_id,
        seq_len=SEQ_LEN,
        hidden=8,
        dyn_window=100,
    )


def make_settings(db_path, **overrides):
    return Settings(db_path=str(db_path), secret_key="test-secret", admin_password="pw-for-tests", **overrides)
