"""Feed an SMD test file into a running API, a few rows at a time, to fake a live stream.

python scripts/replay_smd.py --machine machine-1-1 --user admin --password admin123
"""
import argparse
import json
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
parser.add_argument("--user", default="admin")
parser.add_argument("--password", default="admin123")
parser.add_argument("--chunk", type=int, default=10, help="rows per request")
parser.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
parser.add_argument("--start", type=int, default=0, help="first test row to send")
parser.add_argument("--limit", type=int, default=3000, help="how many rows to send")
args = parser.parse_args()

token = call(f"{args.api}/api/login", {"username": args.user, "password": args.password})["access_token"]

print("downloading test data...")
with urllib.request.urlopen(f"{BASE}/test/{args.machine}.txt", timeout=60) as r:
    rows = [[float(v) for v in line.split(",")] for line in r.read().decode().splitlines() if line.strip()]
rows = rows[args.start:args.start + args.limit]
print(f"sending {len(rows)} rows of {args.machine}")

for i in range(0, len(rows), args.chunk):
    out = call(f"{args.api}/api/predict", {"machine_id": args.machine, "readings": rows[i:i + args.chunk]}, token)
    flag = f"  <- {out['n_anomalies']} anomalous" if out["n_anomalies"] else ""
    print(f"rows {args.start + i}-{args.start + i + len(rows[i:i + args.chunk]) - 1}  {out['latency_ms']} ms{flag}")
    time.sleep(args.delay)
