import tempfile
import time
from pathlib import Path

import jwt

from app.db import Database
from app.security import create_token, decode_token, hash_password, verify_password

from .helpers import make_settings


def test_password_hash_roundtrip():
    stored = hash_password("hunter2", iterations=1000)
    assert verify_password("hunter2", stored)
    assert not verify_password("hunter3", stored)
    assert not verify_password("hunter2", "garbage")


def test_token_roundtrip_and_tampering():
    settings = make_settings("unused.db")
    token, exp = create_token(settings, "ana", "operator")
    payload = decode_token(settings, token)
    assert payload["sub"] == "ana" and payload["exp"] == exp and payload["jti"]

    other = make_settings("unused.db")
    other.secret_key = "a different key"
    try:
        decode_token(other, token)
    except jwt.PyJWTError:
        return
    raise AssertionError("token signed with another key should be rejected")


def test_expired_token_rejected():
    settings = make_settings("unused.db", token_ttl_minutes=-1)
    token, _ = create_token(settings, "ana", "operator")
    try:
        decode_token(settings, token)
    except jwt.ExpiredSignatureError:
        return
    raise AssertionError("expired token should be rejected")


def test_users_and_revocation():
    with tempfile.TemporaryDirectory() as d:
        db = Database(Path(d) / "t.db")
        assert db.get_user("ana") is None
        db.upsert_user("ana", "hash1", "operator")
        db.upsert_user("ana", "hash2", "admin")
        user = db.get_user("ana")
        assert user["password_hash"] == "hash2" and user["role"] == "admin"

        assert not db.is_revoked("abc")
        db.revoke_token("abc", int(time.time()) + 60)
        assert db.is_revoked("abc")


def _row(ts, anomaly=False, score=0.1):
    return {
        "ts": ts, "values": [1.0, 2.0], "raw_error": score, "score": score, "thr_dynamic": 0.5,
        "thr_static": 0.6, "is_anomaly": anomaly,
        "root_causes": [{"sensor_index": 1, "sensor_name": "s1", "ratio": 4.0}] if anomaly else None,
    }


def test_readings_store_and_query():
    with tempfile.TemporaryDirectory() as d:
        db = Database(Path(d) / "t.db")
        db.insert_readings("m1", [_row(float(i), anomaly=(i in (3, 4))) for i in range(10)])
        db.insert_readings("m2", [_row(100.0)])

        newest = db.fetch_readings("m1", limit=4)
        assert [r["ts"] for r in newest] == [6.0, 7.0, 8.0, 9.0]          # newest rows, oldest first

        after = db.fetch_readings("m1", after_id=newest[1]["id"], limit=10)
        assert [r["ts"] for r in after] == [8.0, 9.0]

        flagged = db.fetch_readings("m1", only_anomalies=True)
        assert [r["ts"] for r in flagged] == [3.0, 4.0]
        assert flagged[0]["root_causes"][0]["sensor_index"] == 1

        windowed = db.fetch_readings("m1", start=2.0, end=5.0, limit=100)
        assert [r["ts"] for r in windowed] == [2.0, 3.0, 4.0, 5.0]

        light = db.fetch_incident_rows("m1")
        assert len(light) == 10 and "values" not in light[0]
        assert len(db.fetch_readings("m2")) == 1
