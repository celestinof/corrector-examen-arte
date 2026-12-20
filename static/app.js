const healthBadge = document.getElementById("healthBadge");
const logoutBtn = document.getElementById("logoutBtn");
const apiKeyHint = document.getElementById("apiKeyHint");
const apiKeyInput = document.getElementById("apiKeyInput");
const modelSelect = document.getElementById("modelSelect");
const resourceUploadForm = document.getElementById("resourceUploadForm");
const resourceFilesInput = document.getElementById("resourceFilesInput");
const resourceTypeSelect = document.getElementById("resourceTypeSelect");
const resourceDisciplinaSelect = document.getElementById("resourceDisciplinaSelect");
const generarMarkdownChk = document.getElementById("generarMarkdownChk");
const uploadResourceBtn = document.getElementById("uploadResourceBtn");
const resourceUploadMsg = document.getElementById("resourceUploadMsg");

const rubricInfo = document.getElementById("rubricInfo");
const disciplinaSelect = document.getElementById("disciplinaSelect");
const rubricSelect = document.getElementById("rubricSelect");
const materialsChecklist = document.getElementById("materialsChecklist");
const selectAllMatBtn = document.getElementById("selectAllMatBtn");
const clearMatBtn = document.getElementById("clearMatBtn");
const penalizarOrtografiaChk = document.getElementById("penalizarOrtografiaChk");
const prohibirMezclaChk = document.getElementById("prohibirMezclaChk");
const examenesInput = document.getElementById("examenesInput");
const selectedFilesList = document.getElementById("selectedFilesList");
const batchForm = document.getElementById("batchForm");
const submitBtn = document.getElementById("submitBtn");
const formError = document.getElementById("formError");

const batchSection = document.getElementById("batchSection");
const batchMeta = document.getElementById("batchMeta");
const progressFill = document.getElementById("progressFill");
const progressText = document.getElementById("progressText");
const resultsContainer = document.getElementById("resultsContainer");
const exportJsonBtn = document.getElementById("exportJsonBtn");
const exportCsvBtn = document.getElementById("exportCsvBtn");

let activeBatchId = null;
let pollTimer = null;
let latestBatchData = null;
let availableResources = { rubrics: [], materials: [] };

const STAGE_LABELS = {
  queued: "En cola",
  ocr: "1/3 Transcripción OCR",
  analysis: "2/3 Análise CIUG",
  grading: "3/3 Avaliación e Nota",
  done: "Completado",
  error: "Erro",
};

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.auth_required && !data.authenticated) {
      window.location.href = "/login";
      return;
    }
    if (data.auth_required) {
      logoutBtn.classList.remove("hidden");
    }
    const providers = data.providers_configured || {};
    const activeProviders = Object.entries(providers)
      .filter(([, enabled]) => enabled)
      .map(([name]) => name);
    healthBadge.textContent = `Servidor activo · ${activeProviders.join(" + ") || "sin claves"}`;
    healthBadge.className = "badge badge-ok";
    if (data.has_env_api_key) {
      apiKeyHint.textContent = "Clave detectada en .env del servidor (puedes dejar este campo vacío).";
    } else {
      apiKeyHint.textContent = "No hay clave en .env: introduce tu Gemini API Key aquí.";
    }
    const rubrics = Array.isArray(data.rubrics_loaded) ? data.rubrics_loaded : [];
    const solutions = Array.isArray(data.solutions_loaded) ? data.solutions_loaded : [];
    if (rubrics.length > 0) {
      rubricInfo.className = "alert alert-info";
      rubricInfo.textContent = `Recursos cargados: ${rubrics.length} rúbricas · ${solutions.length} documentos de materia/soluciones disponibles.`;
    } else {
      rubricInfo.className = "alert alert-error";
      rubricInfo.textContent = "No se encontró ninguna rúbrica .md en plantilla_correccion/.";
    }
    if (data.default_model) {
      modelSelect.value = data.default_model;
    }
    await loadResources();
  } catch {
    healthBadge.textContent = "Sin conexión con el backend";
    healthBadge.className = "badge badge-err";
  }
}

async function loadResources() {
  try {
    const res = await fetch("/api/resources");
    if (!res.ok) return;
    availableResources = await res.json();
    renderResourceSelectors();
  } catch {
    materialsChecklist.textContent = "Error al cargar los recursos.";
  }
}

