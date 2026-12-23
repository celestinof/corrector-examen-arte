import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent


def _get_history_file() -> Path:
    data_dir = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "history.json"


def load_history() -> list[dict[str, Any]]:
    path = _get_history_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(records: list[dict[str, Any]]) -> None:
    path = _get_history_file()
    path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")


def append_history_record(
    *,
    batch_id: str,
    filename: str,
    exam_model_names: str,
    criterios_filename: str,
    model: str,
    providers_used: dict[str, str],
    result: dict[str, Any],
) -> dict[str, Any]:
    records = load_history()
    record = {
        "record_id": uuid.uuid4().hex[:12],
        "batch_id": batch_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "filename": filename,
        "exam_model_names": exam_model_names,
        "criterios_filename": criterios_filename,
        "model": model,
        "providers_used": providers_used,
        "result": result,
    }
    records.insert(0, record)
    _save_history(records)
    return record


def delete_history_record(record_id: str) -> bool:
    records = load_history()
    filtered = [r for r in records if r.get("record_id") != record_id]
    if len(filtered) == len(records):
        return False
    _save_history(filtered)
    return True


def delete_history_records(record_ids: list[str] | None = None) -> int:
    records = load_history()
    if record_ids is None:
        removed = len(records)
        _save_history([])
        return removed
    id_set = set(record_ids)
    filtered = [r for r in records if r.get("record_id") not in id_set]
    removed = len(records) - len(filtered)
    if removed > 0:
        _save_history(filtered)
    return removed


def update_history_record(record_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    records = load_history()
    target: dict[str, Any] | None = None
    for rec in records:
        if rec.get("record_id") == record_id:
            target = rec
            break
    if target is None:
        return None

    res = dict(target.get("result") or {})
    if "alumno_id" in updates and updates["alumno_id"] is not None:
        res["alumno_id"] = str(updates["alumno_id"]).strip() or res.get("alumno_id", "")
    if "idioma_detectado" in updates and updates["idioma_detectado"] in ("gl", "es"):
        res["idioma_detectado"] = updates["idioma_detectado"]
    if "mezcla_idiomas" in updates and updates["mezcla_idiomas"] is not None:
        res["mezcla_idiomas"] = bool(updates["mezcla_idiomas"])
    if "observaciones_generales" in updates and updates["observaciones_generales"] is not None:
        res["observaciones_generales"] = str(updates["observaciones_generales"])
    if "faltas_ortografia" in updates and isinstance(updates["faltas_ortografia"], list):
        res["faltas_ortografia"] = [str(x).strip() for x in updates["faltas_ortografia"] if str(x).strip()]
    if "penalizacion_ortografia" in updates and updates["penalizacion_ortografia"] is not None:
        val = float(updates["penalizacion_ortografia"])
        res["penalizacion_ortografia"] = max(0.0, min(1.0, round(val, 2)))
    if "hoja_rubrica" in updates and isinstance(updates["hoja_rubrica"], list):
        updated_rubric: list[dict[str, Any]] = []
        bruto = 0.0
        for row in updates["hoja_rubrica"]:
            if not isinstance(row, dict):
                continue
            obt = max(0.0, float(row.get("puntuacion_obtenida", 0.0)))
            mx = max(0.0, float(row.get("puntuacion_maxima", 0.0)))
            bruto += obt
            updated_rubric.append({
                "exercicio": str(row.get("exercicio", "")),
                "apartado": str(row.get("apartado", "")),
                "puntuacion_obtenida": round(obt, 2),
                "puntuacion_maxima": round(mx, 2),
                "motivo_breve": str(row.get("motivo_breve", "")),
            })
        res["hoja_rubrica"] = updated_rubric
        res["sumatorio_bruto"] = round(min(10.0, bruto), 2)
    if "nota_final" in updates and updates["nota_final"] is not None:
        val = float(updates["nota_final"])
        res["nota_final"] = max(0.0, min(10.0, round(val, 2)))

    target["result"] = res
    target["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_history(records)
    return target
