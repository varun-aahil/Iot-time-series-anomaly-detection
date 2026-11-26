"""Replay SMD test readings through the API in small batches."""
import argparse
from datetime import datetime, timezone
import getpass
import json
from pathlib import Path
import time
import urllib.request

BASE = "https://raw.githubusercontent.com/NetManAIOps/OmniAnomaly/master/ServerMachineDataset"


def call(url, body=None, token=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


parser = argparse.ArgumentParser()
parser.add_argument("--api", default="http://localhost:8000")
parser.add_argument("--machine", default="machine-1-1")
parser.add_argument("--model-type", choices=("lstm_autoencoder", "omnianomaly"), default="lstm_autoencoder")
parser.add_argument("--user", default="admin")
parser.add_argument("--password", help="if omitted, prompt without echoing it")
parser.add_argument("--data-file", type=Path, help="use a local comma-separated SMD test file")
parser.add_argument("--chunk", type=int, default=10, help="rows per request")
parser.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
parser.add_argument("--sample-interval", type=float, default=1.0, help="seconds represented by each replayed row")
parser.add_argument("--start", type=int, default=0, help="first test row to send")
parser.add_argument("--limit", type=int, default=3000, help="how many rows to send")
args = parser.parse_args()

if args.chunk < 1 or args.delay < 0 or args.sample_interval <= 0 or args.start < 0 or args.limit < 1:
    parser.error("chunk and limit must be positive; delay and start cannot be negative; sample interval must be positive")

password = args.password or getpass.getpass(f"Password for {args.user}: ")
token = call(f"{args.api}/api/login", {"username": args.user, "password": password})["access_token"]
machines = call(f"{args.api}/api/machines?model_type={args.model_type}", token=token)
machine_info = next((item for item in machines if item["machine_id"] == args.machine), None)
if machine_info is None:
    parser.error(f"unknown or unloaded machine: {args.machine}")
if not any(model["model_type"] == args.model_type and model["available"] for model in machine_info["available_models"]):
    parser.error(f"{args.model_type} has not been trained for {args.machine}")
seq_len = machine_info["seq_len"]

if args.data_file:
    source = args.data_file.read_text(encoding="utf-8-sig")
    print(f"reading {args.data_file}")
else:
    print("downloading test data...")
    with urllib.request.urlopen(f"{BASE}/test/{args.machine}.txt", timeout=60) as r:
        source = r.read().decode()

rows = [[float(v) for v in line.split(",")] for line in source.splitlines() if line.strip()]
rows = rows[args.start:args.start + args.limit]
print(f"sending {len(rows)} rows of {args.machine}")

total_rows = total_scored = total_warmup = 0
total_anomalies = 0
started_at = time.time()
for i in range(0, len(rows), args.chunk):
    batch = rows[i:i + args.chunk]
    out = call(f"{args.api}/api/predict", {
        "machine_id": args.machine,
        "model_type": args.model_type,
        "readings": batch,
        "timestamps": [
            datetime.fromtimestamp(started_at + (i + offset) * args.sample_interval, timezone.utc).isoformat()
            for offset in range(len(batch))
        ],
        "reset": i == 0,
    }, token)
    total_rows += out["n_rows"]
    total_scored += out["n_scored"]
    total_warmup += out["n_warmup"]
    total_anomalies += out["n_anomalies"]
    print(
        f"rows {args.start + i}-{args.start + i + len(batch) - 1}  "
        f"{out['latency_ms']} ms  scored {out['n_scored']}  "
        f"warming {out['n_warmup']}  anomalies {out['n_anomalies']}"
    )
    time.sleep(args.delay)

if total_rows >= seq_len and total_scored == 0:
    print("No rows were scored after a full model window. Check that the API stays running as one worker.")
elif total_rows >= seq_len and total_anomalies == 0:
    print("Scoring completed, but this replay segment contained no rows above the configured threshold.")