function renderResourceSelectors() {
  const disciplina = disciplinaSelect.value;
  const matchesDisciplina = (cat) =>
    disciplina === "todas" || cat === disciplina || cat === "general";

  const visibleRubrics = (availableResources.rubrics || []).filter((r) =>
    matchesDisciplina(r.category)
  );
  const currentRubric = rubricSelect.value;
  rubricSelect.innerHTML = `<option value="">Todas las compatibles (${visibleRubrics.length})</option>`;
  for (const r of visibleRubrics) {
    const opt = document.createElement("option");
    opt.value = r.id;
    opt.textContent = `[${r.category.toUpperCase()}] ${r.name}`;
    rubricSelect.appendChild(opt);
  }
  if (visibleRubrics.some((r) => r.id === currentRubric)) {
    rubricSelect.value = currentRubric;
  }

  const visibleMaterials = (availableResources.materials || []).filter((m) =>
    matchesDisciplina(m.category)
  );
  if (visibleMaterials.length === 0) {
    materialsChecklist.innerHTML = `<span class="hint">No hay archivos de materia (.md, .txt, .pdf) para esta disciplina.</span>`;
    return;
  }
  materialsChecklist.innerHTML = visibleMaterials
    .map(
      (m) => `
      <label class="checkbox-label">
        <input type="checkbox" name="material_item" value="${escapeHtml(m.id)}" checked />
        <span class="cat-tag">${escapeHtml(m.category)}</span>
        <span>${escapeHtml(m.name)}</span>
      </label>
    `
    )
    .join("");
}

disciplinaSelect.addEventListener("change", renderResourceSelectors);

selectAllMatBtn.addEventListener("click", () => {
  materialsChecklist
    .querySelectorAll('input[name="material_item"]')
    .forEach((chk) => {
      chk.checked = true;
    });
});

clearMatBtn.addEventListener("click", () => {
  materialsChecklist
    .querySelectorAll('input[name="material_item"]')
    .forEach((chk) => {
      chk.checked = false;
    });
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
  formData.append("model", modelSelect.value);
  formData.append("api_key", apiKeyInput.value.trim());

  uploadResourceBtn.disabled = true;
  uploadResourceBtn.textContent = "Procesando con IA...";

  try {
    const res = await fetch("/api/resources/upload", {
      method: "POST",
      body: formData,
    });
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
    await logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

checkHealth();
  } catch (err) {
    resourceUploadMsg.className = "alert alert-error";
    resourceUploadMsg.textContent = err.message;
    resourceUploadMsg.classList.remove("hidden");
  } finally {
    uploadResourceBtn.disabled = false;
    uploadResourceBtn.textContent = "Subir y procesar con IA";
  }
});

examenesInput.addEventListener("change", () => {
  selectedFilesList.innerHTML = "";
  const files = Array.from(examenesInput.files || []);
  for (const file of files) {
    const li = document.createElement("li");
    const mb = (file.size / (1024 * 1024)).toFixed(2);
    li.textContent = `${file.name} (${mb} MB)`;
    selectedFilesList.appendChild(li);
  }
});

batchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  formError.classList.add("hidden");

  const examenes = Array.from(examenesInput.files || []);
  if (examenes.length === 0) {
    showError("Debes seleccionar al menos un examen en PDF.");
    return;
  }

  const formData = new FormData();
  for (const exam of examenes) {
    formData.append("examenes_pdf", exam);
  }
  formData.append("model", modelSelect.value);
  formData.append("api_key", apiKeyInput.value.trim());
  formData.append("disciplina", disciplinaSelect.value);
  if (rubricSelect.value) {
    formData.append("rubric_ids", rubricSelect.value);
  }
  const selectedMaterials = Array.from(
    materialsChecklist.querySelectorAll('input[name="material_item"]:checked')
  ).map((el) => el.value);
  formData.append("material_ids", JSON.stringify(selectedMaterials));
  formData.append("penalizar_ortografia", penalizarOrtografiaChk.checked ? "true" : "false");
  formData.append("prohibir_mezcla_idiomas", prohibirMezclaChk.checked ? "true" : "false");

  submitBtn.disabled = true;
  submitBtn.textContent = "Enviando lote...";

  try {
    const res = await fetch("/api/batches", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "No se pudo crear el lote.");
    }

    activeBatchId = data.batch_id;
    latestBatchData = data;
    batchSection.classList.remove("hidden");
    renderBatch(data);
    startPolling();
  } catch (err) {
    showError(err.message);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Iniciar corrección por lotes";
  }
});

