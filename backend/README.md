# IoT Anomaly Monitor: backend

FastAPI service that scores multi-sensor readings with an LSTM autoencoder (one model per machine), raises alerts when the reconstruction error leaves its normal range, and says which sensors caused it. Readings and alerts are stored in SQLite so the dashboard can show history.

Needs Python 3.10 or newer.

## How the parts fit

```mermaid
flowchart LR
    NB[Training notebook<br/>SMD / NAB] -->|export cell| ART[(artifacts/*.pt<br/>weights, scaler,<br/>thresholds)]
    ART --> REG[ModelRegistry<br/>loaded at startup]
    UI[React dashboard<br/>Lovable] -->|JWT + JSON| API[FastAPI<br/>/api/*]
    API --> DET[MachineDetector<br/>window, score, EMA,<br/>threshold, root cause]
    REG --> DET
    API --> DB[(SQLite<br/>users, readings,<br/>revoked tokens)]
    DET --> API
```

```
app/
  main.py          app factory, CORS, router wiring
  config.py        settings from environment variables
  model.py         LSTMAutoencoder (same layer names as the notebook) + TorchScorer
  artifacts.py     build / save / load the per-machine .pt file
  detector.py      streaming scorer: keeps the last 49 rows, EMA and score history per machine
  scoring.py       EMA, dynamic threshold, windowing (numpy only)
  incidents.py     groups consecutive alerts into incidents
  registry.py      loads artifacts, hands out detectors
  db.py            SQLite access
  security.py      password hashing + JWT
  api/             auth, predict, history, machines routes
scripts/           create_user, replay_smd
notebook/          export cell to paste into the training notebook
tests/
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

### 1. Get model files into `artifacts/`

Option A, your trained SMD models: after the notebook has trained all machines, optionally run `notebook/compare_scoring_cell.py` (see below), then paste `notebook/export_artifacts_cell.py` into a new cell at the bottom and run it. It writes `artifacts/machine-1-1.pt` and so on. Check `BACKEND_DIR` at the top points at this folder.


### 2. Run

```bash
export SECRET_KEY="some-long-random-string"
export ADMIN_PASSWORD="pick-a-password"
uvicorn app.main:app --reload
```

Swagger UI is at http://localhost:8000/docs (use **Authorize** and paste the token from `/api/login`).

Run a single worker. Streaming state (last rows, EMA, score history) lives in memory per machine, so `--workers 2` would split one stream across two processes.

### 3. Users and demo traffic

```bash
python scripts/create_user.py alice --role operator   # add --password ... to skip the prompt

# pretend a live feed: sends SMD test rows 10 at a time, once a second
python scripts/replay_smd.py --machine machine-1-1 --user admin --password "pick-a-password"
```

## API

Everything except `/api/login` and `/api/health` needs `Authorization: Bearer <token>`.

| Method | Path | What it does |
|---|---|---|
| POST | `/api/login` | `{username, password}` returns `{access_token, expires_in, username, role}` |
| POST | `/api/logout` | revokes the current token |
| GET | `/api/me` | who the token belongs to |
| GET | `/api/machines` | loaded machines: sensor names, thresholds, window size |
| POST | `/api/predict` | score a batch of readings |
| GET | `/api/history` | stored readings plus incidents |
| GET | `/api/health` | liveness, no auth |

### POST /api/predict

```json
{
  "machine_id": "machine-1-1",
  "readings": [[0.1, 0.2, "... 38 numbers per row"], ["..."]],
  "timestamps": ["2026-10-15T10:00:00Z", "..."],
  "reset": false,
  "persist": true,
  "top_k": 5
}
```

`readings` are raw sensor values, one row per time step. `timestamps` is optional (one per row, ISO 8601, naive means UTC). Without it the server keeps a steady clock `SAMPLE_INTERVAL_SECONDS` apart. `reset` clears the machine's stream state first.

A machine needs 50 rows (`seq_len`) before the first score, so the first 49 rows of a fresh stream come back as `warming_up`. After that, send as many or as few rows per request as you like, the result doesn't depend on how the stream is chunked.

```json
{
  "machine_id": "machine-1-1",
  "n_rows": 10, "n_scored": 10, "n_warmup": 0, "n_anomalies": 1, "latency_ms": 7.4,
  "results": [{
    "index": 3,
    "timestamp": "2026-10-15T10:03:00Z",
    "status": "anomaly",
    "raw_error": 0.0412,
    "score": 0.0388,
    "threshold_dynamic": 0.0301,
    "threshold_static": 0.0345,
    "is_anomaly": true,
    "root_causes": [
      {"sensor_index": 7, "sensor_name": "sensor_7", "error": 0.31, "baseline_error": 0.004, "ratio": 77.5, "share": 0.42}
    ]
  }]
}
```

`status` is `warming_up`, `normal` or `anomaly`. `root_causes` only appears on anomalies, ranked by `ratio` (how many times that sensor's normal error it is now). `share` is its fraction of the total error.

### GET /api/history

Query params: `machine_id` (required), `start`, `end` (ISO 8601), `limit` (default 500, max 5000), `only_anomalies`, `include_values`, `after_id`.

Returns `{machine_id, count, last_id, readings[], incidents[]}`. Without `after_id` you get the newest `limit` rows, oldest first. For live polling, remember `last_id` and ask for `after_id=<last_id>` next time to get only new rows. Incidents are runs of alerts that are no more than 5 normal rows apart, with start, end, peak score and the most blamed sensors.

## How scoring works

Same pipeline as the notebook, with one difference: the dynamic threshold's history is pre-filled from validation scores, so it works from the first scored row.

1. Scale each row with the scaler fitted on that machine's training data. Optionally clip the scaled value to `[-m, 1+m]`, so a reading far outside the training range can't swamp the score.
2. Take the last 50 rows as a window. The LSTM autoencoder reconstructs it and each sensor gets a squared error.
3. Turn the sensor errors into one score per window. Options: average only over the last few time steps (`tail`), divide each sensor's error by its own normal error (`normalize`), average only the worst k sensors (`topk`).
4. Smooth scores with an exponential moving average (alpha 0.25 unless changed).
5. Alert thresholds:
   - dynamic: mean + k std of the previous 150 smoothed scores. The history starts from the last validation scores so there is no cold start. Optionally a score is capped at the current threshold before entering the history (`dyn_clip`), so a long anomaly can't drag its own threshold up.
   - static: mean + k std of the smoothed validation scores, or the largest validation score times a multiplier.
6. For an alert, per-sensor reconstruction error is compared with that sensor's normal error and the biggest offenders are returned.

All of these options live in the artifact (`score`, `config`), so the API serves exactly what the notebook comparison measured. Artifacts exported before the options existed still load and behave as before.

`THRESHOLD_MODE` defaults to `auto`, which uses whatever each machine's artifact was tuned with (dynamic if it says nothing). Set it to `dynamic`, `static`, `either` or `both` to override every machine. `DYN_CLIP_HISTORY` overrides the artifact's clip setting when set.

### Comparing scoring options

`notebook/compare_scoring_cell.py` re-scores the models you already trained (no retraining) under every combination of the options above and prints a before/after table. It picks the scoring and threshold on machine group 1 only and reports on groups 2 and 3, so the final numbers aren't tuned on the machines they're measured on. It also reports point-adjusted F1 next to the strict per-window F1. Run it before `notebook/export_artifacts_cell.py`, which exports with whatever it picked.

## Configuration

Environment variables, all optional. See `.env.example`.

| Variable | Default | |
|---|---|---|
| `SECRET_KEY` | random per start | JWT signing key. Set it or logins reset on restart |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | `admin` / `admin123` | admin created on first start if missing |
| `ARTIFACT_DIR` | `artifacts` | where the `.pt` files are |
| `DB_PATH` | `data/monitor.db` | SQLite file |
| `TOKEN_TTL_MINUTES` | `480` | |
| `THRESHOLD_MODE` | `auto` | `auto` uses each artifact's own setting; or `dynamic`, `static`, `either`, `both` |
| `DYN_CLIP_HISTORY` | unset | `true` / `false` overrides the artifact |
| `SAMPLE_INTERVAL_SECONDS` | `60` | spacing for rows sent without timestamps |
| `MAX_ROWS_PER_REQUEST` | `5000` | |
| `CORS_ORIGINS` | localhost 5173, 3000 | comma separated |
| `CORS_ORIGIN_REGEX` | empty | e.g. `https://.*\.lovable\.app` |

