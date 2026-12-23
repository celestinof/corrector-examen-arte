import asyncio
import base64
import json
import logging
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pymupdf
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.gemini_pipeline import (
    GROQ_BASE_URL,
    MAX_IMAGES_PER_VISION_CALL,
    OPENROUTER_BASE_URL,
    ProviderConfig,
    _call_gemini,
    _call_openai_compat,
    _extract_json_object,
    _ordered_providers,
)
from app.rate_limiter import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)


class PageBoundary(BaseModel):
    page: int = Field(..., ge=1, description="Número de página (1-indexed)")
    student_code: str = Field(
        default="",
        description="Número o código de alumno escrito en la parte superior/cabecera de esta página (ej. '12', '04', 'A15'). Vacío si no se ve.",
    )
    starts_new_student: bool = Field(..., description="True si en esta página empieza un examen de un nuevo alumno")
    student_name: str = Field(default="", description="Nombre o identificador completo del alumno si es visible")


class PageBoundaryBatch(BaseModel):
    pages: list[PageBoundary] = Field(default_factory=list)


def _sanitize_label(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9ÁÉÍÓÚáéíóúÑñÜü_-]+", "_", text.strip())
    return cleaned.strip("_")[:40]


def split_pdf_fixed_pages(
    filename: str,
    pdf_bytes: bytes,
    pages_per_student: int,
) -> list[tuple[str, bytes]]:
    """Divide un PDF en bloques de N páginas por alumno."""
    if pages_per_student < 1:
        return [(filename, pdf_bytes)]

    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)
    if total_pages <= pages_per_student:
        doc.close()
        return [(filename, pdf_bytes)]

    stem = Path(filename).stem
    chunks: list[tuple[str, bytes]] = []
    try:
        idx = 1
        for start in range(0, total_pages, pages_per_student):
            end = min(start + pages_per_student - 1, total_pages - 1)
            sub = pymupdf.open()
            try:
                sub.insert_pdf(doc, from_page=start, to_page=end)
                out_bytes = sub.tobytes()
            finally:
                sub.close()
            out_name = f"{stem}_alumno_{idx:02d}_p{start + 1}-{end + 1}.pdf"
            chunks.append((out_name, out_bytes))
            idx += 1
    finally:
        doc.close()
    return chunks


def _render_thumbnails_data_urls(pdf_bytes: bytes, dpi: int = 95) -> list[str]:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    urls: list[str] = []
    matrix = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    try:
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            b64 = base64.b64encode(pix.tobytes("jpeg", jpg_quality=75)).decode("ascii")
            urls.append(f"data:image/jpeg;base64,{b64}")
    finally:
        doc.close()
    return urls


async def _detect_boundaries_chunk(
    *,
    config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    gemini_client: genai.Client | None,
    page_numbers: list[int],
    data_urls: list[str],
) -> list[PageBoundary]:
    prompt = f"""Analiza estas {len(page_numbers)} páginas consecutivas de un PDF que contiene los exámenes escaneados de varios alumnos.
Los números de página reales mostrados en orden son: {page_numbers}.

PISTA CLAVE: En la parte superior / cabecera de las páginas suele aparecer escrito el **número o código de alumno**. Cuando el código/número cambia respecto a la página anterior, cambia el alumno.

Para cada página, indica:
- `page`: el número de página exacto de la lista anterior.
- `student_code`: el número o código de alumno visible en la cabecera/parte superior de esa página (ej. "01", "14", "23"). Si no hay ninguno visible, `""`.
- `starts_new_student`: `true` si cambia el código de alumno o empieza un examen nuevo; `false` si continúa el mismo alumno.
- `student_name`: nombre del alumno si es visible (si no, `""`).

Devuelve JSON estricto con `{{"pages": [...]}}`."""

    schema_json = json.dumps(PageBoundaryBatch.model_json_schema(), ensure_ascii=False)
    errors: list[str] = []

    for provider in _ordered_providers(config.preferred_provider, config.cascade_order, config.cascade_mode):
        if provider == "gemini" and config.gemini_api_key and gemini_client is not None:
            for g_model in [config.gemini_model, config.gemini_fallback_model]:
                if not g_model:
                    continue
                try:
                    parts: list[Any] = [prompt]
                    for url in data_urls:
                        b64_data = url.split(",", 1)[1]
                        parts.append(types.Part.from_bytes(data=base64.b64decode(b64_data), mime_type="image/jpeg"))
                    raw = await _call_gemini(
                        client=gemini_client,
                        rate_limiter=rate_limiter,
                        model=g_model,
                        contents=parts,
                        config=types.GenerateContentConfig(
                            temperature=0.0,
                            response_mime_type="application/json",
                            response_schema=PageBoundaryBatch,
                        ),
                    )
                    parsed = PageBoundaryBatch.model_validate(_extract_json_object(raw))
                    return parsed.pages
                except Exception as exc:
                    logger.warning("Fallo detección límites en gemini:%s -> %s", g_model, exc)
                    errors.append(f"gemini:{g_model} ({exc})")

        elif provider == "groq" and config.groq_api_key and config.groq_vision_model:
            try:
                content_parts: list[dict[str, Any]] = [
                    {
                        "type": "text",
                        "text": f"{prompt}\n\nResponde ÚNICAMENTE con un JSON válido que cumpla este esquema:\n{schema_json}",
                    }
                ]
                for url in data_urls:
                    content_parts.append({"type": "image_url", "image_url": {"url": url}})
                raw = await _call_openai_compat(
                    api_key=config.groq_api_key,
                    base_url=GROQ_BASE_URL,
                    model=config.groq_vision_model,
                    messages=[{"role": "user", "content": content_parts}],
                    temperature=0.0,
                )
                parsed = PageBoundaryBatch.model_validate(_extract_json_object(raw))
                return parsed.pages
            except Exception as exc:
                logger.warning("Fallo detección límites en groq:%s -> %s", config.groq_vision_model, exc)
                errors.append(f"groq:{config.groq_vision_model} ({exc})")

        elif provider == "openrouter" and config.openrouter_api_key and config.openrouter_model:
            try:
                content_parts = [
                    {
                        "type": "text",
                        "text": f"{prompt}\n\nResponde ÚNICAMENTE con un JSON válido que cumpla este esquema:\n{schema_json}",
                    }
                ]
                for url in data_urls:
                    content_parts.append({"type": "image_url", "image_url": {"url": url}})
                raw = await _call_openai_compat(
                    api_key=config.openrouter_api_key,
                    base_url=OPENROUTER_BASE_URL,
                    model=config.openrouter_model,
                    messages=[{"role": "user", "content": content_parts}],
                    temperature=0.0,
                    extra_headers={"X-Title": "Corrector PAU Historia da Arte"},
                )
                parsed = PageBoundaryBatch.model_validate(_extract_json_object(raw))
                return parsed.pages
            except Exception as exc:
                logger.warning("Fallo detección límites en openrouter:%s -> %s", config.openrouter_model, exc)
                errors.append(f"openrouter:{config.openrouter_model} ({exc})")

    raise RuntimeError(
        "No se pudo detectar la separación de alumnos con ningún proveedor de visión: "
        + " | ".join(errors or ["sin claves de visión configuradas"])
    )