function showError(msg) {
  formError.textContent = msg;
  formError.classList.remove("hidden");
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if (!activeBatchId) return;
    try {
      const res = await fetch(`/api/batches/${activeBatchId}`);
      if (!res.ok) return;
      const data = await res.json();
      latestBatchData = data;
      renderBatch(data);
      if (data.status === "completed") {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    } catch {
      // Reintentar en el siguiente tick
    }
  }, 2000);
}

function renderBatch(batch) {
  const { summary } = batch;
  const finished = summary.completed + summary.errors;
  const pct = summary.total > 0 ? Math.round((finished / summary.total) * 100) : 0;

  batchMeta.textContent = `Lote ${batch.batch_id} · Rúbrica: ${batch.criterios_filename} · Modelo: ${batch.model}`;
  progressFill.style.width = `${pct}%`;
  progressText.textContent = `${finished} / ${summary.total} procesados (${summary.completed} completados, ${summary.errors} errores)`;

  const hasCompleted = summary.completed > 0;
  exportJsonBtn.disabled = !hasCompleted;
  exportCsvBtn.disabled = !hasCompleted;

  resultsContainer.innerHTML = batch.items.map(renderExamItem).join("");
}

function renderExamItem(item) {
  const stageText = STAGE_LABELS[item.stage] || item.stage;
  let badgeClass = "badge-neutral";
  if (item.status === "processing") badgeClass = "badge-info";
  if (item.status === "completed") badgeClass = "badge-ok";
  if (item.status === "error") badgeClass = "badge-err";

  if (item.status === "error") {
    return `
      <article class="exam-card">
        <div class="exam-header">
          <span class="exam-title">${escapeHtml(item.filename)}</span>
          <span class="badge ${badgeClass}">${escapeHtml(stageText)}</span>
        </div>
        <div class="alert alert-error" style="margin-top:0.75rem;">
          ${escapeHtml(item.error || "Error desconocido durante la corrección.")}
        </div>
      </article>
    `;
  }

  if (!item.result) {
    return `
      <article class="exam-card">
        <div class="exam-header">
          <span class="exam-title">${escapeHtml(item.filename)}</span>
          <span class="badge ${badgeClass}">${escapeHtml(stageText)}</span>
        </div>
      </article>
    `;
  }

  const r = item.result;
  const contentErrors = [];
  for (const q of r.desglose_preguntas || []) {
    for (const err of q.errores_u_omisiones || []) {
      contentErrors.push(`${q.pregunta}: ${err}`);
    }
  }
  const spellingErrors = r.faltas_ortografia || [];
  const spellingPenalty = Number(r.penalizacion_ortografia || 0).toFixed(2);
  const sumatorioBruto = Number(
    r.sumatorio_bruto ||
      (r.hoja_rubrica || []).reduce((acc, f) => acc + Number(f.puntuacion_obtenida || 0), 0)
  ).toFixed(2);
  const mezclaBadge = r.mezcla_idiomas
    ? `<span class="badge badge-warn">Mezcla de idiomas detectada</span>`
    : "";
  const providersInfo = item.providers_used && Object.keys(item.providers_used).length
    ? `<div class="hint" style="margin-top:0.2rem;">Modelos usados: OCR (${escapeHtml(item.providers_used.ocr || "-")}) · Análise (${escapeHtml(item.providers_used.analysis || "-")}) · Nota (${escapeHtml(item.providers_used.grading || "-")})</div>`
    : "";

  const rubricRowsHtml = (r.hoja_rubrica || [])
    .map(
      (f) => `
      <tr>
        <td>${escapeHtml(f.exercicio)}</td>
        <td>${escapeHtml(f.apartado)}</td>
        <td class="score-cell">${Number(f.puntuacion_obtenida || 0).toFixed(2)} / ${Number(f.puntuacion_maxima || 0).toFixed(2)}</td>
        <td>${escapeHtml(f.motivo_breve)}</td>
      </tr>
    `
    )
    .join("");

  const rubricHtml = rubricRowsHtml
    ? `
      <div class="rubric-card">
        <div class="rubric-card-header">
          <h4>Hoja de rúbrica rellena</h4>
          <button type="button" class="btn btn-secondary" onclick="printRubric('${escapeHtml(item.item_id)}')">Imprimir / Guardar PDF</button>
        </div>
        <table class="rubric-table">
          <thead>
            <tr>
              <th>Exercicio</th>
              <th>Apartado</th>
              <th>Nota</th>
              <th>Motivo</th>
            </tr>
          </thead>
          <tbody>${rubricRowsHtml}</tbody>
          <tfoot>
            <tr>
              <td colspan="2">Sumatorio puntuación</td>
              <td class="score-cell">${sumatorioBruto} / 10.00</td>
              <td>Suma dos apartados antes da penalización ortográfica</td>
            </tr>
            <tr>
              <td colspan="2">ORTOGRAFÍA (${spellingErrors.length} faltas)</td>
              <td class="score-cell">-${spellingPenalty}</td>
              <td>-0,10 pts por falta (máximo -1,00 pt)</td>
            </tr>
            <tr class="total-row">
              <td colspan="2">PUNTUACIÓN TOTAL</td>
              <td class="score-cell">${r.nota_final.toFixed(2)} / 10.00</td>
              <td>Nota final tras penalizacións</td>
            </tr>
          </tfoot>
        </table>
      </div>
    `
    : "";

  const questionsHtml = (r.desglose_preguntas || [])
    .map(
      (q) => `
      <details class="question-item">
        <summary>
          <span>${escapeHtml(q.pregunta)}</span>
          <span>${q.puntuacion_obtenida.toFixed(2)} / ${q.puntuacion_maxima.toFixed(2)}</span>
        </summary>
        <div class="question-body">
          <div>
            <strong>Transcripción literal:</strong>
            <div class="transcription-box">${escapeHtml(q.transcripcion)}</div>
          </div>
          <div class="cols-2">
            <div>
              <strong>Aciertos:</strong>
              <ul class="list-ok">
                ${(q.aciertos || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("") || "<li>Ninguno destacado</li>"}
              </ul>
            </div>
            <div>
              <strong>Errores u omisiones:</strong>
              <ul class="list-err">
                ${(q.errores_u_omisiones || []).map((e) => `<li>${escapeHtml(e)}</li>`).join("") || "<li>Sin errores destacados</li>"}
              </ul>
            </div>
          </div>
          <div>
            <strong>Comentario del corrector:</strong>
            <p style="margin:0.25rem 0 0;">${escapeHtml(q.comentario_corrector)}</p>
          </div>
        </div>
      </details>
    `
    )
    .join("");

  return `
    <article class="exam-card">
      <div class="exam-header">
        <div>
          <div class="exam-title">${escapeHtml(r.alumno_id)} <small style="color:var(--muted);font-weight:400;">(${escapeHtml(item.filename)})</small></div>
          ${providersInfo}
        </div>
        <div class="exam-meta">
          <span class="badge badge-neutral">Idioma: ${escapeHtml(r.idioma_detectado.toUpperCase())}</span>
          ${mezclaBadge}
          <span class="badge ${badgeClass}">${escapeHtml(stageText)}</span>
          <span class="grade-pill">${r.nota_final.toFixed(2)} / 10</span>
        </div>
      </div>
      <div class="exam-summary">
        <strong>Observaciones generales:</strong> ${escapeHtml(r.observaciones_generales)}
      </div>
      <div class="exam-report-grid">
        <div class="report-box">
          <h4>Errores de contenido</h4>
          <ul class="list-err">
            ${contentErrors.map((e) => `<li>${escapeHtml(e)}</li>`).join("") || "<li>Sin errores de contenido destacados</li>"}
          </ul>
        </div>
        <div class="report-box">
          <h4>Faltas de ortografía (${spellingErrors.length} · -${spellingPenalty} pts)</h4>
          <ul class="list-err">
            ${spellingErrors.map((f) => `<li>${escapeHtml(f)}</li>`).join("") || "<li>Sin faltas de ortografía detectadas</li>"}
          </ul>
        </div>
      </div>
      ${rubricHtml}
      <div class="question-list">${questionsHtml}</div>
    </article>
  `;
}

