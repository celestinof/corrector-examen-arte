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
