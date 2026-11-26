import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from app.detector import MachineDetector
from app.main import create_app

from .helpers import N_FEATURES, fake_scorer, make_artifact, make_settings, signal


@pytest.fixture()
def client(tmp_path):
    settings = make_settings(tmp_path / "api.db", artifact_dir=tmp_path / "no-artifacts")
    with TestClient(create_app(settings)) as c:
        # no torch needed: register a detector that uses the fake scorer
        c.app.state.registry.register(MachineDetector(make_artifact(), fake_scorer, settings))
        yield c


@pytest.fixture()
def auth(client):
    r = client.post("/api/login", json={"username": "admin", "password": "pw-for-tests"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health_is_public(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["machines_loaded"] == 1


def test_login_rejects_bad_credentials(client):
    assert client.post("/api/login", json={"username": "admin", "password": "nope"}).status_code == 401
    assert client.post("/api/login", json={"username": "ghost", "password": "nope"}).status_code == 401


def test_protected_routes_need_a_token(client):
    assert client.get("/api/machines").status_code == 401
    assert client.get("/api/history", params={"machine_id": "test-machine"}).status_code == 401
    assert client.post("/api/predict", json={"machine_id": "test-machine", "readings": [[0.0] * N_FEATURES]}).status_code == 401


def test_logout_revokes_the_token(client, auth):
    assert client.get("/api/me", headers=auth).json()["username"] == "admin"
    assert client.post("/api/logout", headers=auth).status_code == 200
    assert client.get("/api/me", headers=auth).status_code == 401


def test_machines_lists_loaded_models(client, auth):
    body = client.get("/api/machines", headers=auth).json()
    assert body[0]["machine_id"] == "test-machine" and body[0]["n_features"] == N_FEATURES


def test_predict_returns_scores_and_root_cause(client, auth):
    x = signal(2000, 120, seed=3)
    x[80:90, 2] += 3.0
    r = client.post("/api/predict", headers=auth, json={"machine_id": "test-machine", "readings": x.tolist()})
    assert r.status_code == 200
    body = r.json()
    assert body["n_rows"] == 120 and body["n_warmup"] == 19 and body["n_anomalies"] > 0
    flagged = [row for row in body["results"] if row["is_anomaly"]]
    assert flagged[0]["root_causes"][0]["sensor_index"] == 2
    assert body["latency_ms"] < 200


def test_predict_validation(client, auth):
    def post(**kw):
        return client.post("/api/predict", headers=auth, json={"machine_id": "test-machine", **kw})

    assert post(readings=[[1.0, 2.0]]).status_code == 422                       # wrong width
    assert post(readings=[]).status_code == 422                                  # empty
    assert post(readings=[[0.0] * N_FEATURES], timestamps=[]).status_code == 422  # timestamp count
    r = client.post("/api/predict", headers=auth, json={"machine_id": "nope", "readings": [[0.0] * N_FEATURES]})
    assert r.status_code == 404


def test_history_and_incidents(client, auth):
    x = signal(2000, 200, seed=4)
    x[120:130, 2] += 3.0
    for lo in range(0, 200, 50):          # sent as four batches, like a live feed
        r = client.post("/api/predict", headers=auth, json={"machine_id": "test-machine", "readings": x[lo:lo + 50].tolist()})
        assert r.status_code == 200

    h = client.get("/api/history", headers=auth, params={"machine_id": "test-machine", "limit": 1000}).json()
    assert h["count"] == 200 and h["last_id"] == h["readings"][-1]["id"]
    assert len(h["incidents"]) >= 1
    assert h["incidents"][0]["top_sensors"][0]["sensor_index"] == 2

    only = client.get("/api/history", headers=auth, params={"machine_id": "test-machine", "only_anomalies": True}).json()
    assert 0 < only["count"] < 200 and all(row["is_anomaly"] for row in only["readings"])

    mid = h["readings"][99]["id"]
    nxt = client.get("/api/history", headers=auth, params={"machine_id": "test-machine", "after_id": mid, "limit": 10}).json()
    assert [row["id"] for row in nxt["readings"]] == list(range(mid + 1, mid + 11))

    slim = client.get("/api/history", headers=auth, params={"machine_id": "test-machine", "include_values": False, "limit": 5}).json()
    assert slim["readings"][0]["values"] is None


def test_persist_false_keeps_history_empty(client, auth):
    client.post("/api/predict", headers=auth, json={"machine_id": "test-machine", "readings": signal(2000, 30).tolist(), "persist": False})
    h = client.get("/api/history", headers=auth, params={"machine_id": "test-machine"}).json()
    assert h["count"] == 0


def test_small_chunk_replay_scores_after_warmup(client, auth):
    x = signal(2000, 60, seed=6)
    x[40:46, 2] += 3.0
    scored_total = 0
    for idx, lo in enumerate(range(0, len(x), 5)):
        r = client.post(
            "/api/predict",
            headers=auth,
            json={"machine_id": "test-machine", "readings": x[lo:lo + 5].tolist(), "reset": idx == 0},
        )
        assert r.status_code == 200
        scored_total += r.json()["n_scored"]
    assert scored_total == len(x) - 19
    h = client.get("/api/history", headers=auth, params={"machine_id": "test-machine", "limit": 100}).json()
    assert h["count"] == len(x)
    assert all(row["score"] is not None for row in h["readings"][19:])


def test_stream_source_paginates_sequentially(client, auth, tmp_path):
    smd_dir = tmp_path / "smd"
    (smd_dir / "test").mkdir(parents=True)
    lines = [f"{i}.0,{i + 0.1:.1f},{i + 0.2:.1f},{i + 0.3:.1f}" for i in range(7)]
    (smd_dir / "test" / "test-machine.txt").write_text("\n".join(lines), encoding="utf-8")
    client.app.state.settings.smd_dir = smd_dir

    r1 = client.get("/api/stream-source", headers=auth, params={"machine_id": "test-machine", "offset": 0, "limit": 3})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["total_rows"] == 7
    assert d1["offset"] == 0
    assert d1["next_offset"] == 3
    assert d1["has_more"] is True
    assert [row[0] for row in d1["readings"]] == [0.0, 1.0, 2.0]

    r2 = client.get("/api/stream-source", headers=auth, params={"machine_id": "test-machine", "offset": 3, "limit": 3})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["next_offset"] == 6
    assert d2["has_more"] is True
    assert [row[0] for row in d2["readings"]] == [3.0, 4.0, 5.0]

    r3 = client.get("/api/stream-source", headers=auth, params={"machine_id": "test-machine", "offset": 6, "limit": 3})
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["next_offset"] == 7
    assert d3["has_more"] is False
    assert [row[0] for row in d3["readings"]] == [6.0]

    r4 = client.get("/api/stream-source", headers=auth, params={"machine_id": "test-machine", "offset": 7, "limit": 3})
    assert r4.status_code == 200
    d4 = r4.json()
    assert d4["next_offset"] == 7
    assert d4["has_more"] is False
    assert d4["readings"] == []


def test_stream_source_missing_and_invalid_machine(client, auth, tmp_path):
    smd_dir = tmp_path / "empty-smd"
    (smd_dir / "test").mkdir(parents=True)
    (smd_dir / "secret.txt").write_text("0.0,0.0,0.0,0.0\n", encoding="utf-8")
    client.app.state.settings.smd_dir = smd_dir

    assert client.get("/api/stream-source", headers=auth, params={"machine_id": "test-machine"}).status_code == 404
    assert client.get("/api/stream-source", headers=auth, params={"machine_id": "unknown-machine"}).status_code == 404
    assert client.get("/api/stream-source", headers=auth, params={"machine_id": "../secret"}).status_code == 404
    assert client.get("/api/stream-source", params={"machine_id": "test-machine"}).status_code == 401
