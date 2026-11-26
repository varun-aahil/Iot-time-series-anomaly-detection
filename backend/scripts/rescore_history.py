"""Fill missing model scores for readings already stored in the demo database."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.registry import ModelRegistry


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--machine", help="only rescore this machine")
parser.add_argument("--model-type", choices=("lstm_autoencoder", "omnianomaly"), default="lstm_autoencoder")
args = parser.parse_args()

settings = Settings.from_env()
connection = sqlite3.connect(settings.db_path, timeout=30)
connection.row_factory = sqlite3.Row
try:
    columns = {row[1] for row in connection.execute("PRAGMA table_info(readings)")}
    has_model_type = "model_type" in columns
    machine_rows = connection.execute(
        "SELECT DISTINCT machine_id FROM readings ORDER BY machine_id"
    ).fetchall()
    machine_ids = [row["machine_id"] for row in machine_rows]
    if args.machine:
        machine_ids = [machine_id for machine_id in machine_ids if machine_id == args.machine]

    registry = ModelRegistry(settings)
    for machine_id in machine_ids:
        if registry.get(machine_id, args.model_type) is None:
            artifact_path = settings.artifact_dir / f"{machine_id}.pt"
            if args.model_type == "omnianomaly":
                artifact_path = settings.artifact_dir / "omnianomaly" / f"{machine_id}.pt"
            if not artifact_path.is_file():
                print(f"skip {machine_id}: no {args.model_type} artifact")
                continue
            detector = registry._from_file(artifact_path)
        else:
            detector = registry.get(machine_id, args.model_type)

        type_filter = " AND model_type = ?" if has_model_type else ""
        query_args = (machine_id, args.model_type) if has_model_type else (machine_id,)
        records = connection.execute(
            f"SELECT id, values_json, score FROM readings WHERE machine_id = ?{type_filter} ORDER BY ts, id",
            query_args,
        ).fetchall()
        if not has_model_type and args.model_type != "lstm_autoencoder":
            print(f"skip {machine_id}: legacy database only contains LSTM history")
            continue
        updates = []
        for start in range(0, len(records), 512):
            batch = records[start:start + 512]
            readings = [json.loads(record["values_json"]) for record in batch]
            outcomes = detector.process(readings, reset=(start == 0))
            for record, outcome in zip(batch, outcomes):
                if record["score"] is not None:
                    continue
                causes = outcome["root_causes"]
                updates.append((
                    outcome["raw_error"],
                    outcome["score"],
                    outcome["threshold_dynamic"],
                    outcome["threshold_static"],
                    int(outcome["is_anomaly"]),
                    json.dumps(causes) if causes else None,
                    record["id"],
                ))

        if updates:
            with connection:
                connection.executemany(
                    "UPDATE readings SET raw_error=?, score=?, thr_dynamic=?, thr_static=?, "
                    "is_anomaly=?, root_causes_json=? WHERE id=? AND score IS NULL",
                    updates,
                )
        scored = sum(row[1] is not None for row in updates)
        anomalies = sum(row[4] for row in updates)
        print(f"{machine_id}: updated {len(updates)} rows, scored {scored}, anomalies {anomalies}")
finally:
    connection.close()
