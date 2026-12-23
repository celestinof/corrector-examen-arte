import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

BASE_DIR = Path(__file__).resolve().parent.parent
RUBRICAS_DIR = BASE_DIR / "rubricas"
MATERIA_DIR = BASE_DIR / "materia"
MODELOS_DIR = BASE_DIR / "modelos_examen"

# Compatibilidad con las carpetas originales
LEGACY_PLANTILLA_DIR = BASE_DIR / "plantilla_correccion"
LEGACY_SOLUCIONES_DIR = BASE_DIR / "soluciones"

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VALID_EXTENSIONS = {".md", ".txt", ".pdf", ".docx"} | IMAGE_EXTENSIONS
KNOWN_CATEGORIES = ("pintura", "arquitectura", "escultura")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


def _read_docx_text(path: Path) -> str:
    """Extrae párrafos y tablas (en formato Markdown) de un archivo .docx."""
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{WORD_NS}body")
    if body is None:
        return ""

    blocks: list[str] = []
    for child in body:
        if child.tag == f"{WORD_NS}p":
            text = "".join(el.text or "" for el in child.findall(f".//{WORD_NS}t")).strip()
            if text:
                blocks.append(text)
        elif child.tag == f"{WORD_NS}tbl":
            rows: list[list[str]] = []
            for tr in child.findall(f"{WORD_NS}tr"):
                cells: list[str] = []
                for tc in tr.findall(f"{WORD_NS}tc"):
                    cell_text = " ".join(
                        "".join(el.text or "" for el in p.findall(f".//{WORD_NS}t")).strip()
                        for p in tc.findall(f".//{WORD_NS}p")
                    ).strip()
                    cells.append(cell_text.replace("|", "\\|"))
                if any(cells):
                    rows.append(cells)
            if rows:
                col_count = max(len(r) for r in rows)
                for idx, r in enumerate(rows):
                    padded = r + [""] * (col_count - len(r))
                    blocks.append("| " + " | ".join(padded) + " |")
                    if idx == 0:
                        blocks.append("| " + " | ".join(["---"] * col_count) + " |")
    return "\n".join(blocks).strip()


def _read_resource_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return ""
    try:
        if ext == ".pdf":
            doc = pymupdf.open(path)
            try:
                pages = [page.get_text("text").strip() for page in doc]
            finally:
                doc.close()
            return "\n\n".join(p for p in pages if p).strip()
        if ext == ".docx":
            return _read_docx_text(path)

        try:
            return path.read_text(encoding="utf-8").strip()
        except UnicodeDecodeError:
            return path.read_text(encoding="latin-1").strip()
    except Exception:
        return ""


def _scan_directories(
    roots: list[tuple[str, Path]],
    *,
    allow_images: bool = True,
) -> list[ResourceDoc]:
    items: list[ResourceDoc] = []
    allowed = VALID_EXTENSIONS if allow_images else (VALID_EXTENSIONS - IMAGE_EXTENSIONS)
    for source_label, root in roots:
        if not root.exists():
            continue
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file():
                continue
            ext = file_path.suffix.lower()
            if ext not in allowed:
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
    """Lista todas las rúbricas (.md, .txt, .pdf, .docx, imágenes) en rubricas/ y plantilla_correccion/."""
    return _scan_directories([
        ("rubricas", RUBRICAS_DIR),
        ("plantilla_correccion", LEGACY_PLANTILLA_DIR),
    ])


def list_material_docs() -> list[ResourceDoc]:
    """Lista todos los documentos de materia en materia/ (incluidas imágenes) y soluciones/ (solo texto/docs)."""
    return _scan_directories([("materia", MATERIA_DIR)], allow_images=True) + _scan_directories(
        [("soluciones", LEGACY_SOLUCIONES_DIR)], allow_images=False
    )


