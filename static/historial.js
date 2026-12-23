const healthBadge = document.getElementById("healthBadge");
const logoutBtn = document.getElementById("logoutBtn");
const statsText = document.getElementById("statsText");

const searchInput = document.getElementById("searchInput");
const batchFilterSelect = document.getElementById("batchFilterSelect");
const examFilterSelect = document.getElementById("examFilterSelect");
const dateFromInput = document.getElementById("dateFromInput");
const dateToInput = document.getElementById("dateToInput");
const langFilterSelect = document.getElementById("langFilterSelect");
const gradeFilterSelect = document.getElementById("gradeFilterSelect");
const clearFiltersBtn = document.getElementById("clearFiltersBtn");

const refreshBtn = document.getElementById("refreshBtn");
const exportAllRubricsBtn = document.getElementById("exportAllRubricsBtn");
const exportAllCorrectionsBtn = document.getElementById("exportAllCorrectionsBtn");
const exportJsonBtn = document.getElementById("exportJsonBtn");
const exportCsvBtn = document.getElementById("exportCsvBtn");
const deleteFilteredBtn = document.getElementById("deleteFilteredBtn");
const historyList = document.getElementById("historyList");

let allRecords = [];
let editingRecordId = null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

async function init() {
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
    const active = Object.entries(providers).filter(([, v]) => v).map(([k]) => k);
    healthBadge.textContent = `APIs: ${active.join(" + ") || "ninguna"}`;
    healthBadge.className = active.length ? "badge badge-ok" : "badge badge-warn";
  } catch {
    healthBadge.textContent = "Sin conexión";
    healthBadge.className = "badge badge-err";
  }
  await loadHistory();
}

