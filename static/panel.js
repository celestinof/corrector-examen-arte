const healthBadge = document.getElementById("healthBadge");
const logoutBtn = document.getElementById("logoutBtn");

const settingsForm = document.getElementById("settingsForm");
const cfgGeminiKey = document.getElementById("cfgGeminiKey");
const cfgGroqKey = document.getElementById("cfgGroqKey");
const cfgOpenRouterKey = document.getElementById("cfgOpenRouterKey");
const clearGeminiChk = document.getElementById("clearGeminiChk");
const clearGroqChk = document.getElementById("clearGroqChk");
const clearOpenRouterChk = document.getElementById("clearOpenRouterChk");
const cfgGeminiStatus = document.getElementById("cfgGeminiStatus");
const cfgGroqStatus = document.getElementById("cfgGroqStatus");
const cfgOpenRouterStatus = document.getElementById("cfgOpenRouterStatus");

const cfgGeminiModel = document.getElementById("cfgGeminiModel");
const cfgGeminiFallbackModel = document.getElementById("cfgGeminiFallbackModel");
const cfgGroqVisionModel = document.getElementById("cfgGroqVisionModel");
const cfgGroqModel = document.getElementById("cfgGroqModel");
const cfgOpenRouterModel = document.getElementById("cfgOpenRouterModel");

const cascadeModeSelect = document.getElementById("cascadeModeSelect");
const cascadeList = document.getElementById("cascadeList");
const saveSettingsBtn = document.getElementById("saveSettingsBtn");
const settingsMsg = document.getElementById("settingsMsg");

const resourceUploadForm = document.getElementById("resourceUploadForm");
const resourceFilesInput = document.getElementById("resourceFilesInput");
const resourceTypeSelect = document.getElementById("resourceTypeSelect");
const resourceDisciplinaSelect = document.getElementById("resourceDisciplinaSelect");
const generarMarkdownChk = document.getElementById("generarMarkdownChk");
const uploadResourceBtn = document.getElementById("uploadResourceBtn");
const resourceUploadMsg = document.getElementById("resourceUploadMsg");

let currentCascadeOrder = ["gemini", "groq", "openrouter"];
let currentSettingsData = null;

const PROVIDER_LABELS = {
  gemini: "Google Gemini",
  groq: "Groq",
  openrouter: "OpenRouter",
};

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function formatKeyStatus(info) {
  if (!info || !info.configured) return "No configurada";
  const origen = info.source === "panel" ? "cifrada en panel" : ".env / Portainer";
  return `Activa (${origen}): ${info.masked}`;
}

function renderCascadeList() {
  const keys = (currentSettingsData && currentSettingsData.keys) || {};
  const models = (currentSettingsData && currentSettingsData.models) || {};

  cascadeList.innerHTML = currentCascadeOrder
    .map((prov, idx) => {
      const keyInfo = keys[prov] || {};
      const statusBadge = keyInfo.configured
        ? `<span class="badge badge-ok">Clave activa</span>`
        : `<span class="badge badge-warn">Sin clave</span>`;

      let modelSummary = "";
      if (prov === "gemini") {
        modelSummary = `${models.gemini_model || "gemini-3.5-flash"} (respaldo: ${models.gemini_fallback_model || "gemini-3.5-flash-lite"})`;
      } else if (prov === "groq") {
        modelSummary = `OCR: ${models.groq_vision_model || "-"} · Nota: ${models.groq_model || "-"}`;
      } else {
        modelSummary = `${models.openrouter_model || "-"}`;
      }

      return `
        <div class="cascade-item">
          <div class="cascade-left">
            <span class="rank-badge">${idx + 1}º</span>
            <div>
              <strong>${escapeHtml(PROVIDER_LABELS[prov] || prov)}</strong> ${statusBadge}
              <div class="hint">${escapeHtml(modelSummary)}</div>
            </div>
          </div>
          <div class="cascade-actions">
            <button type="button" class="btn btn-secondary btn-sm" onclick="moveProvider(${idx}, -1)" ${idx === 0 ? "disabled" : ""}>▲ Subir</button>
            <button type="button" class="btn btn-secondary btn-sm" onclick="moveProvider(${idx}, 1)" ${idx === currentCascadeOrder.length - 1 ? "disabled" : ""}>▼ Bajar</button>
          </div>
        </div>
      `;
    })
    .join("");
}

window.moveProvider = function moveProvider(index, delta) {
  const target = index + delta;
  if (target < 0 || target >= currentCascadeOrder.length) return;
  const copy = [...currentCascadeOrder];
  const [item] = copy.splice(index, 1);
  copy.splice(target, 0, item);
  currentCascadeOrder = copy;
  renderCascadeList();
};

function applySettingsUI(s) {
  currentSettingsData = s;
  const keys = s.keys || {};
  cfgGeminiStatus.textContent = formatKeyStatus(keys.gemini);
  cfgGroqStatus.textContent = formatKeyStatus(keys.groq);
  cfgOpenRouterStatus.textContent = formatKeyStatus(keys.openrouter);

  const m = s.models || {};
  cfgGeminiModel.value = m.gemini_model || "";
  cfgGeminiFallbackModel.value = m.gemini_fallback_model || "";
  cfgGroqVisionModel.value = m.groq_vision_model || "";
  cfgGroqModel.value = m.groq_model || "";
  cfgOpenRouterModel.value = m.openrouter_model || "";

  const cascade = s.cascade || {};
  cascadeModeSelect.value = cascade.mode === "single" ? "single" : "cascade";
  if (Array.isArray(cascade.order) && cascade.order.length > 0) {
    currentCascadeOrder = [...cascade.order];
  }
  renderCascadeList();
}

