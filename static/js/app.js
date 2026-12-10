(() => {
  const els = {
    form: document.getElementById("bmiForm"),
    nameInput: document.getElementById("nameInput"),
    weightInput: document.getElementById("weightInput"),
    heightInput: document.getElementById("heightInput"),
    submitBtn: document.getElementById("submitBtn"),

    resultOwner: document.getElementById("resultOwner"),
    bmiScore: document.getElementById("bmiScore"),
    bmiCategory: document.getElementById("bmiCategory"),
    scalePointer: document.getElementById("scalePointer"),
    idealRange: document.getElementById("idealRange"),
    bmiAdvice: document.getElementById("bmiAdvice"),

    statTotal: document.getElementById("statTotal"),
    statAvg: document.getElementById("statAvg"),
    statNormal: document.getElementById("statNormal"),
    cloudMeta: document.getElementById("cloudMeta"),

    envDot: document.getElementById("envDot"),
    envLabel: document.getElementById("envLabel"),
    collectionName: document.getElementById("collectionName"),
    logoutBtn: document.getElementById("logoutBtn"),

    historyBody: document.getElementById("historyBody"),
    historyCount: document.getElementById("historyCount"),
    emptyState: document.getElementById("emptyState"),
    errorBanner: document.getElementById("errorBanner"),
    toastContainer: document.getElementById("toastContainer"),
  };

  function escapeHtml(val) {
    return String(val ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function showToast(message, isError = false) {
    const toast = document.createElement("div");
    toast.className = `toast${isError ? " toast-error" : ""}`;
    toast.textContent = message;
    els.toastContainer.appendChild(toast);
    setTimeout(() => toast.remove(), 3000);
  }

  function setError(message) {
    if (!message) {
      els.errorBanner.classList.add("hidden");
      els.errorBanner.textContent = "";
      return;
    }
    els.errorBanner.textContent = message;
    els.errorBanner.classList.remove("hidden");
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (res.status === 401) {
      window.location.href = "/login";
      throw new Error("Sesi berakhir. Silakan login kembali.");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Request gagal (${res.status})`);
    }
    return data;
  }

  function renderResult(record) {
    if (!record) return;
    els.resultOwner.textContent = record.name;
    els.bmiScore.textContent = Number(record.bmi).toFixed(1);
    els.bmiCategory.textContent = record.category;
    els.bmiCategory.className = `badge badge-${record.status_key || "neutral"}`;
    els.idealRange.textContent = `${record.ideal_min_kg} – ${record.ideal_max_kg} kg`;
    els.bmiAdvice.textContent = record.advice || "";

    // Posisi pointer pada skala BMI (0..40)
    const clamped = Math.max(10, Math.min(40, Number(record.bmi)));
    const percent = ((clamped - 10) / 30) * 100;
    els.scalePointer.style.left = `${percent}%`;
    els.scalePointer.classList.remove("hidden");
  }

  function renderHistory(records, summary) {
    els.statTotal.textContent = summary.total ?? 0;
    els.statAvg.textContent = Number(summary.average_bmi ?? 0).toFixed(1);
    els.statNormal.textContent = summary.normal_count ?? 0;
    els.historyCount.textContent = `${records.length} data`;

    if (records.length === 0) {
      els.historyBody.innerHTML = "";
      els.emptyState.classList.remove("hidden");
      return;
    }

    els.emptyState.classList.add("hidden");
    els.historyBody.innerHTML = records
      .map(
        (r) => `
        <tr>
          <td><strong>${escapeHtml(r.name)}</strong></td>
          <td>${escapeHtml(r.weight_kg)} kg / ${escapeHtml(r.height_cm)} cm</td>
          <td><strong>${Number(r.bmi).toFixed(1)}</strong></td>
          <td><span class="badge badge-${escapeHtml(r.status_key)}">${escapeHtml(r.category)}</span></td>
          <td>${escapeHtml(r.ideal_min_kg)}–${escapeHtml(r.ideal_max_kg)} kg</td>
          <td>
            <button class="btn btn-delete" data-delete-id="${escapeHtml(r.id)}" type="button">
              Hapus
            </button>
          </td>
        </tr>`
      )
      .join("");
  }

  async function loadCloudInfo() {
    try {
      const info = await apiFetch("/api/cloud-info");
      const mode = info.is_gae ? "GAE Standard" : info.is_cloud ? "Cloud PaaS" : "Local Dev";
      const db = info.storage_backend.includes("Firestore") ? "Firestore" : "JSON Lokal";
      els.envLabel.textContent = `${mode} · ${db}`;
      els.envDot.classList.toggle("gae", Boolean(info.is_cloud));
      els.cloudMeta.textContent = `${info.platform} (${info.gcp_project})`;
      els.collectionName.textContent = info.collection || "bmi_records";
    } catch {
      els.envLabel.textContent = "Runtime Info Unavailable";
    }
  }

  async function loadHistory(showLatestResult = false) {
    setError("");
    try {
      const data = await apiFetch("/api/bmi");
      const records = data.records || [];
      renderHistory(records, data.summary || {});
      if (showLatestResult && records.length > 0) {
        renderResult(records[0]);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  els.form.addEventListener("submit", async (e) => {
    e.preventDefault();
    setError("");
    els.submitBtn.disabled = true;

    try {
      const payload = {
        name: els.nameInput.value.trim(),
        weight_kg: parseFloat(els.weightInput.value),
        height_cm: parseFloat(els.heightInput.value),
      };
      const data = await apiFetch("/api/bmi", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      renderResult(data.record);
      showToast(`BMI ${data.record.name}: ${data.record.bmi} (${data.record.category})`);
      els.form.reset();
      await loadHistory(false);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      els.submitBtn.disabled = false;
    }
  });

  els.historyBody.addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-delete-id]");
    if (!btn) return;
    const id = btn.dataset.deleteId;
    btn.disabled = true;
    try {
      await apiFetch(`/api/bmi/${encodeURIComponent(id)}`, { method: "DELETE" });
      showToast("Riwayat BMI dihapus.");
      await loadHistory(false);
    } catch (err) {
      showToast(err.message, true);
      btn.disabled = false;
    }
  });

  if (els.logoutBtn) {
    els.logoutBtn.addEventListener("click", async () => {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    });
  }

  loadCloudInfo();
  loadHistory(true);
})();