exportJsonBtn.addEventListener("click", () => {
  if (!latestBatchData) return;
  const completedResults = latestBatchData.items
    .filter((i) => i.status === "completed" && i.result)
    .map((i) => ({ archivo: i.filename, ...i.result }));

  const blob = new Blob([JSON.stringify(completedResults, null, 2)], { type: "application/json" });
  downloadBlob(blob, `correcciones_${latestBatchData.batch_id}.json`);
});

exportCsvBtn.addEventListener("click", () => {
  if (!latestBatchData) return;
  const rows = [
    [
      "archivo",
      "alumno_id",
      "idioma",
      "mezcla_idiomas",
      "nota_final",
      "num_faltas_ortografia",
      "penalizacion_ortografia",
      "faltas_ortografia",
      "observaciones_generales",
    ],
  ];
  for (const item of latestBatchData.items) {
    if (item.status !== "completed" || !item.result) continue;
    const r = item.result;
    const faltas = r.faltas_ortografia || [];
    rows.push([
      item.filename,
      r.alumno_id,
      r.idioma_detectado,
      r.mezcla_idiomas ? "SI" : "NO",
      r.nota_final.toFixed(2),
      faltas.length,
      Number(r.penalizacion_ortografia || 0).toFixed(2),
      faltas.join(" | "),
      r.observaciones_generales,
    ]);
  }
  const csv = rows
    .map((row) => row.map((cell) => `"${String(cell ?? "").replace(/"/g, '""')}"`).join(","))
    .join("\r\n");
  const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
  downloadBlob(blob, `notas_${latestBatchData.batch_id}.csv`);
});

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

