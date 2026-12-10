"""Layer penyimpanan CloudBMI (Users + Riwayat BMI) untuk Google Cloud Firestore & mode lokal."""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash


class StorageError(RuntimeError):
    """Error ketika koneksi atau operasi penyimpanan gagal."""


DEMO_USERNAME = "demo"
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "cloudbmi123")
DEMO_FULL_NAME = "Akun Uji Coba"


def utc_now_iso() -> str:
    """Mengembalikan waktu UTC saat ini dalam format ISO-8601."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_firestore_client() -> Any:
    """Membuat client Google Cloud Firestore via GOOGLE_CREDENTIALS_JSON atau ADC (GAE)."""
    try:
        from google.cloud import firestore  # type: ignore

        creds_json = os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip()
        if creds_json:
            from google.oauth2 import service_account  # type: ignore

            info = json.loads(creds_json)
            creds = service_account.Credentials.from_service_account_info(info)
            return firestore.Client(project=info.get("project_id"), credentials=creds)

        return firestore.Client()
    except Exception as exc:
        raise StorageError(
            "Gagal terhubung ke Google Cloud Firestore. Pastikan Firestore sudah dibuat "
            "dan kredensial (GOOGLE_CREDENTIALS_JSON atau ADC di GAE) sudah benar, "
            "atau jalankan dengan STORAGE_BACKEND=local untuk uji coba lokal. "
            f"Detail: {exc}"
        ) from exc


class FirestoreBMIStorage:
    """Penyimpanan produksi menggunakan Google Cloud Firestore (Native Mode)."""

    def __init__(
        self,
        records_collection: str = "bmi_records",
        users_collection: str = "users",
        client: Any | None = None,
    ) -> None:
        self.records_collection = records_collection
        self.users_collection = users_collection
        self._client = client if client is not None else build_firestore_client()
        self._demo_checked = False

    @property
    def backend_name(self) -> str:
        return "Google Cloud Firestore"

    @property
    def _records(self) -> Any:
        return self._client.collection(self.records_collection)

    @property
    def _users(self) -> Any:
        return self._client.collection(self.users_collection)

    def ensure_demo_user(self) -> None:
        """Memastikan akun demo siap pakai selalu tersedia untuk uji coba dosen."""
        if self._demo_checked:
            return
        try:
            doc_ref = self._users.document(DEMO_USERNAME)
            if not doc_ref.get().exists:
                doc_ref.set(
                    {
                        "username": DEMO_USERNAME,
                        "full_name": DEMO_FULL_NAME,
                        "password_hash": generate_password_hash(DEMO_PASSWORD),
                        "created_at": utc_now_iso(),
                    }
                )
            self._demo_checked = True
        except Exception as exc:
            raise StorageError(f"Gagal inisialisasi akun demo di Firestore: {exc}") from exc

    def health_check(self) -> dict[str, Any]:
        try:
            list(self._records.limit(1).stream())
            return {
                "connected": True,
                "backend": self.backend_name,
                "collection": self.records_collection,
            }
        except Exception as exc:
            raise StorageError(f"Firestore health check gagal: {exc}") from exc

    # --- Users ---

    def get_user(self, username: str) -> dict[str, Any] | None:
        self.ensure_demo_user()
        key = username.strip().lower()
        try:
            doc = self._users.document(key).get()
            if not doc.exists:
                return None
            return dict(doc.to_dict() or {})
        except Exception as exc:
            raise StorageError(f"Gagal membaca data user dari Firestore: {exc}") from exc

    def create_user(self, username: str, password: str, full_name: str) -> dict[str, Any]:
        self.ensure_demo_user()
        key = username.strip().lower()
        try:
            doc_ref = self._users.document(key)
            if doc_ref.get().exists:
                raise ValueError("Username sudah terdaftar. Gunakan username lain.")
            user_doc = {
                "username": key,
                "full_name": full_name.strip() or key,
                "password_hash": generate_password_hash(password),
                "created_at": utc_now_iso(),
            }
            doc_ref.set(user_doc)
            return {"username": user_doc["username"], "full_name": user_doc["full_name"]}
        except ValueError:
            raise
        except Exception as exc:
            raise StorageError(f"Gagal menyimpan user baru ke Firestore: {exc}") from exc

    def verify_user(self, username: str, password: str) -> dict[str, Any] | None:
        user = self.get_user(username)
        if not user:
            return None
        if not check_password_hash(str(user.get("password_hash", "")), password):
            return None
        return {"username": user["username"], "full_name": user.get("full_name", user["username"])}

    # --- BMI Records ---

    def list_records(self, owner_username: str) -> list[dict[str, Any]]:
        owner = owner_username.strip().lower()
        try:
            records = []
            for doc in self._records.stream():
                data = doc.to_dict() or {}
                if data.get("owner_username") == owner:
                    records.append({"id": doc.id, **data})
            records.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)
            return records
        except Exception as exc:
            raise StorageError(f"Gagal membaca riwayat dari Firestore: {exc}") from exc

    def add_record(self, owner_username: str, data: dict[str, Any]) -> dict[str, Any]:
        record = {
            **data,
            "owner_username": owner_username.strip().lower(),
            "created_at": utc_now_iso(),
        }
        try:
            doc_ref = self._records.document()
            doc_ref.set(record)
            return {"id": doc_ref.id, **record}
        except Exception as exc:
            raise StorageError(f"Gagal menyimpan data ke Firestore: {exc}") from exc

    def delete_record(self, owner_username: str, record_id: str) -> bool:
        owner = owner_username.strip().lower()
        try:
            doc_ref = self._records.document(record_id)
            snap = doc_ref.get()
            if not snap.exists:
                return False
            data = snap.to_dict() or {}
            if data.get("owner_username") != owner:
                return False
            doc_ref.delete()
            return True
        except Exception as exc:
            raise StorageError(f"Gagal menghapus data di Firestore: {exc}") from exc


class LocalJsonBMIStorage:
    """Penyimpanan file JSON lokal khusus untuk preview & testing di laptop."""

    def __init__(self, file_path: str | Path = "local_data/cloudbmi.json", *, seed: bool = True) -> None:
        self.file_path = Path(file_path)
        self._lock = threading.Lock()
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self._write(self._initial_data(seed=seed))

    @property
    def backend_name(self) -> str:
        return "Local JSON (Dev Mode)"

    @staticmethod
    def _initial_data(*, seed: bool) -> dict[str, Any]:
        now = utc_now_iso()
        users = {
            DEMO_USERNAME: {
                "username": DEMO_USERNAME,
                "full_name": DEMO_FULL_NAME,
                "password_hash": generate_password_hash(DEMO_PASSWORD),
                "created_at": now,
            }
        }
        records = []
        if seed:
            records = [
                {
                    "id": "demo-bmi-1",
                    "owner_username": DEMO_USERNAME,
                    "name": "Budi Santoso",
                    "weight_kg": 64.0,
                    "height_cm": 170.0,
                    "bmi": 22.1,
                    "category": "Normal (Ideal)",
                    "status_key": "normal",
                    "ideal_min_kg": 53.5,
                    "ideal_max_kg": 72.0,
                    "advice": "Berat badan ideal! Pertahankan pola makan seimbang dan rutin berolahraga.",
                    "created_at": now,
                },
                {
                    "id": "demo-bmi-2",
                    "owner_username": DEMO_USERNAME,
                    "name": "Siti Rahma",
                    "weight_kg": 50.0,
                    "height_cm": 162.0,
                    "bmi": 19.1,
                    "category": "Normal (Ideal)",
                    "status_key": "normal",
                    "ideal_min_kg": 48.6,
                    "ideal_max_kg": 65.3,
                    "advice": "Berat badan ideal! Pertahankan pola makan seimbang dan rutin berolahraga.",
                    "created_at": now,
                },
            ]
        return {"users": users, "records": records}

    def _read(self) -> dict[str, Any]:
        raw = self.file_path.read_text(encoding="utf-8").strip()
        if not raw:
            return self._initial_data(seed=False)
        data = json.loads(raw)
        if not isinstance(data, dict) or "users" not in data or "records" not in data:
            return self._initial_data(seed=False)
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.file_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def health_check(self) -> dict[str, Any]:
        return {"connected": True, "backend": self.backend_name, "path": str(self.file_path)}

    def get_user(self, username: str) -> dict[str, Any] | None:
        key = username.strip().lower()
        with self._lock:
            user = self._read()["users"].get(key)
            return dict(user) if user else None

    def create_user(self, username: str, password: str, full_name: str) -> dict[str, Any]:
        key = username.strip().lower()
        with self._lock:
            db = self._read()
            if key in db["users"]:
                raise ValueError("Username sudah terdaftar. Gunakan username lain.")
            db["users"][key] = {
                "username": key,
                "full_name": full_name.strip() or key,
                "password_hash": generate_password_hash(password),
                "created_at": utc_now_iso(),
            }
            self._write(db)
            return {"username": key, "full_name": db["users"][key]["full_name"]}

    def verify_user(self, username: str, password: str) -> dict[str, Any] | None:
        user = self.get_user(username)
        if not user:
            return None
        if not check_password_hash(str(user.get("password_hash", "")), password):
            return None
        return {"username": user["username"], "full_name": user.get("full_name", user["username"])}

    def list_records(self, owner_username: str) -> list[dict[str, Any]]:
        owner = owner_username.strip().lower()
        with self._lock:
            records = [r for r in self._read()["records"] if r.get("owner_username") == owner]
            records.sort(key=lambda r: str(r.get("created_at", "")), reverse=True)
            return records

    def add_record(self, owner_username: str, data: dict[str, Any]) -> dict[str, Any]:
        record = {
            "id": uuid.uuid4().hex[:10],
            **data,
            "owner_username": owner_username.strip().lower(),
            "created_at": utc_now_iso(),
        }
        with self._lock:
            db = self._read()
            db["records"].append(record)
            self._write(db)
        return record

    def delete_record(self, owner_username: str, record_id: str) -> bool:
        owner = owner_username.strip().lower()
        with self._lock:
            db = self._read()
            before = len(db["records"])
            db["records"] = [
                r
                for r in db["records"]
                if not (r.get("id") == record_id and r.get("owner_username") == owner)
            ]
            if len(db["records"]) == before:
                return False
            self._write(db)
            return True


def is_running_on_gae() -> bool:
    """True jika berjalan di Google App Engine Standard."""
    return os.getenv("GAE_ENV", "").strip() == "standard"


def is_running_on_render() -> bool:
    """True jika berjalan di Render.com PaaS."""
    return bool(os.getenv("RENDER", "").strip())


def is_running_on_vercel() -> bool:
    """True jika berjalan di Vercel Cloud PaaS."""
    return bool(os.getenv("VERCEL", "").strip())


def create_storage() -> FirestoreBMIStorage | LocalJsonBMIStorage:
    """Memilih backend penyimpanan: Firestore di Cloud / saat GOOGLE_CREDENTIALS_JSON diset."""
    records_col = os.getenv("FIRESTORE_COLLECTION", "bmi_records").strip() or "bmi_records"
    users_col = os.getenv("FIRESTORE_USERS_COLLECTION", "users").strip() or "users"

    if (
        is_running_on_gae()
        or is_running_on_vercel()
        or os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip()
    ):
        return FirestoreBMIStorage(records_collection=records_col, users_collection=users_col)

    backend = os.getenv("STORAGE_BACKEND", "firestore").strip().lower()
    if backend == "local":
        path = os.getenv("LOCAL_DATA_PATH", "local_data/cloudbmi.json")
        return LocalJsonBMIStorage(file_path=path, seed=True)

    return FirestoreBMIStorage(records_collection=records_col, users_collection=users_col)
