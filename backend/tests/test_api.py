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
