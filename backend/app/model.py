import numpy as np
import torch
import torch.nn as nn


class LSTMAutoencoder(nn.Module):
    """Defaults reproduce the original single-layer model exactly (same layer names: enc, dec, out),
    so checkpoints trained before the options existed still load."""

    def __init__(self, seq_len, n_features, hidden, layers=1, bidirectional=False, latent=None, dropout=0.0):
        super().__init__()
        self.seq_len = seq_len
        self.layers = layers
        self.dirs = 2 if bidirectional else 1
        between = dropout if layers > 1 else 0.0
        self.enc = nn.LSTM(n_features, hidden, num_layers=layers, batch_first=True,
                           bidirectional=bidirectional, dropout=between)
        z_in = hidden * self.dirs
        latent = latent or z_in
        self.to_z = nn.Identity() if latent == z_in else nn.Linear(z_in, latent)   # narrower bottleneck
        self.drop = nn.Dropout(dropout)
        self.dec = nn.LSTM(latent, hidden, num_layers=layers, batch_first=True, dropout=between)
        self.out = nn.Linear(hidden, n_features)

    def forward(self, x):
        _, (h, _) = self.enc(x)                                   # (layers * dirs, B, H)
        top = h.reshape(self.layers, self.dirs, h.shape[1], h.shape[2])[-1]
        z = top.permute(1, 0, 2).reshape(h.shape[1], -1)          # last layer, both directions joined
        z = self.drop(self.to_z(z)).unsqueeze(1).repeat(1, self.seq_len, 1)
        y, _ = self.dec(z)
        return self.out(y)


@torch.inference_mode()
def per_feature_errors(model, windows, tails=(None,), chunk=512, device="cpu"):
    """Squared reconstruction error per window and sensor, averaged over time.
    tail=None averages all steps, tail=n only the last n. One model pass serves every tail.
    Returns {tail: array (n_windows, n_sensors)}."""
    model.eval()
    out = {t: [] for t in tails}
    for i in range(0, len(windows), chunk):
        batch = np.array(windows[i:i + chunk], dtype=np.float32, order="C", copy=True)
        x = torch.as_tensor(batch, dtype=torch.float32, device=device)
        se = (model(x) - x) ** 2                       # (B, T, F)
        for t in tails:
            part = se if t is None else se[:, -t:, :]
            out[t].append(part.mean(dim=1).cpu().numpy())
    return {t: np.concatenate(v) for t, v in out.items()}


class TorchScorer:
    # windows (N, seq_len, F) -> squared error per window and sensor (N, F)
    def __init__(self, model, tail=None, chunk=512, device="cpu"):
        self.model = model.to(device).eval()
        self.tail = tail
        self.chunk = chunk
        self.device = device

    def __call__(self, windows):
        return per_feature_errors(self.model, windows, (self.tail,), self.chunk, self.device)[self.tail]
