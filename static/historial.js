const healthBadge = document.getElementById("healthBadge");
const logoutBtn = document.getElementById("logoutBtn");
const statsText = document.getElementById("statsText");
const searchInput = document.getElementById("searchInput");
const langFilterSelect = document.getElementById("langFilterSelect");
const refreshBtn = document.getElementById("refreshBtn");
const exportJsonBtn = document.getElementById("exportJsonBtn");
const exportCsvBtn = document.getElementById("exportCsvBtn");
const historyList = document.getElementById("historyList");

let allRecords = [];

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
    renderHistory();
  } catch (err) {
    statsText.textContent = `Error al cargar historial: ${err.message}`;
  }
}

function getFilteredRecords() {
  const q = searchInput.value.trim().toLowerCase();
  const lang = langFilterSelect.value;
  return allRecords.filter((rec) => {
    const r = rec.result || {};
    if (lang && r.idioma_detectado !== lang) return false;
    if (!q) return true;
    const hay = [rec.filename, rec.exam_model_names, rec.criterios_filename, r.alumno_id]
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
  exportJsonBtn.disabled = count === 0;
  exportCsvBtn.disabled = count === 0;

  if (count === 0) {
    historyList.innerHTML = `<div class="card"><p class="subtitle">No hay exámenes corregidos que coincidan con el filtro.</p></div>`;
    return;
  }

  historyList.innerHTML = items.map(renderRecordCard).join("");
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
          <div class="hint">${escapeHtml(dateStr)} · Examen: ${escapeHtml(rec.exam_model_names || "-")} · Rúbrica: ${escapeHtml(rec.criterios_filename || "-")}</div>
        </div>
        <div class="exam-meta">
          <span class="badge badge-neutral">${escapeHtml((r.idioma_detectado || "-").toUpperCase())}</span>
          ${mezclaBadge}
          <span class="grade-pill">${Number(r.nota_final || 0).toFixed(2)} / 10</span>
          <button type="button" class="btn btn-secondary btn-sm" onclick="deleteRecord('${escapeHtml(rec.record_id)}')">Eliminar</button>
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

window.deleteRecord = async function deleteRecord(recordId) {
  const res = await fetch(`/api/history/${recordId}`, { method: "DELETE" });
  if (res.ok) {
    allRecords = allRecords.filter((r) => r.record_id !== recordId);
    renderHistory();
  }
};

window.printRecord = function printRecord(recordId) {
  const rec = allRecords.find((x) => x.record_id === recordId);
  if (!rec || !rec.result) return;
  const r = rec.result;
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
  <p>Arquivo: ${escapeHtml(rec.filename)} · Idioma: ${escapeHtml((r.idioma_detectado || "").toUpperCase())}</p>
  <table><thead><tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo</th></tr></thead>
  <tbody>${rows}</tbody>
  <tfoot>
    <tr><td colspan="2"><strong>Sumatorio puntuación</strong></td><td style="text-align:right"><strong>${bruto} / 10.00</strong></td><td></td></tr>
    <tr><td colspan="2"><strong>ORTOGRAFÍA (${faltas.length} faltas)</strong></td><td style="text-align:right"><strong>-${penalty}</strong></td><td>${escapeHtml(faltas.join("; ") || "Sen faltas")}</td></tr>
    <tr class="tot"><td colspan="2">PUNTUACIÓN TOTAL</td><td style="text-align:right">${Number(r.nota_final || 0).toFixed(2)} / 10.00</td><td>${escapeHtml(r.observaciones_generales || "")}</td></tr>
  </tfoot></table>
  <script>window.onload = () => window.print();</script></body></html>`);
  win.document.close();
};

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
    ["fecha", "archivo", "alumno_id", "idioma", "mezcla_idiomas", "nota_final", "num_faltas", "penalizacion", "observaciones_generales"],
  ];
  for (const rec of items) {
    const r = rec.result || {};
    const faltas = r.faltas_ortografia || [];
    rows.push([
      rec.created_at,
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

searchInput.addEventListener("input", renderHistory);
langFilterSelect.addEventListener("change", renderHistory);
refreshBtn.addEventListener("click", loadHistory);
logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
});

init();