async function initPanel() {
  try {
    const hRes = await fetch("/api/health");
    const hData = await hRes.json();
    if (hData.auth_required && !hData.authenticated) {
      window.location.href = "/login";
      return;
    }
    if (hData.auth_required) {
      logoutBtn.classList.remove("hidden");
    }

    const providers = hData.providers_configured || {};
    const activeProviders = Object.entries(providers)
      .filter(([, enabled]) => enabled)
      .map(([name]) => name);
    healthBadge.textContent = `APIs: ${activeProviders.join(" + ") || "ninguna"}`;
    healthBadge.className = activeProviders.length ? "badge badge-ok" : "badge badge-warn";

    const sRes = await fetch("/api/settings");
    if (sRes.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (sRes.ok) {
      applySettingsUI(await sRes.json());
    }
  } catch {
    healthBadge.textContent = "Sin conexión";
    healthBadge.className = "badge badge-err";
  }
}

settingsForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  settingsMsg.classList.add("hidden");
  saveSettingsBtn.disabled = true;
  saveSettingsBtn.textContent = "Cifrando y guardando...";

  try {
    const formData = new FormData();
    formData.append("gemini_api_key", cfgGeminiKey.value.trim());
    formData.append("groq_api_key", cfgGroqKey.value.trim());
    formData.append("openrouter_api_key", cfgOpenRouterKey.value.trim());
    formData.append("clear_gemini", clearGeminiChk.checked ? "true" : "false");
    formData.append("clear_groq", clearGroqChk.checked ? "true" : "false");
    formData.append("clear_openrouter", clearOpenRouterChk.checked ? "true" : "false");
    formData.append("gemini_model", cfgGeminiModel.value.trim());
    formData.append("gemini_fallback_model", cfgGeminiFallbackModel.value.trim());
    formData.append("groq_vision_model", cfgGroqVisionModel.value.trim());
    formData.append("groq_model", cfgGroqModel.value.trim());
    formData.append("openrouter_model", cfgOpenRouterModel.value.trim());
    formData.append("cascade_mode", cascadeModeSelect.value);
    formData.append("cascade_order", JSON.stringify(currentCascadeOrder));

    const res = await fetch("/api/settings", { method: "POST", body: formData });
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Error al guardar la configuración.");
    }

    cfgGeminiKey.value = "";
    cfgGroqKey.value = "";
    cfgOpenRouterKey.value = "";
    clearGeminiChk.checked = false;
    clearGroqChk.checked = false;
    clearOpenRouterChk.checked = false;
    applySettingsUI(data);

    settingsMsg.className = "alert alert-info";
    settingsMsg.textContent = `Guardado y cifrado correctamente. Jerarquía (${data.cascade.mode === "single" ? "Solo el 1º" : "En cascada"}): ${data.cascade.order.join(" → ")}.`;
    settingsMsg.classList.remove("hidden");
    await initPanel();
  } catch (err) {
    settingsMsg.className = "alert alert-error";
    settingsMsg.textContent = err.message;
    settingsMsg.classList.remove("hidden");
  } finally {
    saveSettingsBtn.disabled = false;
    saveSettingsBtn.textContent = "Guardar claves cifradas, modelos y jerarquía";
  }
});

resourceUploadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  resourceUploadMsg.classList.add("hidden");

  const files = Array.from(resourceFilesInput.files || []);
  if (files.length === 0) return;

  const formData = new FormData();
  for (const f of files) {
    formData.append("files", f);
  }
  formData.append("target_type", resourceTypeSelect.value);
  formData.append("disciplina", resourceDisciplinaSelect.value);
  formData.append("generar_markdown", generarMarkdownChk.checked ? "true" : "false");

  uploadResourceBtn.disabled = true;
  uploadResourceBtn.textContent = "Procesando con IA...";

  try {
    const res = await fetch("/api/resources/upload", {
      method: "POST",
      body: formData,
    });
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "No se pudo subir el archivo.");
    }
    const summaryLines = (data.uploaded || []).map((u) => {
      const base = `${u.saved.source_dir}/${u.saved.name} [${u.saved.category}]`;
      return u.generated_markdown
        ? `${base} + ${u.generated_markdown.source_dir}/${u.generated_markdown.name}`
        : base;
    });
    resourceUploadMsg.className = "alert alert-info";
    resourceUploadMsg.textContent = `Guardado correctamente: ${summaryLines.join(" | ")}`;
    resourceUploadMsg.classList.remove("hidden");
    resourceFilesInput.value = "";
  } catch (err) {
    resourceUploadMsg.className = "alert alert-error";
    resourceUploadMsg.textContent = err.message;
    resourceUploadMsg.classList.remove("hidden");
  } finally {
    uploadResourceBtn.disabled = false;
    uploadResourceBtn.textContent = "Subir y procesar con IA";
  }
});

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

initPanel();
