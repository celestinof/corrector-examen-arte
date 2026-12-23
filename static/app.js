const healthBadge = document.getElementById("healthBadge");
const logoutBtn = document.getElementById("logoutBtn");

const examSearchInput = document.getElementById("examSearchInput");
const examModelSelect = document.getElementById("examModelSelect");
const examModelHint = document.getElementById("examModelHint");

const disciplinaSelect = document.getElementById("disciplinaSelect");
const rubricSearchInput = document.getElementById("rubricSearchInput");
const rubricSelect = document.getElementById("rubricSelect");
const rubricHint = document.getElementById("rubricHint");

const materialSearchInput = document.getElementById("materialSearchInput");
const materialsChecklist = document.getElementById("materialsChecklist");
const materialCountHint = document.getElementById("materialCountHint");
const selectAllMatBtn = document.getElementById("selectAllMatBtn");
const clearMatBtn = document.getElementById("clearMatBtn");

const examenesInput = document.getElementById("examenesInput");
const selectedFilesList = document.getElementById("selectedFilesList");
const splitModeSelect = document.getElementById("splitModeSelect");
const pagesPerStudentWrap = document.getElementById("pagesPerStudentWrap");
const pagesPerStudentInput = document.getElementById("pagesPerStudentInput");
const penalizarOrtografiaChk = document.getElementById("penalizarOrtografiaChk");
const prohibirMezclaChk = document.getElementById("prohibirMezclaChk");
const modelSelect = document.getElementById("modelSelect");
const cascadeHint = document.getElementById("cascadeHint");
const batchForm = document.getElementById("batchForm");
const submitBtn = document.getElementById("submitBtn");
const formError = document.getElementById("formError");

const batchSection = document.getElementById("batchSection");
const batchMeta = document.getElementById("batchMeta");
const progressFill = document.getElementById("progressFill");
const progressText = document.getElementById("progressText");
const resultsContainer = document.getElementById("resultsContainer");
const cancelBatchBtn = document.getElementById("cancelBatchBtn");
const exportJsonBtn = document.getElementById("exportJsonBtn");
const exportCsvBtn = document.getElementById("exportCsvBtn");

let activeBatchId = null;
let pollTimer = null;
let latestBatchData = null;
let availableResources = { rubrics: [], materials: [], exam_models: [] };

const STAGE_LABELS = {
  queued: "En cola",
  ocr: "1/3 Transcripción OCR",
  analysis: "2/3 Análise",
  grading: "3/3 Avaliación e Nota",
  done: "Completado",
  error: "Erro",
  cancelled: "Detido",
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
    healthBadge.textContent = `APIs: ${activeProviders.join(" + ") || "ninguna"}`;
    healthBadge.className = activeProviders.length ? "badge badge-ok" : "badge badge-warn";

    const orderText = (data.cascade_order || ["gemini", "groq", "openrouter"]).join(" → ");
    const modeLabel = data.cascade_mode === "single" ? "Solo el 1º" : "En cascada";
    cascadeHint.textContent = `Jerarquía (${modeLabel}): ${orderText}`;
  } catch {
    healthBadge.textContent = "Sin conexión";
    healthBadge.className = "badge badge-err";
  }
  await Promise.all([loadResources(), loadSavedOpenRouterOption()]);
}

async function loadSavedOpenRouterOption() {
  try {
    const res = await fetch("/api/settings");
    if (!res.ok) return;
    const data = await res.json();
    const m = (data.models || {}).openrouter_model;
    if (m) {
      const val = `openrouter|${m}`;
      if (!Array.from(modelSelect.options).some((o) => o.value === val)) {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = `OpenRouter · ${m} (guardado)`;
        modelSelect.appendChild(opt);
      }
    }
  } catch {
    // ignorar
  }
}

async function loadResources() {
  try {
    const res = await fetch("/api/resources");
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    availableResources = await res.json();
    renderExamModels();
    renderRubrics();
    renderMaterials();
  } catch (err) {
    examModelHint.textContent = `Error cargando exámenes: ${err.message}`;
    rubricHint.textContent = `Error cargando rúbricas: ${err.message}`;
    materialsChecklist.textContent = `Error cargando material: ${err.message}`;
  }
}

function renderExamModels() {
  const q = examSearchInput.value.trim().toLowerCase();
  const all = availableResources.exam_models || [];
  const filtered = all.filter((e) => !q || e.name.toLowerCase().includes(q));
  const current = examModelSelect.value;

  examModelSelect.innerHTML = `<option value="">Ninguno (detectar preguntas directamente del PDF del alumno)</option>`;
  for (const e of filtered) {
    const opt = document.createElement("option");
    opt.value = e.id;
    opt.textContent = e.category !== "general" ? `[${e.category.toUpperCase()}] ${e.name}` : e.name;
    examModelSelect.appendChild(opt);
  }
  if (current && filtered.some((e) => e.id === current)) {
    examModelSelect.value = current;
  } else {
    examModelSelect.value = "";
  }
  examModelHint.textContent = `${filtered.length} de ${all.length} modelos de examen disponibles.`;
}

