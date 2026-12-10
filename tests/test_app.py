"""Automated test suite untuk CloudBMI (Auth + BMI + Flask API + Firestore)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

from main import calculate_bmi, create_app
from storage import (
    DEMO_PASSWORD,
    DEMO_USERNAME,
    FirestoreBMIStorage,
    LocalJsonBMIStorage,
    is_running_on_gae,
)


# --- Fake Firestore Client ---


class FakeSnapshot:
    def __init__(self, doc_id: str, data: dict[str, Any] | None) -> None:
        self.id = doc_id
        self._data = dict(data) if data is not None else None
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any] | None:
        return dict(self._data) if self._data is not None else None


class FakeDocRef:
    def __init__(self, store: dict[str, dict[str, Any]], doc_id: str) -> None:
        self._store = store
        self.id = doc_id

    def set(self, data: dict[str, Any]) -> None:
        self._store[self.id] = dict(data)

    def get(self) -> FakeSnapshot:
        return FakeSnapshot(self.id, self._store.get(self.id))

    def delete(self) -> None:
        self._store.pop(self.id, None)


class FakeCollection:
    def __init__(self, store: dict[str, dict[str, Any]]) -> None:
        self._store = store

    def document(self, doc_id: str | None = None) -> FakeDocRef:
        return FakeDocRef(self._store, doc_id or f"fs-{uuid.uuid4().hex[:8]}")

    def stream(self):
        return [FakeSnapshot(k, v) for k, v in self._store.items()]

    def limit(self, count: int):
        store = self._store

        class _Limited:
            def stream(self):
                return [FakeSnapshot(k, v) for k, v in list(store.items())[:count]]

        return _Limited()


class FakeFirestoreClient:
    def __init__(self) -> None:
        self._collections: dict[str, dict[str, dict[str, Any]]] = {}

    def collection(self, name: str) -> FakeCollection:
        return FakeCollection(self._collections.setdefault(name, {}))


# --- Fixtures ---


@pytest.fixture()
def local_app(tmp_path: Path):
    store = LocalJsonBMIStorage(tmp_path / "cloudbmi.json", seed=False)
    app = create_app(storage=store)
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def firestore_app():
    store = FirestoreBMIStorage(
        records_collection="bmi_records",
        users_collection="users",
        client=FakeFirestoreClient(),
    )
    app = create_app(storage=store)
    app.config["TESTING"] = True
    return app


def login_as_demo(client):
    return client.post(
        "/api/auth/login",
        json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
    )


# --- Tests ---


@pytest.mark.parametrize(
    ("weight", "height", "expected_bmi", "expected_key"),
    [
        (45, 170, 15.6, "underweight"),
        (65, 170, 22.5, "normal"),
        (80, 170, 27.7, "overweight"),
        (95, 170, 32.9, "obese"),
    ],
)
def test_calculate_bmi_categories(weight, height, expected_bmi, expected_key):
    result = calculate_bmi("Fajar", weight, height)
    assert result["bmi"] == expected_bmi
    assert result["status_key"] == expected_key
    assert result["ideal_min_kg"] < result["ideal_max_kg"]


def test_gae_env_detection(monkeypatch):
    monkeypatch.setenv("GAE_ENV", "standard")
    assert is_running_on_gae() is True
    monkeypatch.setenv("GAE_ENV", "local")
    assert is_running_on_gae() is False


def test_unauthenticated_redirects_and_blocks_api(firestore_app):
    client = firestore_app.test_client()
    assert client.get("/").status_code == 302
    assert client.get("/login").status_code == 200
    assert client.get("/api/bmi").status_code == 401
    assert client.post("/api/bmi", json={"name": "A", "weight_kg": 60, "height_cm": 170}).status_code == 401


def test_health_and_cloud_info_public(firestore_app):
    client = firestore_app.test_client()
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["storage"]["backend"] == "Google Cloud Firestore"

    info = client.get("/api/cloud-info")
    assert info.status_code == 200
    assert info.get_json()["app_name"] == "CloudBMI"


@pytest.mark.parametrize("app_fixture", ["local_app", "firestore_app"])
def test_auth_and_bmi_crud_lifecycle(request, app_fixture):
    app = request.getfixturevalue(app_fixture)
    client = app.test_client()

    # Login with wrong password -> 401
    bad_res = client.post("/api/auth/login", json={"username": DEMO_USERNAME, "password": "wrong"})
    assert bad_res.status_code == 401

    # Login with demo account -> 200
    ok_res = login_as_demo(client)
    assert ok_res.status_code == 200
    assert ok_res.get_json()["user"]["username"] == DEMO_USERNAME

    # Dashboard accessible after login
    assert client.get("/").status_code == 200

    # Create BMI record
    create_res = client.post(
        "/api/bmi",
        json={"name": "Andi", "weight_kg": 68, "height_cm": 172},
    )
    assert create_res.status_code == 201
    record = create_res.get_json()["record"]
    assert record["bmi"] == 23.0
    assert record["owner_username"] == DEMO_USERNAME

    # List & summary
    list_res = client.get("/api/bmi")
    assert list_res.status_code == 200
    data = list_res.get_json()
    assert data["summary"]["total"] == 1
    assert data["summary"]["average_bmi"] == 23.0

    # Register second user -> isolated records
    client2 = app.test_client()
    reg_res = client2.post(
        "/api/auth/register",
        json={"full_name": "Mahasiswa Baru", "username": "mhs_01", "password": "password123"},
    )
    assert reg_res.status_code == 201
    assert client2.get("/api/bmi").get_json()["summary"]["total"] == 0
    # Second user cannot delete demo's record
    assert client2.delete(f"/api/bmi/{record['id']}").status_code == 404

    # Original owner can delete
    assert client.delete(f"/api/bmi/{record['id']}").status_code == 200

    # Logout blocks access again
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/bmi").status_code == 401


def test_bmi_validation_errors(local_app):
    client = local_app.test_client()
    login_as_demo(client)
    assert client.post("/api/bmi", json={"name": "A", "weight_kg": 2, "height_cm": 170}).status_code == 400
    assert client.post("/api/bmi", json={"name": "A", "weight_kg": 60, "height_cm": 20}).status_code == 400
    assert client.post("/api/bmi", json={"name": "A", "weight_kg": "abc", "height_cm": 170}).status_code == 400
