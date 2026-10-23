# Model vs OmniAnomaly on SMD

On the point-adjusted, best-threshold protocol the tuned model scores 0.832 (mean over machines) / 0.868 (pooled), below OmniAnomaly's reported 0.8857.

## What the numbers say

- Tuning moved strict best-threshold F1 from 0.478 to 0.536 (+0.058) and point-adjusted from 0.711 to 0.832.
- Point adjustment inflates everything: random numbers score 0.786 and a plain z-score of the readings (no learning) scores 0.850, versus 0.080 and 0.508 strict. A table of point-adjusted F1 therefore compresses real differences between methods (Kim et al., AAAI 2022).
- Choosing the threshold without labels costs F1: 0.832 with the best threshold, 0.404 with the threshold rule the API uses (strict: 0.536 vs 0.253).
- Fraction of true anomaly segments with at least one alert (deployable threshold): 0.90.
- Weakest machines (point-adjusted, best threshold): machine-3-2 (0.46, 10 segments, 4.7% anomalous), machine-2-6 (0.55, 8 segments, 1.5% anomalous), machine-1-4 (0.55, 12 segments, 3.0% anomalous), machine-3-1 (0.58, 4 segments, 1.1% anomalous), machine-3-9 (0.61, 4 segments, 1.1% anomalous).

## Why a gap, if there is one

- Protocol: published numbers are point-adjusted with a threshold chosen using test labels or POT. Compare like with like (the best-threshold, point-adjusted column), and report the strict numbers next to them.
- Model: OmniAnomaly is a stochastic recurrent model (GRU, VAE with a normalising flow) trained to model the normal distribution of each window; this project is a deterministic LSTM autoencoder scored by reconstruction error. A reconstruction error cannot capture how unusual a window is relative to the normal spread of values, only how far it is from a single reconstruction.
- Data: SMD anomalies are often small shifts in a few of 38 sensors, which are averaged away in a whole-window error. Per-sensor normalisation and worst-k sensors help but do not remove this.
- Search: the tuning used one seed per setting on 8 machines, so differences of about 0.01-0.02 are within noise.

Figures are in tune_run\figures.