function renderRubrics() {
  const disciplina = disciplinaSelect.value;
  const q = rubricSearchInput.value.trim().toLowerCase();
  const matchesDisciplina = (cat) =>
    disciplina === "todas" || cat === disciplina || cat === "general";

  const visible = (availableResources.rubrics || []).filter(
    (r) => matchesDisciplina(r.category) && (!q || r.name.toLowerCase().includes(q))
  );
  const current = rubricSelect.value;

  rubricSelect.innerHTML = `<option value="">Todas las compatibles (${visible.length})</option>`;
  for (const r of visible) {
    const opt = document.createElement("option");
    opt.value = r.id;
    opt.textContent = `[${r.category.toUpperCase()}] ${r.name}`;
    rubricSelect.appendChild(opt);
  }
  if (current && visible.some((r) => r.id === current)) {
    rubricSelect.value = current;
  } else {
    rubricSelect.value = "";
  }
  rubricHint.textContent = `${visible.length} rúbricas mostradas.`;
}

function renderMaterials() {
  const disciplina = disciplinaSelect.value;
  const q = materialSearchInput.value.trim().toLowerCase();
  const matchesDisciplina = (cat) =>
    disciplina === "todas" || cat === disciplina || cat === "general";

  const visible = (availableResources.materials || []).filter(
    (m) => matchesDisciplina(m.category) && (!q || m.name.toLowerCase().includes(q))
  );

  if (visible.length === 0) {
    materialsChecklist.innerHTML = `<span class="hint">No hay archivos de materia que coincidan con el filtro.</span>`;
    materialCountHint.textContent = "0 materiales mostrados.";
    return;
  }

  // Si existe un *_ia.md para un archivo original, desmarcar el original para no duplicar contexto
  const allMaterialIds = new Set((availableResources.materials || []).map((m) => m.id));
  const hasIaCounterpart = (m) => {
    if (m.name.endsWith("_ia.md")) return false;
    const dotIdx = m.name.lastIndexOf(".");
    if (dotIdx === -1) return false;
    const stem = m.name.slice(0, dotIdx);
    const candidateId = `${m.source_dir}/${stem}_ia.md`;
    return allMaterialIds.has(candidateId);
  };

  materialsChecklist.innerHTML = visible
    .map((m) => {
      const checked = !hasIaCounterpart(m);
      const iaTag = m.name.endsWith("_ia.md") ? `<span class="badge badge-ok" style="padding:0.05rem 0.35rem;font-size:0.68rem;">IA</span>` : "";
      return `
      <label class="checkbox-label">
        <input type="checkbox" name="material_item" value="${escapeHtml(m.id)}" ${checked ? "checked" : ""} />
        <span class="cat-tag">${escapeHtml(m.category)}</span>
        ${iaTag}
        <span>${escapeHtml(m.name)}</span>
      </label>
    `;
    })
    .join("");
  materialCountHint.textContent = `${visible.length} materiales mostrados (se priorizan los _ia.md para evitar duplicados).`;
}

examSearchInput.addEventListener("input", renderExamModels);
rubricSearchInput.addEventListener("input", renderRubrics);
materialSearchInput.addEventListener("input", renderMaterials);
disciplinaSelect.addEventListener("change", () => {
  renderRubrics();
  renderMaterials();
});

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