def list_exam_model_docs() -> list[ResourceDoc]:
    """Lista todos los modelos de examen en modelos_examen/."""
    return _scan_directories([
        ("modelos_examen", MODELOS_DIR),
    ])


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """Extrae texto legible de bytes (.pdf, .docx, .md, .txt)."""
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return ""
    try:
        if ext == ".pdf":
            doc = pymupdf.open(stream=content, filetype="pdf")
            try:
                pages = [page.get_text("text").strip() for page in doc]
            finally:
                doc.close()
            return "\n\n".join(p for p in pages if p).strip()
        if ext == ".docx":
            import io
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            body = root.find(f"{WORD_NS}body")
            if body is None:
                return ""
            blocks: list[str] = []
            for child in body:
                if child.tag == f"{WORD_NS}p":
                    t = "".join(el.text or "" for el in child.findall(f".//{WORD_NS}t")).strip()
                    if t:
                        blocks.append(t)
                elif child.tag == f"{WORD_NS}tbl":
                    rows: list[list[str]] = []
                    for tr in child.findall(f"{WORD_NS}tr"):
                        cells = [
                            " ".join(
                                "".join(el.text or "" for el in p.findall(f".//{WORD_NS}t")).strip()
                                for p in tc.findall(f".//{WORD_NS}p")
                            ).strip().replace("|", "\\|")
                            for tc in tr.findall(f"{WORD_NS}tc")
                        ]
                        if any(cells):
                            rows.append(cells)
                    if rows:
                        col_count = max(len(r) for r in rows)
                        for idx, r in enumerate(rows):
                            padded = r + [""] * (col_count - len(r))
                            blocks.append("| " + " | ".join(padded) + " |")
                            if idx == 0:
                                blocks.append("| " + " | ".join(["---"] * col_count) + " |")
            return "\n".join(blocks).strip()

        try:
            return content.decode("utf-8").strip()
        except UnicodeDecodeError:
            return content.decode("latin-1").strip()
    except Exception:
        return ""


def save_uploaded_resource(
    filename: str,
    content: bytes,
    target_type: str,
    category: str,
) -> ResourceDoc:
    """Guarda un recurso subido en rubricas/, materia/ o modelos_examen/."""
    safe_name = Path(filename).name
    if not safe_name:
        raise ValueError("Nombre de archivo inválido.")

    if target_type == "rubrica":
        root = RUBRICAS_DIR
        source_label = "rubricas"
    elif target_type == "modelo_examen":
        root = MODELOS_DIR
        source_label = "modelos_examen"
    else:
        root = MATERIA_DIR
        source_label = "materia"

    cat = category.lower() if category.lower() in KNOWN_CATEGORIES else "general"
    dest_dir = root / cat if cat in KNOWN_CATEGORIES else root
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / safe_name
    dest_path.write_bytes(content)

    rel_str = str(dest_path.relative_to(root)).replace("\\", "/")
    return ResourceDoc(
        id=f"{source_label}/{rel_str}",
        name=rel_str,
        category=cat,
        source_dir=source_label,
        ext=dest_path.suffix.lower(),
        path=dest_path,
    )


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


def get_selected_docs_texts(
    docs: list[ResourceDoc],
) -> tuple[list[tuple[ResourceDoc, str]], list[ResourceDoc]]:
    """Separa los docs con texto extraíble de los que requieren OCR/Visión (imágenes o PDFs escaneados)."""
    with_text: list[tuple[ResourceDoc, str]] = []
    need_ocr: list[ResourceDoc] = []
    for doc in docs:
        content = _read_resource_text(doc.path)
        if len(content) >= 30:
            with_text.append((doc, content))
        else:
            need_ocr.append(doc)
    return with_text, need_ocr


def get_filtered_rubric_docs(
    selected_ids: list[str] | None = None,
    disciplina: str | None = None,
) -> list[ResourceDoc]:
    return _filter_docs(list_rubric_docs(), selected_ids, disciplina)


def get_filtered_material_docs(
    selected_ids: list[str] | None = None,
    disciplina: str | None = None,
) -> list[ResourceDoc]:
    return _filter_docs(list_material_docs(), selected_ids, disciplina)


def get_filtered_exam_model_docs(
    selected_ids: list[str] | None = None,
) -> list[ResourceDoc]:
    if not selected_ids:
        return []
    id_set = set(selected_ids)
    return [d for d in list_exam_model_docs() if d.id in id_set]


def format_rubrics_context(
    selected_ids: list[str] | None = None,
    disciplina: str | None = None,
) -> tuple[str, list[str]]:
    """Formatea las rúbricas seleccionadas y devuelve (texto_contexto, ids_usados)."""
    docs = get_filtered_rubric_docs(selected_ids, disciplina)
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


def format_exam_models_context(
    selected_ids: list[str] | None = None,
) -> tuple[str, list[str]]:
    """Formatea el modelo/enunciado de examen seleccionado para enviarlo a los agentes."""
    if not selected_ids:
        return "", []
    id_set = set(selected_ids)
    docs = [d for d in list_exam_model_docs() if d.id in id_set]
    blocks = ["=== ENUNCIADO DO EXAME MODELO A CORRIXIR ==="]
    used_ids: list[str] = []
    for doc in docs:
        content = _read_resource_text(doc.path)
        if content:
            used_ids.append(doc.id)
            blocks.append(f"\n--- Modelo de exame [{doc.category}]: {doc.id} ---\n{content}")
    if not used_ids:
        return "", []
    return "\n".join(blocks), used_ids
