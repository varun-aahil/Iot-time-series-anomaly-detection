import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'operator',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    exp INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id TEXT NOT NULL,
    model_type TEXT NOT NULL DEFAULT 'lstm_autoencoder',
    ts REAL NOT NULL,
    values_json TEXT NOT NULL,
    raw_error REAL,
    score REAL,
    thr_dynamic REAL,
    thr_static REAL,
    is_anomaly INTEGER NOT NULL DEFAULT 0,
    root_causes_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_readings_machine_ts ON readings (machine_id, ts);
CREATE INDEX IF NOT EXISTS idx_readings_machine_id ON readings (machine_id, id);
"""


class Database:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            columns = {row["name"] for row in c.execute("PRAGMA table_info(readings)")}
            if "model_type" not in columns:
                c.execute("ALTER TABLE readings ADD COLUMN model_type TEXT NOT NULL DEFAULT 'lstm_autoencoder'")
            c.execute("CREATE INDEX IF NOT EXISTS idx_readings_machine_model_id ON readings (machine_id, model_type, id)")

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA synchronous=NORMAL")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    # users and tokens

    def get_user(self, username):
        with self.conn() as c:
            row = c.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None

    def upsert_user(self, username, password_hash, role="operator"):
        with self.conn() as c:
            c.execute(
                "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(username) DO UPDATE SET password_hash = excluded.password_hash, role = excluded.role",
                (username, password_hash, role, time.time()),
            )

    def revoke_token(self, jti, exp):
        with self.conn() as c:
            c.execute("DELETE FROM revoked_tokens WHERE exp < ?", (int(time.time()),))
            c.execute("INSERT OR IGNORE INTO revoked_tokens (jti, exp) VALUES (?, ?)", (jti, int(exp)))

    def is_revoked(self, jti):
        with self.conn() as c:
            return c.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone() is not None

    # readings

    def insert_readings(self, machine_id, rows, model_type="lstm_autoencoder"):
        data = [
            (
                machine_id,
                model_type,
                r["ts"],
                json.dumps(r["values"]),
                r["raw_error"],
                r["score"],
                r["thr_dynamic"],
                r["thr_static"],
                1 if r["is_anomaly"] else 0,
                json.dumps(r["root_causes"]) if r["root_causes"] else None,
            )
            for r in rows
        ]
        with self.conn() as c:
            c.executemany(
                "INSERT INTO readings (machine_id, model_type, ts, values_json, raw_error, score, thr_dynamic, "
                "thr_static, is_anomaly, root_causes_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                data,
            )

    @staticmethod
    def _filters(machine_id, start, end, after_id, only_anomalies, model_type="lstm_autoencoder"):
        where, args = ["machine_id = ?", "model_type = ?"], [machine_id, model_type]
        if start is not None:
            where.append("ts >= ?")
            args.append(start)
        if end is not None:
            where.append("ts <= ?")
            args.append(end)
        if after_id is not None:
            where.append("id > ?")
            args.append(after_id)
        if only_anomalies:
            where.append("is_anomaly = 1")
        return " AND ".join(where), args

    def fetch_readings(self, machine_id, start=None, end=None, after_id=None, limit=500, only_anomalies=False,
                       model_type="lstm_autoencoder"):
        # newest `limit` rows (oldest first), or the next `limit` rows after after_id
        where, args = self._filters(machine_id, start, end, after_id, only_anomalies, model_type)
        order = "ASC" if after_id is not None else "DESC"
        with self.conn() as c:
            rows = c.execute(
                f"SELECT * FROM readings WHERE {where} ORDER BY id {order} LIMIT ?", args + [limit]
            ).fetchall()
        out = [self._decode(r) for r in rows]
        if after_id is None:
            out.reverse()
        return out

    def fetch_incident_rows(self, machine_id, start=None, end=None, limit=20000, model_type="lstm_autoencoder"):
        where, args = self._filters(machine_id, start, end, None, False, model_type)
        with self.conn() as c:
            rows = c.execute(
                "SELECT id, ts, score, is_anomaly, root_causes_json FROM readings "
                f"WHERE {where} ORDER BY id DESC LIMIT ?",
                args + [limit],
            ).fetchall()
        out = [self._decode(r) for r in rows]
        out.reverse()
        return out

    def count_readings(self, machine_id, model_type="lstm_autoencoder"):
        with self.conn() as c:
            row = c.execute(
                "SELECT count(*) FROM readings WHERE machine_id = ? AND model_type = ?",
                (machine_id, model_type),
            ).fetchone()
        return int(row[0])

    @staticmethod
    def _decode(row):
        d = dict(row)
        out = {
            "id": d["id"],
            "model_type": d.get("model_type", "lstm_autoencoder"),
            "ts": d["ts"],
            "score": d.get("score"),
            "is_anomaly": bool(d["is_anomaly"]),
            "root_causes": json.loads(d["root_causes_json"]) if d.get("root_causes_json") else None,
        }
        if "values_json" in d:
            out.update(
                values=json.loads(d["values_json"]),
                raw_error=d["raw_error"],
                thr_dynamic=d["thr_dynamic"],
                thr_static=d["thr_static"],
            )
        return out