splitModeSelect.addEventListener("change", () => {
  if (splitModeSelect.value === "fixed") {
    pagesPerStudentWrap.classList.remove("hidden");
  } else {
    pagesPerStudentWrap.classList.add("hidden");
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

function getSelectedProviderAndModel() {
  const raw = modelSelect.value || "auto|";
  const [provider, model] = raw.split("|");
  return { provider: provider || "auto", model: model || "" };
}

batchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  formError.classList.add("hidden");

  const examenes = Array.from(examenesInput.files || []);
  if (examenes.length === 0) {
    showError("Debes seleccionar al menos un PDF de alumno en el Cuadro 4.");
    return;
  }

  const { provider, model } = getSelectedProviderAndModel();
  const formData = new FormData();
  for (const exam of examenes) {
    formData.append("examenes_pdf", exam);
  }
  formData.append("preferred_provider", provider);
  formData.append("model", model);
  formData.append("disciplina", disciplinaSelect.value);
  if (examModelSelect.value) {
    formData.append("exam_model_ids", examModelSelect.value);
  }
  if (rubricSelect.value) {
    formData.append("rubric_ids", rubricSelect.value);
  }
  const selectedMaterials = Array.from(
    materialsChecklist.querySelectorAll('input[name="material_item"]:checked')
  ).map((el) => el.value);
  formData.append("material_ids", JSON.stringify(selectedMaterials));
  formData.append("penalizar_ortografia", penalizarOrtografiaChk.checked ? "true" : "false");
  formData.append("prohibir_mezcla_idiomas", prohibirMezclaChk.checked ? "true" : "false");
  formData.append("split_mode", splitModeSelect.value);
  formData.append("pages_per_student", pagesPerStudentInput.value || "2");

  submitBtn.disabled = true;
  submitBtn.textContent = splitModeSelect.value === "auto" ? "Detectando alumnos y enviando..." : "Enviando lote...";

  try {
    const res = await fetch("/api/batches", {
      method: "POST",
      body: formData,
    });
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    const rawText = await res.text();
    let data = {};
    try {
      data = JSON.parse(rawText);
    } catch {
      throw new Error(`El servidor devolvió una respuesta no válida (HTTP ${res.status}).`);
    }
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
      if (data.status === "completed" || data.status === "cancelled" || data.status === "error") {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    } catch {
      // reintentar
    }
  }, 1500);
}

cancelBatchBtn.addEventListener("click", async () => {
  if (!activeBatchId) return;
  cancelBatchBtn.disabled = true;
  cancelBatchBtn.textContent = "Deteniendo...";
  try {
    const res = await fetch(`/api/batches/${activeBatchId}/cancel`, { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      latestBatchData = data;
      renderBatch(data);
    }
  } finally {
    cancelBatchBtn.textContent = "Parar proceso";
  }
});

function renderBatch(batch) {
  const { summary } = batch;
  const cancelledCnt = summary.cancelled || 0;
  const finished = summary.completed + summary.errors + cancelledCnt;

  let pct = 0;
  let statusLine = "";

  if (batch.status === "splitting") {
    const totalP = batch.split_total_pages || 0;
    const doneP = batch.split_done_pages || 0;
    pct = totalP > 0 ? Math.max(5, Math.round((doneP / totalP) * 100)) : 10;
    statusLine = batch.split_message || "Separando exámenes en PDF conjunto...";
  } else if (batch.status === "error" && summary.total === 0) {
    pct = 0;
    statusLine = batch.split_message || batch.split_error || "Error al procesar el lote.";
  } else {
    const stageWeights = { ocr: 0.25, analysis: 0.55, grading: 0.85 };
    let weightedSum = 0;
    for (const item of batch.items || []) {
      if (item.status === "completed" || item.status === "error" || item.status === "cancelled") {
        weightedSum += 1.0;
      } else if (item.status === "processing") {
        weightedSum += stageWeights[item.stage] || 0.1;
      }
    }
    pct = summary.total > 0 ? Math.round((weightedSum / summary.total) * 100) : 0;
    const activeItem = (batch.items || []).find((i) => i.status === "processing");
    const activeMsg = activeItem ? ` · Actual: ${activeItem.filename} (${STAGE_LABELS[activeItem.stage] || activeItem.stage})` : "";
    statusLine = `${pct}% · ${finished} / ${summary.total} alumnos (${summary.completed} completados, ${summary.errors} errores${cancelledCnt ? `, ${cancelledCnt} detidos` : ""})${activeMsg}`;
  }

  batchMeta.textContent = `Lote ${batch.batch_id} · Examen: ${batch.exam_model_names || "-"} · Rúbrica: ${batch.criterios_filename} · Modelo: ${batch.model}`;
  progressFill.style.width = `${pct}%`;
  progressText.textContent = statusLine;

  const isRunning = batch.status === "splitting" || batch.status === "pending" || batch.status === "processing";
  if (isRunning) {
    cancelBatchBtn.classList.remove("hidden");
    cancelBatchBtn.disabled = false;
  } else {
    cancelBatchBtn.classList.add("hidden");
  }

  const hasCompleted = summary.completed > 0;
  exportJsonBtn.disabled = !hasCompleted;
  exportCsvBtn.disabled = !hasCompleted;

  if (batch.split_error && summary.total === 0) {
    resultsContainer.innerHTML = `<div class="alert alert-error">${escapeHtml(batch.split_error)}</div>`;
    return;
  }
  if (batch.splitting) {
    resultsContainer.innerHTML = `<div class="alert alert-info">${escapeHtml(batch.split_message || "Analizando páginas del PDF conjunto...")}</div>`;
    return;
  }

  resultsContainer.innerHTML = batch.items.map(renderExamItem).join("");
}

function renderExamItem(item) {
  const stageText = STAGE_LABELS[item.stage] || item.stage;
  let badgeClass = "badge-neutral";
  if (item.status === "processing") badgeClass = "badge-info";
  if (item.status === "completed") badgeClass = "badge-ok";
  if (item.status === "error") badgeClass = "badge-err";
  if (item.status === "cancelled") badgeClass = "badge-warn";

  const logsHtml = Array.isArray(item.logs) && item.logs.length
    ? `<div class="live-log-box">${item.logs.map((l) => `<div>${escapeHtml(l)}</div>`).join("")}</div>`
    : "";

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
        ${logsHtml}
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
        <div class="hint" style="margin-top:0.4rem;">${escapeHtml(item.status_message || "Esperando...")}</div>
        ${logsHtml}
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