window.printRubric = function printRubric(itemId) {
  if (!latestBatchData) return;
  const item = latestBatchData.items.find((i) => i.item_id === itemId);
  if (!item || !item.result) return;
  const r = item.result;
  const faltas = r.faltas_ortografia || [];
  const penalty = Number(r.penalizacion_ortografia || 0).toFixed(2);
  const bruto = Number(
    r.sumatorio_bruto ||
      (r.hoja_rubrica || []).reduce((acc, f) => acc + Number(f.puntuacion_obtenida || 0), 0)
  ).toFixed(2);

  const rows = (r.hoja_rubrica || [])
    .map(
      (f) =>
        `<tr><td>${escapeHtml(f.exercicio)}</td><td>${escapeHtml(f.apartado)}</td><td style="text-align:right;font-weight:bold;">${Number(f.puntuacion_obtenida || 0).toFixed(2)} / ${Number(f.puntuacion_maxima || 0).toFixed(2)}</td><td>${escapeHtml(f.motivo_breve)}</td></tr>`
    )
    .join("");

  const win = window.open("", "_blank");
  if (!win) return;
  win.document.write(`<!DOCTYPE html><html lang="gl"><head><meta charset="UTF-8"><title>Rúbrica · ${escapeHtml(r.alumno_id)}</title>
  <style>body{font-family:system-ui,sans-serif;padding:24px;color:#111}h2{margin:0 0 4px}p{margin:0 0 14px;color:#555}table{width:100%;border-collapse:collapse;font-size:13px}th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f1f5f9}.tot{background:#dbeafe;font-weight:bold}</style>
  </head><body>
  <h2>Rúbrica Historia da Arte · ${escapeHtml(r.alumno_id)}</h2>
  <p>Arquivo: ${escapeHtml(item.filename)} · Idioma: ${escapeHtml(r.idioma_detectado.toUpperCase())}</p>
  <table><thead><tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo</th></tr></thead>
  <tbody>${rows}</tbody>
  <tfoot>
    <tr><td colspan="2"><strong>Sumatorio puntuación</strong></td><td style="text-align:right"><strong>${bruto} / 10.00</strong></td><td></td></tr>
    <tr><td colspan="2"><strong>ORTOGRAFÍA (${faltas.length} faltas)</strong></td><td style="text-align:right"><strong>-${penalty}</strong></td><td>${escapeHtml(faltas.join("; ") || "Sen faltas")}</td></tr>
    <tr class="tot"><td colspan="2">PUNTUACIÓN TOTAL</td><td style="text-align:right">${r.nota_final.toFixed(2)} / 10.00</td><td>${escapeHtml(r.observaciones_generales)}</td></tr>
  </tfoot></table>
  <script>window.onload = () => window.print();</script></body></html>`);
  win.document.close();
};

logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

checkHealth();
