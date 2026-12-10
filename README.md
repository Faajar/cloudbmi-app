# CloudBMI — Kalkulator BMI + Login + Riwayat Cloud (Firestore)

Aplikasi web **Kalkulator BMI (Body Mass Index)** lengkap dengan sistem **Login/Register** dan penyimpanan persisten **Google Cloud Firestore**, siap di-deploy ke **Google App Engine (`app.yaml`)** maupun **Render.com (`render.yaml`, gratis 100% tanpa kartu kredit)**.

---

## Akun Uji Coba (Demo Login)
- **Username:** `demo`
- **Password:** `cloudbmi123`
- Pengguna juga dapat mendaftarkan akun baru melalui tab **Daftar Akun**.

---

## Cara Kerja Sistem

```mermaid
flowchart LR
    User["Browser Pengguna / Dosen"] -->|HTTPS| PaaS["Cloud PaaS\n(Google App Engine / Render.com)"]
    PaaS -->|Gunicorn WSGI| Flask["Flask App (main.py)\nAuth Session + Kalkulator BMI"]
    Flask --> Store["storage.py"]
    Store -->|Production| Firestore[("Google Cloud Firestore\nCollections: users & bmi_records")]
    Store -.->|Uji Lokal Laptop\nSTORAGE_BACKEND=local| LocalJSON[("local_data/cloudbmi.json")]
```

---

## Menjalankan & Menguji di Laptop (Windows PowerShell)

```powershell
# 1. Jalankan automated tests (pytest)
.\.venv\Scripts\python.exe -m pytest -v

# 2. Jalankan aplikasi di lokal
$env:STORAGE_BACKEND="local"
.\.venv\Scripts\python.exe main.py
```
Buka browser di **http://127.0.0.1:8080** dan login dengan `demo` / `cloudbmi123`.

---

## Panduan Deploy Online 100% Gratis Tanpa Kartu Kredit (Firebase Spark Plan + Render.com)

### Bagian A — Buat Database Google Cloud Firestore Gratis (Tanpa Kartu Kredit)
1. Buka [Firebase Console](https://console.firebase.google.com/) menggunakan akun Google kamu.
2. Klik **Add project** (atau pilih project GCP yang sudah ada) → pilih paket gratis **Spark Plan** (tidak meminta kartu kredit).
3. Di menu kiri, klik **Build → Firestore Database → Create database**.
4. Pilih lokasi **`asia-southeast2` (Jakarta)** → pilih **Start in production mode** → **Create**.
5. Ambil kunci kredensial Service Account:
   - Klik ikon gerigi ⚙️ (**Project settings**) → tab **Service accounts**.
   - Klik **Generate new private key** → unduh file `.json`. *(Jangan pernah upload file JSON ini ke GitHub!)*

### Bagian B — Push Kode ke GitHub & Deploy Gratis di Render.com
1. Upload / push folder proyek ini ke repository GitHub kamu (`.gitignore` sudah otomatis mengecualikan `.venv/`, `local_data/`, dan file kunci `.json`).
2. Daftar/login gratis di [Render.com](https://render.com/) menggunakan akun GitHub (tanpa kartu kredit).
3. Klik **New + → Web Service** → pilih repository GitHub proyek ini.
4. Pastikan pengaturan berikut:
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn -b 0.0.0.0:$PORT --workers 2 --threads 4 main:app`
   - **Instance Type:** `Free`
5. Di bagian **Environment Variables**, tambahkan:
   - `STORAGE_BACKEND` = `firestore`
   - `SECRET_KEY` = *(isi teks acak panjang, mis. `cloudbmi-rahasia-2026-xyz`)*
   - `GOOGLE_CREDENTIALS_JSON` = *(copy-paste seluruh isi file `.json` Service Account dari Firebase di Bagian A)*
6. Klik **Create Web Service**. Dalam 2–3 menit, aplikasi kamu akan live di `https://<nama-service>.onrender.com` dan langsung menyimpan data ke **Google Cloud Firestore** asli!

---

## Panduan Deploy ke Google App Engine (Jika Billing / Kupon GCP Aktif)
Kode juga sudah dilengkapi `app.yaml` untuk Google App Engine Standard Environment:
```bash
gcloud config set project PROJECT_ID
gcloud services enable appengine.googleapis.com firestore.googleapis.com cloudbuild.googleapis.com
gcloud app create --region=asia-southeast2
gcloud app deploy
gcloud app browse
```
