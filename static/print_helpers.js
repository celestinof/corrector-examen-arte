(function () {
  function esc(text) {
    const div = document.createElement("div");
    div.textContent = text ?? "";
    return div.innerHTML;
  }

  function _normalizeEntry(entry) {
    const r = entry.result || {};
    const filename = entry.filename || "";
    const dateStr = entry.created_at ? new Date(entry.created_at).toLocaleString("es-ES") : "";
    return { r, filename, dateStr, examModel: entry.exam_model_names || "", rubricName: entry.criterios_filename || "" };
  }

  function buildRubricSection(entry) {
    const { r, filename, dateStr } = _normalizeEntry(entry);
    const faltas = r.faltas_ortografia || [];
    const penalty = Number(r.penalizacion_ortografia || 0).toFixed(2);
    const bruto = Number(
      r.sumatorio_bruto ||
        (r.hoja_rubrica || []).reduce((acc, f) => acc + Number(f.puntuacion_obtenida || 0), 0)
    ).toFixed(2);

    const rows = (r.hoja_rubrica || [])
      .map(
        (f) =>
          `<tr>
            <td>${esc(f.exercicio)}</td>
            <td>${esc(f.apartado)}</td>
            <td class="num">${Number(f.puntuacion_obtenida || 0).toFixed(2)} / ${Number(f.puntuacion_maxima || 0).toFixed(2)}</td>
            <td>${esc(f.motivo_breve)}</td>
          </tr>`
      )
      .join("");

    return `
      <section class="print-page">
        <h2>Rúbrica Historia da Arte · ${esc(r.alumno_id || filename)}</h2>
        <p class="meta">Arquivo: ${esc(filename)} · Idioma: ${esc((r.idioma_detectado || "-").toUpperCase())}${dateStr ? " · " + esc(dateStr) : ""}</p>
        <table>
          <thead>
            <tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo</th></tr>
          </thead>
          <tbody>${rows || '<tr><td colspan="4">Sen desglose de rúbrica</td></tr>'}</tbody>
          <tfoot>
            <tr><td colspan="2"><strong>Sumatorio puntuación</strong></td><td class="num"><strong>${bruto} / 10.00</strong></td><td></td></tr>
            <tr><td colspan="2"><strong>ORTOGRAFÍA (${faltas.length} faltas)</strong></td><td class="num"><strong>-${penalty}</strong></td><td>${esc(faltas.join("; ") || "Sen faltas")}</td></tr>
            <tr class="tot"><td colspan="2">PUNTUACIÓN TOTAL</td><td class="num">${Number(r.nota_final || 0).toFixed(2)} / 10.00</td><td>${esc(r.observaciones_generales || "")}</td></tr>
          </tfoot>
        </table>
      </section>
    `;
  }

  function buildFullCorrectionSection(entry) {
    const { r, filename, dateStr, examModel, rubricName } = _normalizeEntry(entry);
    const faltas = r.faltas_ortografia || [];
    const penalty = Number(r.penalizacion_ortografia || 0).toFixed(2);
    const contentErrors = [];
    for (const q of r.desglose_preguntas || []) {
      for (const err of q.errores_u_omisiones || []) {
        contentErrors.push(`${q.pregunta}: ${err}`);
      }
    }

    const bruto = Number(
      r.sumatorio_bruto ||
        (r.hoja_rubrica || []).reduce((acc, f) => acc + Number(f.puntuacion_obtenida || 0), 0)
    ).toFixed(2);

    const rubricRows = (r.hoja_rubrica || [])
      .map(
        (f) =>
          `<tr>
            <td>${esc(f.exercicio)}</td>
            <td>${esc(f.apartado)}</td>
            <td class="num">${Number(f.puntuacion_obtenida || 0).toFixed(2)} / ${Number(f.puntuacion_maxima || 0).toFixed(2)}</td>
            <td>${esc(f.motivo_breve)}</td>
          </tr>`
      )
      .join("");

    const questionsHtml = (r.desglose_preguntas || [])
      .map(
        (q) => `
        <div class="q-block">
          <div class="q-head">
            <strong>${esc(q.pregunta)}</strong>
            <strong>${Number(q.puntuacion_obtenida || 0).toFixed(2)} / ${Number(q.puntuacion_maxima || 0).toFixed(2)}</strong>
          </div>
          <p><strong>Transcripción:</strong></p>
          <pre class="transc">${esc(q.transcripcion || "")}</pre>
          <p><strong>Aciertos:</strong> ${esc((q.aciertos || []).join(" · ") || "Ninguno destacado")}</p>
          <p><strong>Errores u omisiones:</strong> ${esc((q.errores_u_omisiones || []).join(" · ") || "Ninguno")}</p>
          <p><strong>Comentario del corrector:</strong> ${esc(q.comentario_corrector || "")}</p>
        </div>`
      )
      .join("");

    return `
      <section class="print-page">
        <div class="header-row">
          <div>
            <h2>Informe Completo de Corrección · ${esc(r.alumno_id || filename)}</h2>
            <p class="meta">Arquivo: ${esc(filename)} · Idioma: ${esc((r.idioma_detectado || "-").toUpperCase())}${r.mezcla_idiomas ? " (Mestura de linguas detectada)" : ""}${dateStr ? " · " + esc(dateStr) : ""}</p>
            ${examModel || rubricName ? `<p class="meta">Exame: ${esc(examModel || "-")} · Rúbrica: ${esc(rubricName || "-")}</p>` : ""}
          </div>
          <div class="final-grade">${Number(r.nota_final || 0).toFixed(2)} / 10</div>
        </div>

        <div class="box">
          <strong>Observaciones generales:</strong> ${esc(r.observaciones_generales || "")}
        </div>

        <div class="two-grid">
          <div class="box">
            <h4>Errores de contenido</h4>
            <ul>${contentErrors.map((e) => `<li>${esc(e)}</li>`).join("") || "<li>Sin errores destacados</li>"}</ul>
          </div>
          <div class="box">
            <h4>Faltas de ortografía (${faltas.length} · -${penalty} pts)</h4>
            <ul>${faltas.map((f) => `<li>${esc(f)}</li>`).join("") || "<li>Sin faltas detectadas</li>"}</ul>
          </div>
        </div>

        ${
          rubricRows
            ? `<h3>Hoja de rúbrica</h3>
               <table>
                 <thead><tr><th>Exercicio</th><th>Apartado</th><th>Nota</th><th>Motivo</th></tr></thead>
                 <tbody>${rubricRows}</tbody>
                 <tfoot>
                   <tr><td colspan="2"><strong>Sumatorio</strong></td><td class="num"><strong>${bruto} / 10.00</strong></td><td></td></tr>
                   <tr><td colspan="2"><strong>Ortografía (${faltas.length} faltas)</strong></td><td class="num"><strong>-${penalty}</strong></td><td>-0,10 pts/falta (máx. -1,00)</td></tr>
                   <tr class="tot"><td colspan="2">PUNTUACIÓN TOTAL</td><td class="num">${Number(r.nota_final || 0).toFixed(2)} / 10.00</td><td>Nota final</td></tr>
                 </tfoot>
               </table>`
            : ""
        }

        <h3>Desglose por pregunta</h3>
        ${questionsHtml}
      </section>
    `;
  }

  function openPrintWindow(title, bodyHtml) {
    const win = window.open("", "_blank");
    if (!win) {
      alert("Permite las ventanas emergentes en tu navegador para imprimir o guardar en PDF.");
      return;
    }
    win.document.write(`<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <title>${esc(title)}</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; padding: 20px; color: #111827; font-size: 13px; line-height: 1.45; }
    h2 { margin: 0 0 4px; font-size: 17px; }
    h3 { margin: 14px 0 6px; font-size: 14px; border-bottom: 1px solid #cbd5e1; padding-bottom: 3px; }
    h4 { margin: 0 0 6px; font-size: 13px; }
    p { margin: 4px 0; }
    .meta { color: #475569; font-size: 12px; margin: 0 0 10px; }
    .header-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 10px; }
    .final-grade { font-size: 18px; font-weight: 700; background: #dbeafe; color: #1e40af; padding: 6px 12px; border-radius: 8px; white-space: nowrap; }
    .box { border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 10px; margin-bottom: 10px; background: #f8fafc; }
    .two-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    ul { margin: 0; padding-left: 18px; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 10px; font-size: 12px; }
    th, td { border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; }
    th { background: #f1f5f9; }
    td.num { text-align: right; font-weight: 700; white-space: nowrap; }
    tr.tot td { background: #dbeafe; color: #1e40af; font-weight: 700; }
    .q-block { border: 1px solid #cbd5e1; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; page-break-inside: avoid; }
    .q-head { display: flex; justify-content: space-between; margin-bottom: 4px; }
    pre.transc { white-space: pre-wrap; font-family: ui-monospace, Consolas, monospace; font-size: 11px; background: #f8fafc; border: 1px solid #e2e8f0; padding: 6px; border-radius: 4px; margin: 4px 0 6px; }
    .print-page { page-break-after: always; }
    .print-page:last-child { page-break-after: auto; }
  </style>
</head>
<body>
  ${bodyHtml}
  <script>window.onload = () => window.print();</script>
</body>
</html>`);
    win.document.close();
  }

  window.PrintHelpers = {
    printSingleRubric(entry) {
      openPrintWindow(`Rúbrica · ${(entry.result && entry.result.alumno_id) || entry.filename}`, buildRubricSection(entry));
    },
    printAllRubrics(entries) {
      const valid = (entries || []).filter((e) => e && e.result);
      if (!valid.length) return;
      openPrintWindow("Todas las rúbricas", valid.map(buildRubricSection).join("\n"));
    },
    printSingleCorrection(entry) {
      openPrintWindow(`Corrección · ${(entry.result && entry.result.alumno_id) || entry.filename}`, buildFullCorrectionSection(entry));
    },
    printAllCorrections(entries) {
      const valid = (entries || []).filter((e) => e && e.result);
      if (!valid.length) return;
      openPrintWindow("Todas las correcciones", valid.map(buildFullCorrectionSection).join("\n"));
    },
  };
})();