async function loadHistory() {
  try {
    const res = await fetch("/api/history");
    if (res.status === 401) {
      window.location.href = "/login";
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    allRecords = data.items || [];
    populateFilterOptions();
    renderHistory();
  } catch (err) {
    statsText.textContent = `Error al cargar historial: ${err.message}`;
  }
}

function populateFilterOptions() {
  const batches = new Map();
  const exams = new Set();

  for (const rec of allRecords) {
    const bid = rec.batch_id || "sin_lote";
    if (!batches.has(bid)) {
      const dt = rec.created_at ? new Date(rec.created_at).toLocaleString("es-ES") : "";
      batches.set(bid, { count: 0, date: dt });
    }
    batches.get(bid).count += 1;
    if (rec.exam_model_names) {
      exams.add(rec.exam_model_names);
    }
  }

  const prevBatch = batchFilterSelect.value;
  batchFilterSelect.innerHTML = `<option value="">Todos los lotes (${batches.size})</option>`;
  for (const [bid, info] of batches.entries()) {
    const opt = document.createElement("option");
    opt.value = bid;
    opt.textContent = `Lote ${bid} · ${info.date} (${info.count} ex.)`;
    batchFilterSelect.appendChild(opt);
  }
  if (batches.has(prevBatch)) batchFilterSelect.value = prevBatch;

  const prevExam = examFilterSelect.value;
  examFilterSelect.innerHTML = `<option value="">Todos los exámenes</option>`;
  for (const ex of Array.from(exams).sort()) {
    const opt = document.createElement("option");
    opt.value = ex;
    opt.textContent = ex;
    examFilterSelect.appendChild(opt);
  }
  if (exams.has(prevExam)) examFilterSelect.value = prevExam;
}

function getFilteredRecords() {
  const q = searchInput.value.trim().toLowerCase();
  const batchId = batchFilterSelect.value;
  const examName = examFilterSelect.value;
  const dateFrom = dateFromInput.value;
  const dateTo = dateToInput.value;
  const lang = langFilterSelect.value;
  const gradeFilter = gradeFilterSelect.value;

  return allRecords.filter((rec) => {
    const r = rec.result || {};
    if (batchId && rec.batch_id !== batchId) return false;
    if (examName && rec.exam_model_names !== examName) return false;
    if (lang && r.idioma_detectado !== lang) return false;

    const nota = Number(r.nota_final || 0);
    if (gradeFilter === "passed" && nota < 5.0) return false;
    if (gradeFilter === "failed" && nota >= 5.0) return false;
    if (gradeFilter === "mezcla" && !r.mezcla_idiomas) return false;

    if (dateFrom || dateTo) {
      const recDay = rec.created_at ? rec.created_at.slice(0, 10) : "";
      if (dateFrom && recDay < dateFrom) return false;
      if (dateTo && recDay > dateTo) return false;
    }

    if (!q) return true;
    const hay = [
      rec.filename,
      rec.batch_id,
      rec.exam_model_names,
      rec.criterios_filename,
      r.alumno_id,
      r.observaciones_generales,
    ]
      .join(" ")
      .toLowerCase();
    return hay.includes(q);
  });
}

function renderHistory() {
  const items = getFilteredRecords();
  const count = items.length;
  const avg = count
    ? (items.reduce((acc, x) => acc + Number((x.result && x.result.nota_final) || 0), 0) / count).toFixed(2)
    : "0.00";
  const passed = items.filter((x) => Number((x.result && x.result.nota_final) || 0) >= 5.0).length;

  statsText.textContent = `${count} exámenes mostrados (${allRecords.length} en total) · Nota media: ${avg} · Aprobados: ${passed}`;
  exportAllRubricsBtn.disabled = count === 0;
  exportAllCorrectionsBtn.disabled = count === 0;
  exportJsonBtn.disabled = count === 0;
  exportCsvBtn.disabled = count === 0;
  deleteFilteredBtn.disabled = count === 0;

  if (count === 0) {
    historyList.innerHTML = `<div class="card"><p class="subtitle">No hay exámenes corregidos que coincidan con los filtros.</p></div>`;
    return;
  }

  historyList.innerHTML = items.map((rec) =>
    rec.record_id === editingRecordId ? renderEditCard(rec) : renderRecordCard(rec)
  ).join("");
}

function renderEditCard(rec) {
  const r = rec.result || {};
  const faltasText = (r.faltas_ortografia || []).join("\n");
  const rubricRows = (r.hoja_rubrica || [])
    .map(
      (f, idx) => `
      <tr>
        <td>${escapeHtml(f.exercicio)}</td>
        <td>${escapeHtml(f.apartado)}</td>
        <td>
          <input type="number" step="0.05" min="0" max="${Number(f.puntuacion_maxima || 10)}"
                 class="text-input edit-rubric-score" data-idx="${idx}"
                 value="${Number(f.puntuacion_obtenida || 0)}" style="width:78px;" />
          / ${Number(f.puntuacion_maxima || 0).toFixed(2)}
        </td>
        <td>
          <input type="text" class="text-input edit-rubric-motivo" data-idx="${idx}"
                 value="${escapeHtml(f.motivo_breve || "")}" style="width:100%;" />
        </td>
      </tr>
    `
    )
    .join("");

  return `
    <article class="card" style="border:2px solid var(--primary);">
      <div class="section-header" style="margin-bottom:0.75rem;">
        <div>
          <h3>Editando: ${escapeHtml(r.alumno_id || rec.filename)}</h3>
          <p class="subtitle">Lote ${escapeHtml(rec.batch_id)} · ${escapeHtml(rec.filename)}</p>
        </div>
        <div class="export-actions">
          <button type="button" class="btn btn-secondary btn-sm" onclick="cancelEdit()">Cancelar</button>
          <button type="button" class="btn btn-primary btn-sm" onclick="saveEdit('${escapeHtml(rec.record_id)}')">Guardar cambios</button>
        </div>
      </div>

      <div class="three-cols">
        <div class="field-group">
          <label>Alumno / ID</label>
          <input type="text" id="editAlumnoId" class="text-input" value="${escapeHtml(r.alumno_id || "")}" />
        </div>
        <div class="field-group">
          <label>Idioma</label>
          <select id="editIdioma">
            <option value="gl" ${r.idioma_detectado === "gl" ? "selected" : ""}>Galego (GL)</option>
            <option value="es" ${r.idioma_detectado === "es" ? "selected" : ""}>Castelán (ES)</option>
          </select>
        </div>
        <div class="field-group">
          <label>Nota final (sobre 10)</label>
          <div style="display:flex;gap:0.4rem;align-items:center;">
            <input type="number" step="0.05" min="0" max="10" id="editNotaFinal" class="text-input" value="${Number(r.nota_final || 0)}" style="flex:1;" />
            <button type="button" class="btn btn-secondary btn-sm" onclick="recalcNota()">Recalcular</button>
          </div>
        </div>
      </div>

      <div class="two-cols" style="margin-top:0.85rem;">
        <div class="field-group">
          <label>Penalización ortografía</label>
          <input type="number" step="0.1" min="0" max="1" id="editPenalizacion" class="text-input" value="${Number(r.penalizacion_ortografia || 0)}" />
        </div>
        <div class="field-group" style="justify-content:flex-end;">
          <label class="checkbox-label">
            <input type="checkbox" id="editMezcla" ${r.mezcla_idiomas ? "checked" : ""} />
            Mezcla de galego e castelán detectada
          </label>
        </div>
      </div>

      <div class="two-cols" style="margin-top:0.85rem;">
        <div class="field-group">
          <label>Observaciones generales</label>
          <textarea id="editObservaciones" rows="4" class="text-input">${escapeHtml(r.observaciones_generales || "")}</textarea>
        </div>
        <div class="field-group">
          <label>Faltas de ortografía (una por línea)</label>
          <textarea id="editFaltas" rows="4" class="text-input">${escapeHtml(faltasText)}</textarea>
        </div>
      </div>

      ${
        rubricRows
          ? `<div class="rubric-card">
               <h4>Editar notas y motivos de la rúbrica</h4>
               <table class="rubric-table">
                 <thead><tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo breve</th></tr></thead>
                 <tbody>${rubricRows}</tbody>
               </table>
             </div>`
          : ""
      }
    </article>
  `;
}

function renderRecordCard(rec) {
  const r = rec.result || {};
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
    ? `<span class="badge badge-warn">Mezcla de idiomas</span>`
    : "";
  const dateStr = rec.created_at ? new Date(rec.created_at).toLocaleString("es-ES") : "";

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
          <button type="button" class="btn btn-secondary btn-sm" onclick="printRecord('${escapeHtml(rec.record_id)}')">Imprimir / Guardar PDF</button>
        </div>
        <table class="rubric-table">
          <thead>
            <tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo</th></tr>
          </thead>
          <tbody>${rubricRowsHtml}</tbody>
          <tfoot>
            <tr><td colspan="2">Sumatorio puntuación</td><td class="score-cell">${sumatorioBruto} / 10.00</td><td>Antes de ortografía</td></tr>
            <tr><td colspan="2">ORTOGRAFÍA (${spellingErrors.length} faltas)</td><td class="score-cell">-${spellingPenalty}</td><td>-0,10 pts/falta (máx. -1,00)</td></tr>
            <tr class="total-row"><td colspan="2">PUNTUACIÓN TOTAL</td><td class="score-cell">${Number(r.nota_final || 0).toFixed(2)} / 10.00</td><td>Nota final</td></tr>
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
          <span>${Number(q.puntuacion_obtenida || 0).toFixed(2)} / ${Number(q.puntuacion_maxima || 0).toFixed(2)}</span>
        </summary>
        <div class="question-body">
          <div>
            <strong>Transcripción literal:</strong>
            <div class="transcription-box">${escapeHtml(q.transcripcion)}</div>
          </div>
          <div class="cols-2">
            <div>
              <strong>Aciertos:</strong>
              <ul class="list-ok">${(q.aciertos || []).map((a) => `<li>${escapeHtml(a)}</li>`).join("") || "<li>Ninguno</li>"}</ul>
            </div>
            <div>
              <strong>Errores u omisiones:</strong>
              <ul class="list-err">${(q.errores_u_omisiones || []).map((e) => `<li>${escapeHtml(e)}</li>`).join("") || "<li>Ninguno</li>"}</ul>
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
    <article class="card">
      <div class="exam-header">
        <div>
          <div class="exam-title">${escapeHtml(r.alumno_id || rec.filename)} <small style="color:var(--muted);font-weight:400;">(${escapeHtml(rec.filename)})</small></div>
          <div class="hint">${escapeHtml(dateStr)} · Lote: ${escapeHtml(rec.batch_id || "-")} · Examen: ${escapeHtml(rec.exam_model_names || "-")} · Rúbrica: ${escapeHtml(rec.criterios_filename || "-")}</div>
        </div>
        <div class="exam-meta">
          <span class="badge badge-neutral">${escapeHtml((r.idioma_detectado || "-").toUpperCase())}</span>
          ${mezclaBadge}
          <span class="grade-pill">${Number(r.nota_final || 0).toFixed(2)} / 10</span>
          <button type="button" class="btn btn-secondary btn-sm" onclick="startEdit('${escapeHtml(rec.record_id)}')">Editar</button>
          <button type="button" class="btn btn-secondary btn-sm" onclick="printFullRecord('${escapeHtml(rec.record_id)}')">PDF Corrección completa</button>
          <button type="button" class="btn btn-danger btn-sm" onclick="deleteRecord('${escapeHtml(rec.record_id)}')">Eliminar</button>
        </div>
      </div>
      <div class="exam-summary">
        <strong>Observaciones generales:</strong> ${escapeHtml(r.observaciones_generales || "")}
      </div>
      <div class="exam-report-grid">
        <div class="report-box">
          <h4>Errores de contenido</h4>
          <ul class="list-err">${contentErrors.map((e) => `<li>${escapeHtml(e)}</li>`).join("") || "<li>Sin errores destacados</li>"}</ul>
        </div>
        <div class="report-box">
          <h4>Faltas de ortografía (${spellingErrors.length} · -${spellingPenalty} pts)</h4>
          <ul class="list-err">${spellingErrors.map((f) => `<li>${escapeHtml(f)}</li>`).join("") || "<li>Sin faltas detectadas</li>"}</ul>
        </div>
      </div>
      ${rubricHtml}
      <div class="question-list">${questionsHtml}</div>
    </article>
  `;
}

window.startEdit = function startEdit(recordId) {
  editingRecordId = recordId;
  renderHistory();
};

window.cancelEdit = function cancelEdit() {
  editingRecordId = null;
  renderHistory();
};

window.recalcNota = function recalcNota() {
  const scores = Array.from(document.querySelectorAll(".edit-rubric-score")).map((el) => Number(el.value || 0));
  const bruto = scores.reduce((a, b) => a + b, 0);
  const pen = Number(document.getElementById("editPenalizacion").value || 0);
  const total = Math.max(0, Math.min(10, bruto - pen));
  document.getElementById("editNotaFinal").value = total.toFixed(2);
};

window.saveEdit = async function saveEdit(recordId) {
  const rec = allRecords.find((x) => x.record_id === recordId);
  if (!rec) return;
  const origRubric = (rec.result && rec.result.hoja_rubrica) || [];
  const scoreInputs = document.querySelectorAll(".edit-rubric-score");
  const motivoInputs = document.querySelectorAll(".edit-rubric-motivo");

  const updatedRubric = origRubric.map((row, idx) => ({
    ...row,
    puntuacion_obtenida: Number((scoreInputs[idx] && scoreInputs[idx].value) || row.puntuacion_obtenida || 0),
    motivo_breve: (motivoInputs[idx] && motivoInputs[idx].value) ?? row.motivo_breve ?? "",
  }));

  const faltas = document
    .getElementById("editFaltas")
    .value.split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);

  const payload = {
    alumno_id: document.getElementById("editAlumnoId").value.trim(),
    idioma_detectado: document.getElementById("editIdioma").value,
    mezcla_idiomas: document.getElementById("editMezcla").checked,
    nota_final: Number(document.getElementById("editNotaFinal").value || 0),
    penalizacion_ortografia: Number(document.getElementById("editPenalizacion").value || 0),
    observaciones_generales: document.getElementById("editObservaciones").value,
    faltas_ortografia: faltas,
    hoja_rubrica: updatedRubric,
  };

  const res = await fetch(`/api/history/${recordId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    alert("No se pudieron guardar los cambios.");
    return;
  }
  const updated = await res.json();
  allRecords = allRecords.map((r) => (r.record_id === recordId ? updated : r));
  editingRecordId = null;
  renderHistory();
};

window.deleteRecord = async function deleteRecord(recordId) {
  if (!confirm("¿Seguro que quieres eliminar este examen del historial?")) return;
  const res = await fetch(`/api/history/${recordId}`, { method: "DELETE" });
  if (res.ok) {
    allRecords = allRecords.filter((r) => r.record_id !== recordId);
    populateFilterOptions();
    renderHistory();
  }
};

deleteFilteredBtn.addEventListener("click", async () => {
  const items = getFilteredRecords();
  if (!items.length) return;
  if (!confirm(`¿Seguro que quieres borrar los ${items.length} exámenes mostrados del historial?`)) return;
  const ids = items.map((r) => r.record_id);
  const res = await fetch("/api/history/bulk-delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ record_ids: ids }),
  });
  if (res.ok) {
    const idSet = new Set(ids);
    allRecords = allRecords.filter((r) => !idSet.has(r.record_id));
    populateFilterOptions();
    renderHistory();
  }
});