## Using it from a Lovable frontend

Lovable's preview runs on the internet, so it can't reliably reach `localhost` on your machine (some browsers block it). Expose the API with a tunnel, for example `cloudflared tunnel --url http://localhost:8000` or `ngrok http 8000`, put that https URL in the frontend as `VITE_API_BASE_URL`, and add the Lovable URL to `CORS_ORIGINS` or `CORS_ORIGIN_REGEX`.

## Tests

```bash
pytest
```

- `test_scoring`, `test_detector`, `test_score_config`, `test_incidents`, `test_security_db` need only numpy, pandas, PyJWT.
- `test_evaluation` needs pandas and scikit-learn. It includes a check that the notebook comparison and the API raise identical alerts for the same settings.
- `test_api` needs fastapi and httpx. It registers a detector with a stand-in model, so it doesn't need torch.
- `test_model` needs torch and is skipped without it. It checks the weights round-trip through a `.pt` file and that the served model scores exactly like the notebook model.

The tests check, among other things: streaming scores don't depend on batch size, the online EMA and rolling threshold match pandas, an injected spike is flagged and blamed on the right sensor, a logged-out token stops working, and a `/api/predict` call stays under 200 ms.

## Known limits

- Stream state is in memory: restarting the server (or `reset: true`) restarts the 50-row warm-up. History in SQLite is kept.
- SQLite is fine for a project demo. Every row is stored, so for long runs add a cleanup job or move to Postgres.
- JWT logout works through a revoked-token table, checked on every request.
- Accuracy numbers come from the training notebook (per-machine precision, recall, F1 on SMD). The project brief also asks for NAB; the notebook doesn't cover that yet.

## Overnight tuning and retraining

`notebook/tune_train_improve.ipynb` searches model/training settings, retrains the best ones on all 28 machines, picks
scoring + smoothing + threshold on the tuning machines (machine-1-*), reports on the other machines, and writes
`artifacts/*.pt` for the API. Run it from the folder that contains `backend/`.

1. Run once with `QUICK_CHECK = True` (a few minutes, writes to `tune_quick/`) and note the minutes per trial.
2. Set `QUICK_CHECK = False`, adjust `TIME_BUDGET_H` / `N_TRIALS`, run overnight. Stop and rerun any time: finished
   trials (`trials.jsonl`), models and selections are kept in `tune_run/`.

New threshold options (all served identically by the API): `static_pot` (peaks-over-threshold), and `min_run` / `hold`
(an alert needs N rows over the threshold in a row, then stays on for a few more). Artifacts store the model shape, so
2-layer / bidirectional / narrow-bottleneck models load without code changes. Old artifacts still work.
Building a POT threshold needs scipy (notebook side only, not the API).
