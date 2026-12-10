"""CloudBMI — Aplikasi Kalkulator BMI + Login + Riwayat Cloud (Flask + Firestore)."""

from __future__ import annotations

import os
import platform
import re
from functools import wraps
from typing import Any

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from storage import (
    DEMO_PASSWORD,
    DEMO_USERNAME,
    StorageError,
    create_storage,
    is_running_on_gae,
    is_running_on_render,
    is_running_on_vercel,
)

USERNAME_PATTERN = re.compile(r"^[a-zA-Z0-9_]{3,30}$")


def calculate_bmi(name: str, weight_kg: float, height_cm: float) -> dict[str, Any]:
    """Menghitung skor BMI, kategori WHO, rentang berat ideal, dan saran singkat."""
    clean_name = name.strip() or "Anonim"
    if len(clean_name) > 80:
        raise ValueError("Nama maksimal 80 karakter.")
    if not (10 <= weight_kg <= 500):
        raise ValueError("Berat badan harus antara 10 kg hingga 500 kg.")
    if not (50 <= height_cm <= 260):
        raise ValueError("Tinggi badan harus antara 50 cm hingga 260 cm.")

    height_m = height_cm / 100.0
    bmi = round(weight_kg / (height_m**2), 1)
    ideal_min = round(18.5 * (height_m**2), 1)
    ideal_max = round(24.9 * (height_m**2), 1)

    if bmi < 18.5:
        category = "Kurus (Underweight)"
        status_key = "underweight"
        advice = "Perbanyak asupan nutrisi bergizi seimbang dan protein untuk mencapai berat ideal."
    elif bmi < 25.0:
        category = "Normal (Ideal)"
        status_key = "normal"
        advice = "Berat badan ideal! Pertahankan pola makan seimbang dan rutin berolahraga."
    elif bmi < 30.0:
        category = "Gemuk (Overweight)"
        status_key = "overweight"
        advice = "Kurangi konsumsi gula/lemak jenuh dan tingkatkan aktivitas fisik harian."
    else:
        category = "Obesitas (Obese)"
        status_key = "obese"
        advice = "Disarankan mengatur pola makan terukur, olahraga rutin, dan konsultasi tenaga medis."

    return {
        "name": clean_name,
        "weight_kg": round(weight_kg, 1),
        "height_cm": round(height_cm, 1),
        "bmi": bmi,
        "category": category,
        "status_key": status_key,
        "ideal_min_kg": ideal_min,
        "ideal_max_kg": ideal_max,
        "advice": advice,
    }


def detect_platform_name() -> str:
    if is_running_on_gae():
        return "Google App Engine (Standard)"
    if is_running_on_vercel():
        return "Vercel Cloud PaaS"
    if is_running_on_render():
        return "Render Cloud PaaS"
    return "Local Development"