window.printRecord = function printRecord(recordId) {
  const rec = allRecords.find((x) => x.record_id === recordId);
  if (!rec || !rec.result) return;
  window.PrintHelpers.printSingleRubric(rec);
};

window.printFullRecord = function printFullRecord(recordId) {
  const rec = allRecords.find((x) => x.record_id === recordId);
  if (!rec || !rec.result) return;
  window.PrintHelpers.printSingleCorrection(rec);
};

exportAllRubricsBtn.addEventListener("click", () => {
  window.PrintHelpers.printAllRubrics(getFilteredRecords());
});

exportAllCorrectionsBtn.addEventListener("click", () => {
  window.PrintHelpers.printAllCorrections(getFilteredRecords());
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

exportJsonBtn.addEventListener("click", () => {
  const items = getFilteredRecords();
  const blob = new Blob([JSON.stringify(items, null, 2)], { type: "application/json" });
  downloadBlob(blob, "historial_correcciones.json");
});

exportCsvBtn.addEventListener("click", () => {
  const items = getFilteredRecords();
  const rows = [
    ["fecha", "lote", "archivo", "alumno_id", "idioma", "mezcla_idiomas", "nota_final", "num_faltas", "penalizacion", "observaciones_generales"],
  ];
  for (const rec of items) {
    const r = rec.result || {};
    const faltas = r.faltas_ortografia || [];
    rows.push([
      rec.created_at,
      rec.batch_id || "",
      rec.filename,
      r.alumno_id || "",
      r.idioma_detectado || "",
      r.mezcla_idiomas ? "SI" : "NO",
      Number(r.nota_final || 0).toFixed(2),
      faltas.length,
      Number(r.penalizacion_ortografia || 0).toFixed(2),
      r.observaciones_generales || "",
    ]);
  }
  const csv = rows.map((r) => r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")).join("\r\n");
  downloadBlob(new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" }), "historial_notas.csv");
});

clearFiltersBtn.addEventListener("click", () => {
  searchInput.value = "";
  batchFilterSelect.value = "";
  examFilterSelect.value = "";
  dateFromInput.value = "";
  dateToInput.value = "";
  langFilterSelect.value = "";
  gradeFilterSelect.value = "";
  renderHistory();
});

[searchInput, batchFilterSelect, examFilterSelect, dateFromInput, dateToInput, langFilterSelect, gradeFilterSelect].forEach(
  (el) => el.addEventListener("input", renderHistory)
);
[batchFilterSelect, examFilterSelect, dateFromInput, dateToInput, langFilterSelect, gradeFilterSelect].forEach(
  (el) => el.addEventListener("change", renderHistory)
);

refreshBtn.addEventListener("click", loadHistory);
logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

init();
