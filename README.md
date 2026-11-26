# IoT Anomaly Monitor

A demo application for multivariate anomaly detection on the Server Machine Dataset (SMD). It includes per-machine PyTorch models (LSTM autoencoders and an OmniAnomaly-style GRU-VAE with planar flows), a FastAPI scoring API, SQLite history, and a React dashboard.

## Prerequisites

- Python 3.10 or newer
- Node.js 22 or newer and npm 10 or newer

## Run the demo

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and set a stable random `SECRET_KEY` and a strong `ADMIN_PASSWORD`. Then start the API from the `backend` directory:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The admin password is created only when the database has no admin user. If reusing an existing demo database, run `python scripts/create_user.py admin --role admin` from `backend/` and enter the new password at the prompt.

The checked-in `backend/artifacts/` directory contains LSTM autoencoder models for all 28 SMD machines, plus a trained OmniAnomaly (GRU-VAE) artifact for `machine-1-1` under `backend/artifacts/omnianomaly/`. The API docs are at <http://127.0.0.1:8000/docs> and readiness is at <http://127.0.0.1:8000/api/ready>.

### Dashboard

In a second terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL Vite prints (`http://localhost:8080` by default) and sign in with the credentials from `backend/.env`. The frontend defaults to the API at `http://localhost:8000` (override with `VITE_API_BASE_URL`). Set `VITE_USE_MOCK=true` in `frontend/.env` to view the dashboard with demo data and no backend.

### Send demo readings

The dashboard displays data stored by the API. On Live, **Replay saved data** streams sequential chunks from the machine's SMD test file via `GET /api/stream-source` into `POST /api/predict`, remembers the current offset per machine in browser storage so pausing and resuming continues with new readings without looping (wrapping back to row 1 only after reaching the end of the file), and falls back to one non-looping forward pass over stored rows when no SMD test file is present on disk. Replays are saved as new rows. To seed an empty database, run `backend/scripts/replay_smd.py` after starting the API. It downloads the selected SMD test file, so the first run needs network access; use `--data-file` for a local copy.

The replay script assigns one second of simulated time per row by default, so a fast replay does not stretch a few minutes of wall time across multiple hours on the chart. Pass `--sample-interval 60` to represent the SMD minute cadence. To backfill any unscored rows already in SQLite, run `python scripts/rescore_history.py` from `backend/`.

## Model training and evaluation

Training and evaluation are in `backend/notebook/tune_train_improve.ipynb`. Install `backend/requirements-train.txt` before running it. `QUICK_CHECK` defaults to `True`; set it to `False` for the full run. The notebook separates tuning machines from held-out machines, but its summary also includes all-machine oracle metrics; read the generated report for the exact scope and threshold rule.

The saved `backend/notebook/tune_run/` results are experimental outputs. Regenerate the report from the exact exported artifacts before quoting their scores. Point-adjusted F1 and best-threshold F1 are diagnostic benchmark metrics, not expected live-demo performance.

An OmniAnomaly-style sequential VAE with planar flows and a likelihood scorer is available as a second backend architecture. Its trainer reuses the selected LSTM run's 30-step window, 32-unit recurrent width, batch size 64, dropout 0.1, input noise 0.02, and learning rate. Latent width and flow count are architecture-specific. `machine-1-1` is checked in under `backend/artifacts/omnianomaly/`; train additional machines from local SMD `train/*.txt` files using `python scripts/train_omnianomaly.py --data-dir data/ServerMachineDataset --machine machine-1-1` (from `backend/`; pass `--device cuda` on GPU or omit `--machine` to train all machines).

## Configuration & tests

- **Backend env (`backend/.env`)**: `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `ARTIFACT_DIR`, `SMD_DIR`, `DB_PATH`, `THRESHOLD_MODE` (`auto`, `dynamic`, `static`, `either`, `both`), `CORS_ORIGINS`, `CORS_ORIGIN_REGEX`.
- **Frontend env (`frontend/.env`)**: `VITE_API_BASE_URL`, `VITE_USE_MOCK`.
- **Tests**: run `pytest tests` from `backend/` and `npm test` from `frontend/`.

## Evaluation status

The current export is trial t033. On the 20 held-out SMD machines it scored AP 0.499, strict F1 0.210, point-adjusted F1 0.318, precision 0.173, and recall 0.740 at the selected deployable threshold (saved in `backend/notebook/tune_run/final_export_metrics.json`). This shows that the current threshold favors recall and produces many false positives; it is not a production-quality detector.

This repository implements the 38-sensor SMD pipeline only. The PRD's NAB dataset is not implemented or evaluated. Do not present the project's SMD results as NAB results or as a like-for-like comparison with OmniAnomaly; the scoring and threshold protocols differ.

The experiments found little gain from the searched model settings or ensembles, while the threshold materially changes F1. A useful next round should compare per-machine calibration and precision/recall tradeoffs on the tuning machines, then report strict and event-level metrics on held-out machines. Do not choose thresholds from held-out labels.

## Demo-scale limits

- Run one backend worker. On startup, each detector rebuilds its recent scoring context from the latest 150 persisted readings. A new machine with no history needs its first 29 rows to fill the checked-in 30-row window.
- Each machine has one shared stream. Send its readings in order and avoid concurrent producers for the same machine.
- The backend rejects missing, non-finite, and incorrectly sized readings. Rows must use the sensor order expected by that machine's model.
- SQLite retains readings until they are manually removed. This is intended for short demos, not indefinite collection.