def create_app(storage: Any | None = None) -> Flask:
    """Factory function aplikasi Flask CloudBMI."""
    app = Flask(__name__)
    app.secret_key = os.getenv("SECRET_KEY", "cloudbmi-dev-secret-key-2026")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    store_holder: dict[str, Any] = {"instance": storage}

    def get_storage():
        if store_holder["instance"] is None:
            store_holder["instance"] = create_storage()
        return store_holder["instance"]

    def current_user() -> dict[str, str] | None:
        user = session.get("user")
        return user if isinstance(user, dict) and user.get("username") else None

    def api_login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if current_user() is None:
                return jsonify({"error": "Silakan login terlebih dahulu."}), 401
            return fn(*args, **kwargs)

        return wrapper

    # --- Web Pages ---

    @app.route("/login")
    def login_page():
        if current_user() is not None:
            return redirect(url_for("index"))
        return render_template(
            "login.html",
            demo_username=DEMO_USERNAME,
            demo_password=DEMO_PASSWORD,
        )

    @app.route("/")
    def index():
        user = current_user()
        if user is None:
            return redirect(url_for("login_page"))
        return render_template("index.html", user=user)

    # --- Auth API ---

    @app.route("/api/auth/login", methods=["POST"])
    def api_login():
        payload = request.get_json(silent=True) or {}
        username = str(payload.get("username", "")).strip().lower()
        password = str(payload.get("password", ""))
        if not username or not password:
            raise ValueError("Username dan password wajib diisi.")

        user = get_storage().verify_user(username, password)
        if user is None:
            return jsonify({"error": "Username atau password salah."}), 401

        session["user"] = user
        return jsonify({"user": user, "message": "Login berhasil."})

    @app.route("/api/auth/register", methods=["POST"])
    def api_register():
        payload = request.get_json(silent=True) or {}
        username = str(payload.get("username", "")).strip().lower()
        full_name = str(payload.get("full_name", "")).strip()
        password = str(payload.get("password", ""))

        if not USERNAME_PATTERN.match(username):
            raise ValueError("Username harus 3–30 karakter (huruf, angka, atau underscore).")
        if len(password) < 6:
            raise ValueError("Password minimal 6 karakter.")
        if len(full_name) > 80:
            raise ValueError("Nama lengkap maksimal 80 karakter.")

        user = get_storage().create_user(username, password, full_name or username)
        session["user"] = user
        return jsonify({"user": user, "message": "Akun berhasil dibuat."}), 201

    @app.route("/api/auth/logout", methods=["POST"])
    def api_logout():
        session.clear()
        return jsonify({"message": "Berhasil keluar."})

    @app.route("/api/auth/me", methods=["GET"])
    @api_login_required
    def api_me():
        return jsonify({"user": current_user()})

    # --- Health & Cloud Info ---

    @app.route("/health", methods=["GET"])
    def health():
        store = get_storage()
        return jsonify(
            {
                "status": "ok",
                "platform": detect_platform_name(),
                "storage": store.health_check(),
            }
        )

    @app.route("/api/cloud-info", methods=["GET"])
    def cloud_info():
        on_cloud = is_running_on_gae() or is_running_on_render() or is_running_on_vercel()
        has_fs = (
            is_running_on_gae()
            or is_running_on_vercel()
            or bool(os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip())
            or os.getenv("STORAGE_BACKEND", "firestore") != "local"
        )
        backend_label = (
            store_holder["instance"].backend_name
            if store_holder["instance"] is not None
            else ("Google Cloud Firestore" if has_fs else "Local JSON (Dev Mode)")
        )
        return jsonify(
            {
                "app_name": "CloudBMI",
                "platform": detect_platform_name(),
                "is_cloud": on_cloud,
                "is_gae": is_running_on_gae(),
                "gcp_project": os.getenv(
                    "GOOGLE_CLOUD_PROJECT",
                    os.getenv("VERCEL_PROJECT_PRODUCTION_URL", os.getenv("RENDER_SERVICE_NAME", "cloudbmi-app")),
                ),
                "storage_backend": backend_label,
                "collection": os.getenv("FIRESTORE_COLLECTION", "bmi_records"),
                "python_version": platform.python_version(),
            }
        )

    # --- Protected BMI API ---

    @app.route("/api/bmi", methods=["GET"])
    @api_login_required
    def list_bmi():
        user = current_user()
        assert user is not None
        store = get_storage()
        records = store.list_records(user["username"])
        total = len(records)
        avg_bmi = round(sum(float(r.get("bmi", 0)) for r in records) / total, 1) if total else 0.0
        normal_count = sum(1 for r in records if r.get("status_key") == "normal")

        return jsonify(
            {
                "records": records,
                "summary": {
                    "total": total,
                    "average_bmi": avg_bmi,
                    "normal_count": normal_count,
                },
                "backend": store.backend_name,
            }
        )

    @app.route("/api/bmi", methods=["POST"])
    @api_login_required
    def create_bmi():
        user = current_user()
        assert user is not None
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValueError("Data request harus berupa JSON yang valid.")

        name = str(payload.get("name", ""))
        try:
            weight_kg = float(payload.get("weight_kg", 0))
            height_cm = float(payload.get("height_cm", 0))
        except (TypeError, ValueError) as exc:
            raise ValueError("Berat badan dan tinggi badan harus berupa angka.") from exc

        result = calculate_bmi(name, weight_kg, height_cm)
        saved = get_storage().add_record(user["username"], result)
        return jsonify({"record": saved, "message": "Hasil BMI berhasil dihitung & disimpan."}), 201

    @app.route("/api/bmi/<string:record_id>", methods=["DELETE"])
    @api_login_required
    def delete_bmi(record_id: str):
        user = current_user()
        assert user is not None
        deleted = get_storage().delete_record(user["username"], record_id)
        if not deleted:
            return jsonify({"error": "Riwayat BMI tidak ditemukan."}), 404
        return jsonify({"deleted": True, "id": record_id, "message": "Riwayat berhasil dihapus."})

    @app.errorhandler(ValueError)
    def handle_value_error(err: ValueError):
        return jsonify({"error": str(err)}), 400

    @app.errorhandler(StorageError)
    def handle_storage_error(err: StorageError):
        return jsonify({"error": str(err)}), 503

    return app


# Instance WSGI untuk Gunicorn (`main:app`) di Google App Engine & Render
app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    print(f"CloudBMI berjalan di http://127.0.0.1:{port}")
    app.run(host="0.0.0.0", port=port, debug=not (is_running_on_gae() or is_running_on_render()))