async def split_pdf_auto_with_ai(
    *,
    filename: str,
    pdf_bytes: bytes,
    provider_config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    on_progress: Callable[[int, int, str], Awaitable[None]] | None = None,
) -> list[tuple[str, bytes]]:
    """Detecta con IA dónde empieza cada alumno en un PDF conjunto y lo divide en PDFs individuales."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(doc)
    doc.close()

    if total_pages <= 1:
        return [(filename, pdf_bytes)]

    if on_progress:
        await on_progress(0, total_pages, f"Renderizando {total_pages} páginas de {filename}...")

    thumb_urls = await asyncio.to_thread(_render_thumbnails_data_urls, pdf_bytes)
    gemini_client = genai.Client(api_key=provider_config.gemini_api_key) if provider_config.gemini_api_key else None

    boundaries_by_page: dict[int, PageBoundary] = {}
    for idx in range(0, total_pages, MAX_IMAGES_PER_VISION_CALL):
        chunk_urls = thumb_urls[idx : idx + MAX_IMAGES_PER_VISION_CALL]
        page_nums = list(range(idx + 1, idx + 1 + len(chunk_urls)))
        if on_progress:
            await on_progress(
                idx,
                total_pages,
                f"Detectando inicio de exámenes (páginas {page_nums[0]}–{page_nums[-1]} de {total_pages})...",
            )
        detected = await _detect_boundaries_chunk(
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            page_numbers=page_nums,
            data_urls=chunk_urls,
        )
        for item in detected:
            if 1 <= item.page <= total_pages:
                boundaries_by_page[item.page] = item
        if on_progress:
            await on_progress(
                page_nums[-1],
                total_pages,
                f"Analizadas {page_nums[-1]} de {total_pages} páginas...",
            )

    starts: list[tuple[int, str]] = []
    current_code = ""
    for p in range(1, total_pages + 1):
        info = boundaries_by_page.get(p)
        page_code = (info.student_code or "").strip().lower() if info else ""
        page_label = ""
        if info:
            page_label = info.student_name.strip() or info.student_code.strip()

        if p == 1:
            starts.append((p, page_label))
            current_code = page_code
            continue

        code_changed = bool(page_code and current_code and page_code != current_code)
        same_code = bool(page_code and current_code and page_code == current_code)
        new_by_flag = bool(info and info.starts_new_student and not same_code)

        if code_changed or new_by_flag:
            starts.append((p, page_label))
            if page_code:
                current_code = page_code
        elif page_code and not current_code:
            current_code = page_code

    if len(starts) <= 1:
        return [(filename, pdf_bytes)]

    stem = Path(filename).stem
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    results: list[tuple[str, bytes]] = []
    try:
        for i, (start_page, student_name) in enumerate(starts):
            end_page = (starts[i + 1][0] - 1) if (i + 1 < len(starts)) else total_pages
            sub = pymupdf.open()
            try:
                sub.insert_pdf(doc, from_page=start_page - 1, to_page=end_page - 1)
                out_bytes = sub.tobytes()
            finally:
                sub.close()
            safe_student = _sanitize_label(student_name)
            suffix_name = f"_{safe_student}" if safe_student else ""
            out_name = f"{stem}_alumno_{i + 1:02d}{suffix_name}_p{start_page}-{end_page}.pdf"
            results.append((out_name, out_bytes))
    finally:
        doc.close()

    return results
