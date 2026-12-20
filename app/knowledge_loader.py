from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

BASE_DIR = Path(__file__).resolve().parent.parent
RUBRICAS_DIR = BASE_DIR / "rubricas"
MATERIA_DIR = BASE_DIR / "materia"

# Compatibilidad con las carpetas originales
LEGACY_PLANTILLA_DIR = BASE_DIR / "plantilla_correccion"
LEGACY_SOLUCIONES_DIR = BASE_DIR / "soluciones"

VALID_EXTENSIONS = {".md", ".txt", ".pdf"}
KNOWN_CATEGORIES = ("pintura", "arquitectura", "escultura")


@dataclass
class ResourceDoc:
    id: str
    name: str
    category: str  # pintura | arquitectura | escultura | general
    source_dir: str
    ext: str
    path: Path

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "source_dir": self.source_dir,
            "ext": self.ext,
        }


def _detect_category(rel_parts: tuple[str, ...]) -> str:
    for part in rel_parts[:-1]:
        lowered = part.lower()
        if lowered in KNOWN_CATEGORIES:
            return lowered
    return "general"


def _read_resource_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        doc = pymupdf.open(path)
        try:
            pages = [page.get_text("text").strip() for page in doc]
        finally:
            doc.close()
        return "\n\n".join(p for p in pages if p).strip()

    try:
        return path.read_text(encoding="utf-8").strip()
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1").strip()


def _scan_directories(roots: list[tuple[str, Path]]) -> list[ResourceDoc]:
    items: list[ResourceDoc] = []
    for source_label, root in roots:
        if not root.exists():
            continue
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file():
                continue
            ext = file_path.suffix.lower()
            if ext not in VALID_EXTENSIONS:
                continue
            rel = file_path.relative_to(root)
            rel_str = str(rel).replace("\\", "/")
            category = _detect_category(rel.parts)
            doc_id = f"{source_label}/{rel_str}"
            items.append(
                ResourceDoc(
                    id=doc_id,
                    name=rel_str,
                    category=category,
                    source_dir=source_label,
                    ext=ext,
                    path=file_path,
                )
            )
    return items


def list_rubric_docs() -> list[ResourceDoc]:
    """Lista todas las rúbricas (.md, .txt, .pdf) en rubricas/ y plantilla_correccion/."""
    return _scan_directories([
        ("rubricas", RUBRICAS_DIR),
        ("plantilla_correccion", LEGACY_PLANTILLA_DIR),
    ])


def list_material_docs() -> list[ResourceDoc]:
    """Lista todos los documentos de materia (.md, .txt, .pdf) en materia/ y soluciones/."""
    return _scan_directories([
        ("materia", MATERIA_DIR),
        ("soluciones", LEGACY_SOLUCIONES_DIR),
    ])


def load_rubric_templates() -> list[tuple[str, str]]:
    """Compatibilidad: devuelve (nombre, contenido) de todas las rúbricas."""
    result: list[tuple[str, str]] = []
    for doc in list_rubric_docs():
        content = _read_resource_text(doc.path)
        if content:
            result.append((doc.id, content))
    return result


def load_solution_guides() -> list[tuple[str, str]]:
    """Compatibilidad: devuelve (nombre, contenido) de toda la materia/soluciones."""
    result: list[tuple[str, str]] = []
    for doc in list_material_docs():
        content = _read_resource_text(doc.path)
        if content:
            result.append((doc.id, content))
    return result


def _filter_docs(
    docs: list[ResourceDoc],
    selected_ids: list[str] | None,
    disciplina: str | None,
) -> list[ResourceDoc]:
    if selected_ids:
        id_set = set(selected_ids)
        return [d for d in docs if d.id in id_set]

    if disciplina and disciplina.lower() in KNOWN_CATEGORIES:
        target = disciplina.lower()
        # Incluye los específicos de la disciplina y los generales
        filtered = [d for d in docs if d.category in (target, "general")]
        if filtered:
            return filtered
    return docs


def format_rubrics_context(
    selected_ids: list[str] | None = None,
    disciplina: str | None = None,
) -> tuple[str, list[str]]:
    """Formatea las rúbricas seleccionadas y devuelve (texto_contexto, ids_usados)."""
    docs = _filter_docs(list_rubric_docs(), selected_ids, disciplina)
    blocks = ["=== RÚBRICA OFICIAL DE CORRECCIÓN ==="]
    used_ids: list[str] = []
    for doc in docs:
        content = _read_resource_text(doc.path)
        if content:
            used_ids.append(doc.id)
            blocks.append(f"\n--- Rúbrica [{doc.category}]: {doc.id} ---\n{content}")
    if not used_ids:
        return "", []
    return "\n".join(blocks), used_ids


def format_materials_context(
    selected_ids: list[str] | None = None,
    disciplina: str | None = None,
) -> tuple[str, list[str]]:
    """Formatea la materia/soluciones seleccionada y devuelve (texto_contexto, ids_usados)."""
    docs = _filter_docs(list_material_docs(), selected_ids, disciplina)
    blocks = ["=== MATERIA E SOLUCIÓNS MODELO DE REFERENCIA ==="]
    used_ids: list[str] = []
    for doc in docs:
        content = _read_resource_text(doc.path)
        if content:
            used_ids.append(doc.id)
            blocks.append(f"\n--- Materia [{doc.category}]: {doc.id} ---\n{content}")
    if not used_ids:
        return "", []
    return "\n".join(blocks), used_ids
