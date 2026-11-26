import math

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F


def normal_log_prob(value, mean, logvar):
    return -0.5 * (math.log(2 * math.pi) + logvar + (value - mean).square() * torch.exp(-logvar))


class PlanarFlow(nn.Module):
    def __init__(self, latent_dim):
        super().__init__()
        self.u = nn.Parameter(torch.randn(latent_dim) * 0.05)
        self.w = nn.Parameter(torch.randn(latent_dim) * 0.05)
        self.b = nn.Parameter(torch.zeros(()))

    def forward(self, z):
        wtu = torch.dot(self.w, self.u)
        m = -1.0 + F.softplus(wtu)
        u_hat = self.u + (m - wtu) * self.w / self.w.square().sum().clamp_min(1e-8)
        linear = (z * self.w).sum(dim=-1, keepdim=True) + self.b
        h = torch.tanh(linear)
        psi = (1.0 - h.square()) * self.w
        logdet = torch.log(torch.abs(1.0 + (psi * u_hat).sum(dim=-1)).clamp_min(1e-8))
        return z + u_hat * h, logdet


class OmniAnomaly(nn.Module):
    """Sequential recurrent VAE with planar flows and a Gaussian observation model."""

    def __init__(self, seq_len, n_features, hidden, latent_dim=8, flow_steps=4, dropout=0.1):
        super().__init__()
        self.seq_len = int(seq_len)
        self.n_features = int(n_features)
        self.hidden = int(hidden)
        self.latent_dim = int(latent_dim)
        self.encoder = nn.GRU(n_features, hidden, batch_first=True)
        self.dropout = nn.Dropout(dropout)
        self.prior = nn.GRUCell(latent_dim, hidden)
        self.posterior = nn.Sequential(nn.Linear(hidden + latent_dim, hidden), nn.Tanh())
        self.q_mean = nn.Linear(hidden, latent_dim)
        self.q_logvar = nn.Linear(hidden, latent_dim)
        self.p_mean = nn.Linear(hidden, latent_dim)
        self.p_logvar = nn.Linear(hidden, latent_dim)
        self.flows = nn.ModuleList(PlanarFlow(latent_dim) for _ in range(flow_steps))
        self.decoder = nn.GRUCell(latent_dim, hidden)
        self.emission = nn.Linear(hidden, n_features * 2)

    def forward(self, x, sample=True, target=None):
        encoded, _ = self.encoder(x)
        encoded = self.dropout(encoded)
        batch = x.shape[0]
        z_prev = x.new_zeros(batch, self.latent_dim)
        prior_state = x.new_zeros(batch, self.hidden)
        decoder_state = x.new_zeros(batch, self.hidden)
        px, pz, qz = [], [], []

        for step in range(x.shape[1]):
            prior_state = self.prior(z_prev, prior_state)
            p_mean = self.p_mean(prior_state)
            p_logvar = self.p_logvar(prior_state).clamp(-8.0, 8.0)

            q_state = self.dropout(self.posterior(torch.cat((encoded[:, step], z_prev), dim=-1)))
            q_mean = self.q_mean(q_state)
            q_logvar = self.q_logvar(q_state).clamp(-8.0, 8.0)
            z0 = q_mean + torch.exp(0.5 * q_logvar) * torch.randn_like(q_mean) if sample else q_mean
            log_q = normal_log_prob(z0, q_mean, q_logvar).sum(dim=-1)

            z = z0
            logdet = torch.zeros(batch, device=x.device, dtype=x.dtype)
            for flow in self.flows:
                z, step_logdet = flow(z)
                logdet = logdet + step_logdet
            log_q = log_q - logdet
            log_p = normal_log_prob(z, p_mean, p_logvar).sum(dim=-1)

            decoder_state = self.decoder(z, decoder_state)
            obs_mean, obs_logvar = self.emission(self.dropout(decoder_state)).chunk(2, dim=-1)
            obs_logvar = obs_logvar.clamp(-8.0, 8.0)
            observation = x[:, step] if target is None else target[:, step]
            px.append(normal_log_prob(observation, obs_mean, obs_logvar))
            pz.append(log_p)
            qz.append(log_q)
            z_prev = z

        return {
            "log_prob_x": torch.stack(px, dim=1),
            "log_prob_z": torch.stack(pz, dim=1),
            "log_q_z": torch.stack(qz, dim=1),
        }

    def loss(self, x, target=None):
        out = self(x, sample=True, target=target)
        elbo = out["log_prob_x"].sum(dim=(1, 2)) + out["log_prob_z"].sum(dim=1) - out["log_q_z"].sum(dim=1)
        return -elbo.mean() / (x.shape[1] * x.shape[2])


class OmniScorer:
    """Likelihood-derived positive per-sensor errors for the shared detector pipeline."""

    def __init__(self, model, tail=None, chunk=128, device="cpu"):
        self.model = model.to(device).eval()
        self.tail = tail
        self.chunk = chunk
        self.device = device

    @torch.inference_mode()
    def __call__(self, windows):
        self.model.eval()
        out = []
        for start in range(0, len(windows), self.chunk):
            batch = np.array(windows[start:start + self.chunk], dtype=np.float32, order="C", copy=True)
            x = torch.as_tensor(batch, dtype=torch.float32, device=self.device)
            nll = F.softplus(-self.model(x, sample=False)["log_prob_x"])
            if self.tail is not None:
                nll = nll[:, -self.tail:, :]
            out.append(nll.mean(dim=1).cpu().numpy())
        return np.concatenate(out, axis=0) if out else np.empty((0, self.model.n_features), dtype=np.float32)
