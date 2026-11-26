"""Train one OmniAnomaly-style model per SMD machine from normal train files."""
import argparse
from pathlib import Path
import sys

import numpy as np
import torch
from torch.utils.data import DataLoader, TensorDataset

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.artifacts import build_artifact, save_artifact
from app.omnianomaly import OmniAnomaly, OmniScorer
from app.scoring import ScoreConfig, clip_scaled, window_stack


def read_matrix(path):
    values = np.loadtxt(path, delimiter=",", dtype=np.float32)
    if values.ndim == 1:
        values = values.reshape(-1, 1)
    if not np.isfinite(values).all():
        raise ValueError(f"{path} contains NaN or infinite values")
    return values


def scale_from_train(train, values):
    low = train.min(axis=0)
    span = train.max(axis=0) - low
    scale = 1.0 / np.where(span > 0, span, 1.0)
    shift = -low * scale
    return values * scale + shift, shift, scale


def windows(values, seq_len):
    return torch.from_numpy(window_stack(values, seq_len).astype(np.float32, copy=False))


def evaluate(model, loader, device):
    model.eval()
    losses = []
    with torch.no_grad():
        for (batch,) in loader:
            losses.append(float(model.loss(batch.to(device))))
    return float(np.mean(losses))


def train_machine(path, args):
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    raw = read_matrix(path)
    split = int(len(raw) * 0.9)
    if split < args.seq_len + 10 or len(raw) - split < args.seq_len + 10:
        raise ValueError(f"{path.name} is too short for a 90/10 train/validation split")
    train_raw = raw[:split]
    val_raw = raw[split:]
    train_scaled, scaler_min, scaler_scale = scale_from_train(train_raw, train_raw)
    val_scaled, _, _ = scale_from_train(train_raw, val_raw)
    train_scaled = clip_scaled(train_scaled, args.clip_margin)
    val_scaled = clip_scaled(val_scaled, args.clip_margin)

    train_windows = windows(train_scaled, args.seq_len)
    val_windows = windows(val_scaled, args.seq_len)
    train_loader = DataLoader(TensorDataset(train_windows), batch_size=args.batch, shuffle=True)
    val_loader = DataLoader(TensorDataset(val_windows), batch_size=args.batch, shuffle=False)
    device = torch.device(args.device)
    model = OmniAnomaly(args.seq_len, raw.shape[1], args.hidden, args.latent_dim, args.flow_steps, args.dropout).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    best_loss = float("inf")
    best_state = None
    stale = 0
    ran = 0
    for epoch in range(args.epochs):
        model.train()
        for (batch,) in train_loader:
            batch = batch.to(device)
            optimizer.zero_grad(set_to_none=True)
            noisy = batch + torch.randn_like(batch) * args.noise
            loss = model.loss(noisy, target=batch)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
        val_loss = evaluate(model, val_loader, device)
        ran = epoch + 1
        print(f"{path.stem}: epoch {ran}/{args.epochs}, validation loss {val_loss:.5f}")
        if val_loss < best_loss:
            best_loss = val_loss
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
            if stale >= args.patience:
                break

    if best_state is None:
        raise RuntimeError(f"training failed for {path.stem}")
    model.load_state_dict(best_state)
    model.to(device).eval()
    score = ScoreConfig(clip_margin=args.clip_margin, tail=1, normalize=True, topk=3)
    artifact = build_artifact(
        OmniScorer(model, tail=score.tail, device=device),
        scaler_min,
        scaler_scale,
        val_raw * scaler_scale + scaler_min,
        machine_id=path.stem,
        seq_len=args.seq_len,
        hidden=args.hidden,
        ema_alpha=0.1,
        k=5.0,
        dyn_k=5.0,
        dyn_window=150,
        feature_names=[f"sensor_{i}" for i in range(raw.shape[1])],
        state_dict=best_state,
        score=score,
        mode="dynamic",
        dyn_kind="std",
    )
    artifact["model_type"] = "omnianomaly"
    artifact["config"].update({"latent_dim": args.latent_dim, "flow_steps": args.flow_steps, "dropout": args.dropout})
    artifact["training"] = {
        "epochs": ran,
        "validation_loss": best_loss,
        "train_rows": len(train_raw),
        "validation_rows": len(val_raw),
        "optimizer": "AdamW",
        "learning_rate": args.lr,
        "dropout": args.dropout,
        "input_noise": args.noise,
    }
    target = args.output_dir / "omnianomaly" / f"{path.stem}.pt"
    save_artifact(target, artifact)
    print(f"saved {target}")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--data-dir", type=Path, required=True, help="SMD root containing train/*.txt")
parser.add_argument("--machine", help="train one machine; omit to train all train/*.txt files")
parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parents[1] / "artifacts")
parser.add_argument("--seq-len", type=int, default=30)
parser.add_argument("--hidden", type=int, default=32)
parser.add_argument("--latent-dim", type=int, default=8)
parser.add_argument("--flow-steps", type=int, default=4)
parser.add_argument("--batch", type=int, default=64)
parser.add_argument("--lr", type=float, default=0.000578)
parser.add_argument("--weight-decay", type=float, default=0.0)
parser.add_argument("--epochs", type=int, default=60)
parser.add_argument("--patience", type=int, default=8)
parser.add_argument("--clip-margin", type=float, default=1.0)
parser.add_argument("--dropout", type=float, default=0.1)
parser.add_argument("--noise", type=float, default=0.02)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--device", default="cpu")
args = parser.parse_args()

if min(args.seq_len, args.hidden, args.latent_dim, args.batch, args.epochs, args.patience) < 1:
    parser.error("sequence, model, batch, and epoch sizes must be positive")
if args.flow_steps < 0 or args.lr <= 0 or args.clip_margin <= 0:
    parser.error("flow steps cannot be negative; learning rate and clip margin must be positive")
if not 0 <= args.dropout < 1 or args.noise < 0:
    parser.error("dropout must be in [0, 1) and noise cannot be negative")

train_dir = args.data_dir / "train"
paths = [train_dir / f"{args.machine}.txt"] if args.machine else sorted(train_dir.glob("*.txt"))
if not paths or any(not path.is_file() for path in paths):
    parser.error(f"no matching SMD training files found under {train_dir}")

for train_path in paths:
    train_machine(train_path, args)
