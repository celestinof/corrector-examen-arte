import asyncio
import base64
import json
import logging
import os
import re
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

import pymupdf
from google import genai
from google.genai import types
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.knowledge_loader import (
    IMAGE_EXTENSIONS,
    ResourceDoc,
    extract_text_from_bytes,
    get_filtered_exam_model_docs,
    get_filtered_material_docs,
    get_filtered_rubric_docs,
    get_selected_docs_texts,
)
from app.rate_limiter import SlidingWindowRateLimiter
from app.schemas import CorreccionExamen

logger = logging.getLogger(__name__)

INLINE_PDF_MAX_BYTES = 19 * 1024 * 1024  # Margen seguro bajo el límite de 20 MB
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MAX_IMAGES_PER_VISION_CALL = 5

PROMPT_OCR_VISION = """Eres `agent_ocr_vision`, un especialista en paleografía moderna, lectura de manuscritos y estructuración de documentos de exámenes PAU (Selectividade) de Historia da Arte en Galicia.

Analiza todas las páginas del PDF manuscrito del alumno y realiza una transcripción fiel siguiendo estas reglas estrictas:
1. Mantén el idioma original del alumno (galego o castellano) sin traducir ni mezclar.
2. NO corrijas automáticamente las faltas de ortografía, acentuación ni gramática: transcribe exactamente lo que escribió el alumno.
3. Identifica y estructura las respuestas según las preguntas o bloques del examen PAU (ej. Pregunta 1 - Obra A, Pregunta 2, etc.).
4. Si hay palabras o fragmentos imposibles de leer, indícalo con la etiqueta exacta `[ILEGIBLE]`.
5. Señala entre corchetes si hay tachones relevantes (`[TACHADO: ...]`) o anotaciones al margen (`[MARGEN: ...]`).
6. Si es visible un nombre, DNI o código de alumno en la cabecera, inclúyelo al principio; si no, indica `No visible`.
7. Indica claramente el idioma principal detectado (`gl` o `es`) y señala si el alumno mezcla gallego y castellano en sus respuestas.
8. **REGLA IMPERATIVA (enunciados):** Si el PDF incluye hojas impresas de enunciados con anotaciones manuscritas, esquemas o tachones escritos encima del enunciado, **ignóralos por completo**; no los transcribas como respuesta del alumno (transcribe únicamente las respuestas redactadas por el alumno)."""

DISCIPLINA_GUIDANCE = {
    "pintura": "Enfoque específico de **Pintura**: analiza con rigor a composición, perspectiva, tratamento da luz e da cor, pincelada/técnica, soporte, iconografía e simbolismo.",
    "arquitectura": "Enfoque específico de **Arquitectura**: analiza con rigor a planta, alzado, materiais, sistema construtivo (arcos, bóvedas, cúpulas, empuxes e contrarrestos), espazo interior/exterior, ornamentación e función.",
    "escultura": "Enfoque específico de **Escultura**: analiza con rigor a tipoloxía (vulto redondo ou relevo), materiais e técnica, tratamento anatómico e de roupaxes/panos, composición, movemento, superficies/luz e expresividade.",
    "todas": "Enfoque **Mixto (Pintura / Arquitectura / Escultura)**: adapta os criterios técnicos á tipoloxía específica de cada obra ou exercicio do exame.",
}

PROMPT_ART_HISTORIAN = """Eres `agent_art_historian`, Catedrático e especialista experto no currículo e nas directrices oficiais de avaliación.

Recibes:
1) A rúbrica oficial seleccionada (de `rubricas/` ou `plantilla_correccion/`).
2) A materia e solucións modelo seleccionadas (de `materia/` ou `soluciones/`).
3) A transcrición literal do exame do alumno realizada por `agent_ocr_vision`.

{disciplina_guidance}

A túa tarefa é elaborar un informe técnico rigoroso contrastando a transcrición coa rúbrica e a materia de referencia:
- Extrae exactamente a estrutura, exercicios, subapartados e puntuacións máximas da rúbrica seleccionada.
- Se a rúbrica inclúe criterios condicionais segundo a opción escollida polo alumno nun exercicio ou pregunta, aplica estritamente os subapartados correspondentes á opción escollida.
- Avalía cada exercicio ou pregunta respondida (identificación, contexto, tratamento formal/estilístico ou contido técnico, interpretación e expresión escrita/morfosintaxe).
- Valora o uso adecuado do vocabulario específico da materia.
- Detecta anacronismos, erros conceptuais graves ou divagacións fóra de tema.
- **REGLA IMPERATIVA (anotacións nos enunciados):** As anotacións, esquemas ou apuntamentos escritos nas follas dos enunciados **non contan para nada (nin positivo nin negativo)**; simplemente ignóranse por completo.
{idioma_rule}
{ortografia_rule}
- Regra anti-alucinacións: se un dato esixido na rúbrica NON aparece na transcrición do alumno, indícao explicitamente como omitido."""

PROMPT_GRADER_CIUG = """Eres `agent_grader_ciug`, corrector oficial de tribunal de avaliación.

Recibes:
1) A rúbrica oficial seleccionada.
2) A materia e solucións modelo de referencia.
3) A transcrición literal do exame (`agent_ocr_vision`).
4) O informe técnico detallado (`agent_art_historian`).

A túa tarefa é emitir a cualificación oficial e o feedback en formato JSON estrito seguindo o esquema requirido:
- **Enche `hoja_rubrica` completa:** Inclúe TODAS as filas/apartados da rúbrica oficial seleccionada cos seus pesos exactos. En cada fila pon `puntuacion_obtenida`, `puntuacion_maxima` e un **`motivo_breve`** claro e conciso (1-2 frases) que explique por que ten esa nota nese apartado.
- Asigna `puntuacion_obtenida` e `puntuacion_maxima` por cada exercicio/pregunta en `desglose_preguntas` de forma totalmente coherente con `hoja_rubrica`.
- Calcula `sumatorio_bruto` como a suma exacta de `puntuacion_obtenida` en `hoja_rubrica`.
- Se un dato esixido pola rúbrica non está presente na transcrición do alumno, puntúa ese subapartado con `0`.
- **REGLA IMPERATIVA (anotacións nos enunciados):** Calquera anotación nas follas dos enunciados **non conta para nada (nin positivo nin negativo)**; ignóraa completamente ao cualificar.
{idioma_rule}
- **Informe detallado de erros e ortografía:**
  - En cada pregunta, lista en `errores_u_omisiones` todos os **erros de contido** (datos incorrectos, anacronismos, conceptos mal explicados ou omisións respecto á rúbrica).
  - En `faltas_ortografia`, enumera **cada falta de ortografía real detectada** segundo a normativa do idioma escollido polo alumno (`gl` ou `es`), indicando a palabra errónea, a forma correcta e onde aparece.
{ortografia_calc_rule}
- En `desglose_preguntas`, conserva en `transcripcion` a transcrición literal correspondente a esa pregunta.
- Redacta `comentario_corrector` e `observaciones_generales` de forma construtiva, clara e xustificada.
- Se `alumno_id` non é visible na transcrición, usa `{filename}`."""


@dataclass
class CorrectionOptions:
    disciplina: str = "todas"  # todas | pintura | arquitectura | escultura
    exam_model_ids: list[str] | None = None
    rubric_ids: list[str] | None = None
    material_ids: list[str] | None = None
    penalizar_ortografia: bool = True
    prohibir_mezcla_idiomas: bool = True


@dataclass
class ProviderConfig:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_vision_model: str = "meta-llama/llama-4-maverick-17b-128e-instruct"
    groq_text_model: str = "openai/gpt-oss-120b"
    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemini-3.5-flash"
    preferred_provider: str = "auto"  # auto | gemini | groq | openrouter
    cascade_mode: str = "cascade"  # cascade | single
    cascade_order: list[str] | None = None


StageCallback = Callable[[str], Awaitable[None]]
LogCallback = Callable[[str], Awaitable[None]]


def _build_pdf_part(
    client: genai.Client, pdf_bytes: bytes, filename: str, uploaded_refs: list[Any]
) -> types.Part | Any:
    """Usa inline bytes para PDFs < 19 MB o File API para archivos más grandes."""
    if len(pdf_bytes) <= INLINE_PDF_MAX_BYTES:
        return types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        uploaded = client.files.upload(
            file=tmp_path,
            config=types.UploadFileConfig(mime_type="application/pdf", display_name=filename),
        )
        uploaded_refs.append(uploaded)
        return uploaded
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def _render_pdf_to_jpeg_data_urls(pdf_bytes: bytes, dpi: int = 160) -> list[str]:
    """Renderiza cada página de un PDF a JPEG en base64 para modelos de visión sin soporte PDF nativo."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    urls: list[str] = []
    matrix = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    try:
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img_bytes = pix.tobytes("jpeg", jpg_quality=88)
            b64 = base64.b64encode(img_bytes).decode("ascii")
            urls.append(f"data:image/jpeg;base64,{b64}")
    finally:
        doc.close()
    return urls


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Extrae y parsea el objeto JSON de una respuesta LLM."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


async def _call_gemini(
    client: genai.Client,
    rate_limiter: SlidingWindowRateLimiter,
    model: str,
    contents: list[Any],
    config: types.GenerateContentConfig | None = None,
) -> str:
    await rate_limiter.acquire()

    def _run() -> str:
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=config,
        )
        return response.text or ""

    return await asyncio.to_thread(_run)


async def _call_openai_compat(
    *,
    api_key: str,
    base_url: str,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.2,
    json_mode: bool = False,
    extra_headers: dict[str, str] | None = None,
) -> str:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        default_headers=extra_headers or {},
        timeout=120.0,
    )
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = await client.chat.completions.create(**kwargs)
    return response.choices[0].message.content or ""


def _ordered_providers(
    preferred: str,
    cascade_order: list[str] | None = None,
    cascade_mode: str = "cascade",
) -> list[str]:
    base = [p for p in (cascade_order or ["gemini", "groq", "openrouter"]) if p in ("gemini", "groq", "openrouter")]
    for p in ("gemini", "groq", "openrouter"):
        if p not in base:
            base.append(p)
    pref = (preferred or "auto").lower()
    ordered = [pref] + [x for x in base if x != pref] if pref in base else base
    if cascade_mode == "single":
        return ordered[:1]
    return ordered


def _file_bytes_to_data_urls(file_bytes: bytes, filename: str, dpi: int = 160) -> list[str]:
    """Convierte PDF o imagen (.jpg/.png/.webp) en data URLs para modelos de visión."""
    ext = os.path.splitext(filename)[1].lower()
    if ext in IMAGE_EXTENSIONS:
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        b64 = base64.b64encode(file_bytes).decode("ascii")
        return [f"data:{mime};base64,{b64}"]
    return _render_pdf_to_jpeg_data_urls(file_bytes, dpi=dpi)


def _build_multimodal_part(
    client: genai.Client, file_bytes: bytes, filename: str, uploaded_refs: list[Any]
) -> types.Part | Any:
    ext = os.path.splitext(filename)[1].lower()
    if ext in IMAGE_EXTENSIONS:
        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        return types.Part.from_bytes(data=file_bytes, mime_type=mime)
    return _build_pdf_part(client, file_bytes, filename, uploaded_refs)


async def _run_vision_openai_compat(
    *,
    api_key: str,
    base_url: str,
    model: str,
    examen_bytes: bytes,
    filename: str = "documento.pdf",
    prompt_text: str = PROMPT_OCR_VISION,
    extra_headers: dict[str, str] | None = None,
) -> str:
    page_urls = await asyncio.to_thread(_file_bytes_to_data_urls, examen_bytes, filename)
    chunks_text: list[str] = []
    for idx in range(0, len(page_urls), MAX_IMAGES_PER_VISION_CALL):
        batch_urls = page_urls[idx : idx + MAX_IMAGES_PER_VISION_CALL]
        content_parts: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": f"{prompt_text}\n\n(Páginas {idx + 1} a {idx + len(batch_urls)} de {len(page_urls)})",
            }
        ]
        for url in batch_urls:
            content_parts.append({"type": "image_url", "image_url": {"url": url}})
        chunk_out = await _call_openai_compat(
            api_key=api_key,
            base_url=base_url,
            model=model,
            messages=[{"role": "user", "content": content_parts}],
            temperature=0.1,
            extra_headers=extra_headers,
        )
        chunks_text.append(chunk_out)
    return "\n\n".join(chunks_text).strip()


async def _run_ocr_with_fallback(
    *,
    config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    gemini_client: genai.Client | None,
    examen_part: Any,
    examen_bytes: bytes,
    filename: str = "documento.pdf",
    prompt_text: str = PROMPT_OCR_VISION,
) -> tuple[str, str]:
    errors: list[str] = []

    for provider in _ordered_providers(config.preferred_provider, config.cascade_order, config.cascade_mode):
        if provider == "gemini" and config.gemini_api_key and gemini_client is not None:
            gemini_models = [config.gemini_model]
            if config.gemini_fallback_model and config.gemini_fallback_model != config.gemini_model:
                gemini_models.append(config.gemini_fallback_model)
            for g_model in gemini_models:
                try:
                    text = await _call_gemini(
                        client=gemini_client,
                        rate_limiter=rate_limiter,
                        model=g_model,
                        contents=[prompt_text, examen_part],
                        config=types.GenerateContentConfig(temperature=0.1),
                    )
                    if text.strip():
                        return text, f"gemini:{g_model}"
                except Exception as exc:
                    logger.warning("Fallo OCR en gemini:%s -> %s", g_model, exc)
                    errors.append(f"gemini:{g_model} ({exc})")

        elif provider == "groq" and config.groq_api_key and config.groq_vision_model:
            try:
                combined = await _run_vision_openai_compat(
                    api_key=config.groq_api_key,
                    base_url=GROQ_BASE_URL,
                    model=config.groq_vision_model,
                    examen_bytes=examen_bytes,
                    filename=filename,
                    prompt_text=prompt_text,
                )
                if combined:
                    return combined, f"groq:{config.groq_vision_model}"
            except Exception as exc:
                logger.warning("Fallo OCR en groq:%s -> %s", config.groq_vision_model, exc)
                errors.append(f"groq:{config.groq_vision_model} ({exc})")

        elif provider == "openrouter" and config.openrouter_api_key and config.openrouter_model:
            try:
                combined = await _run_vision_openai_compat(
                    api_key=config.openrouter_api_key,
                    base_url=OPENROUTER_BASE_URL,
                    model=config.openrouter_model,
                    examen_bytes=examen_bytes,
                    filename=filename,
                    prompt_text=prompt_text,
                    extra_headers={"X-Title": "Corrector PAU Historia da Arte"},
                )
                if combined:
                    return combined, f"openrouter:{config.openrouter_model}"
            except Exception as exc:
                logger.warning("Fallo OCR en openrouter:%s -> %s", config.openrouter_model, exc)
                errors.append(f"openrouter:{config.openrouter_model} ({exc})")

    raise RuntimeError(
        "Todos los proveedores de visión fallaron en OCR: " + " | ".join(errors or ["sin claves configuradas"])
    )


async def _run_text_with_fallback(
    *,
    config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    gemini_client: genai.Client | None,
    prompt_parts: list[str],
    temperature: float = 0.2,
) -> tuple[str, str]:
    errors: list[str] = []
    joined_prompt = "\n\n".join(prompt_parts)

    for provider in _ordered_providers(config.preferred_provider, config.cascade_order, config.cascade_mode):
        if provider == "gemini" and config.gemini_api_key and gemini_client is not None:
            gemini_models = [config.gemini_model]
            if config.gemini_fallback_model and config.gemini_fallback_model != config.gemini_model:
                gemini_models.append(config.gemini_fallback_model)
            for g_model in gemini_models:
                try:
                    text = await _call_gemini(
                        client=gemini_client,
                        rate_limiter=rate_limiter,
                        model=g_model,
                        contents=prompt_parts,
                        config=types.GenerateContentConfig(temperature=temperature),
                    )
                    if text.strip():
                        return text, f"gemini:{g_model}"
                except Exception as exc:
                    logger.warning("Fallo análisis en gemini:%s -> %s", g_model, exc)
                    errors.append(f"gemini:{g_model} ({exc})")

        elif provider == "groq" and config.groq_api_key and config.groq_text_model:
            try:
                text = await _call_openai_compat(
                    api_key=config.groq_api_key,
                    base_url=GROQ_BASE_URL,
                    model=config.groq_text_model,
                    messages=[{"role": "user", "content": joined_prompt}],
                    temperature=temperature,
                )
                if text.strip():
                    return text, f"groq:{config.groq_text_model}"
            except Exception as exc:
                logger.warning("Fallo análisis en groq:%s -> %s", config.groq_text_model, exc)
                errors.append(f"groq:{config.groq_text_model} ({exc})")

        elif provider == "openrouter" and config.openrouter_api_key and config.openrouter_model:
            try:
                text = await _call_openai_compat(
                    api_key=config.openrouter_api_key,
                    base_url=OPENROUTER_BASE_URL,
                    model=config.openrouter_model,
                    messages=[{"role": "user", "content": joined_prompt}],
                    temperature=temperature,
                    extra_headers={"X-Title": "Corrector PAU Historia da Arte"},
                )
                if text.strip():
                    return text, f"openrouter:{config.openrouter_model}"
            except Exception as exc:
                logger.warning("Fallo análisis en openrouter:%s -> %s", config.openrouter_model, exc)
                errors.append(f"openrouter:{config.openrouter_model} ({exc})")

    raise RuntimeError(
        "Todos los proveedores fallaron en análisis curricular: " + " | ".join(errors or ["sin claves configuradas"])
    )


async def _run_json_with_fallback(
    *,
    config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    gemini_client: genai.Client | None,
    prompt_parts: list[str],
) -> tuple[CorreccionExamen, str]:
    errors: list[str] = []
    schema_json = json.dumps(CorreccionExamen.model_json_schema(), ensure_ascii=False)
    joined_prompt_with_schema = (
        "\n\n".join(prompt_parts)
        + f"\n\n=== ESQUEMA JSON OBLIGATORIO ===\nResponde ÚNICAMENTE con un objeto JSON válido que cumpla este JSON Schema:\n{schema_json}"
    )

    for provider in _ordered_providers(config.preferred_provider, config.cascade_order, config.cascade_mode):
        if provider == "gemini" and config.gemini_api_key and gemini_client is not None:
            gemini_models = [config.gemini_model]
            if config.gemini_fallback_model and config.gemini_fallback_model != config.gemini_model:
                gemini_models.append(config.gemini_fallback_model)
            for g_model in gemini_models:
                try:
                    raw = await _call_gemini(
                        client=gemini_client,
                        rate_limiter=rate_limiter,
                        model=g_model,
                        contents=prompt_parts,
                        config=types.GenerateContentConfig(
                            temperature=0.1,
                            response_mime_type="application/json",
                            response_schema=CorreccionExamen,
                        ),
                    )
                    parsed = CorreccionExamen.model_validate(_extract_json_object(raw))
                    return parsed, f"gemini:{g_model}"
                except Exception as exc:
                    logger.warning("Fallo evaluación en gemini:%s -> %s", g_model, exc)
                    errors.append(f"gemini:{g_model} ({exc})")

        elif provider == "groq" and config.groq_api_key and config.groq_text_model:
            try:
                raw = await _call_openai_compat(
                    api_key=config.groq_api_key,
                    base_url=GROQ_BASE_URL,
                    model=config.groq_text_model,
                    messages=[{"role": "user", "content": joined_prompt_with_schema}],
                    temperature=0.1,
                    json_mode=True,
                )
                parsed = CorreccionExamen.model_validate(_extract_json_object(raw))
                return parsed, f"groq:{config.groq_text_model}"
            except Exception as exc:
                logger.warning("Fallo evaluación en groq:%s -> %s", config.groq_text_model, exc)
                errors.append(f"groq:{config.groq_text_model} ({exc})")

        elif provider == "openrouter" and config.openrouter_api_key and config.openrouter_model:
            try:
                raw = await _call_openai_compat(
                    api_key=config.openrouter_api_key,
                    base_url=OPENROUTER_BASE_URL,
                    model=config.openrouter_model,
                    messages=[{"role": "user", "content": joined_prompt_with_schema}],
                    temperature=0.1,
                    extra_headers={"X-Title": "Corrector PAU Historia da Arte"},
                )
                parsed = CorreccionExamen.model_validate(_extract_json_object(raw))
                return parsed, f"openrouter:{config.openrouter_model}"
            except Exception as exc:
                logger.warning("Fallo evaluación en openrouter:%s -> %s", config.openrouter_model, exc)
                errors.append(f"openrouter:{config.openrouter_model} ({exc})")

    raise RuntimeError(
        "Todos los proveedores fallaron en evaluación JSON: " + " | ".join(errors or ["sin claves configuradas"])
    )


class ResourceAnalysisResult(BaseModel):
    tipo_detectado: Literal["rubrica", "materia", "modelo_examen"] = Field(
        ..., description="Tipo de documento: rubrica, materia o modelo_examen"
    )
    disciplina_detectada: Literal["pintura", "arquitectura", "escultura", "general"] = Field(
        ..., description="Disciplina artística principal: pintura, arquitectura, escultura o general"
    )
    resumen_markdown: str = Field(
        ...,
        description="Versión estructurada en Markdown: si es rúbrica, tabla con apartados y pesos; si es modelo de examen, guía de resolución/criterios; si es materia, esquema claro de corrección.",
    )


async def analyze_uploaded_resource_with_ai(
    *,
    provider_config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    filename: str,
    file_bytes: bytes,
    requested_type: str,
    requested_disciplina: str,
    generar_markdown: bool,
) -> ResourceAnalysisResult:
    """Clasifica y opcionalmente estructura en Markdown un modelo de examen, rúbrica o materia."""
    extracted_text = extract_text_from_bytes(filename, file_bytes)

    if len(extracted_text) < 40 and (
        filename.lower().endswith(".pdf") or os.path.splitext(filename)[1].lower() in IMAGE_EXTENSIONS
    ):
        gemini_client = genai.Client(api_key=provider_config.gemini_api_key) if provider_config.gemini_api_key else None
        uploaded_refs: list[Any] = []
        try:
            media_part = (
                await asyncio.to_thread(_build_multimodal_part, gemini_client, file_bytes, filename, uploaded_refs)
                if gemini_client is not None
                else None
            )
            extracted_text, _ = await _run_ocr_with_fallback(
                config=provider_config,
                rate_limiter=rate_limiter,
                gemini_client=gemini_client,
                examen_part=media_part,
                examen_bytes=file_bytes,
                filename=filename,
                prompt_text="Transcribe fielmente todo el texto, tablas, criterios y puntuaciones de este documento o imagen.",
            )
        finally:
            if gemini_client is not None:
                for ref in uploaded_refs:
                    try:
                        await asyncio.to_thread(gemini_client.files.delete, name=ref.name)
                    except Exception:
                        pass

    prompt = f"""Analiza este documento docente subido (`{filename}`) y devuelve un JSON válido.
Reglas:
1. `tipo_detectado`:
   - Usa "{requested_type}" si ya viene fijado (distinto de "auto").
   - Si es "auto", clasifícalo en:
     - `rubrica`: si es una tabla/baremo de puntuación o criterios de evaluación.
     - `modelo_examen`: si es un enunciado de examen para alumnos (preguntas, láminas/obras a comentar).
     - `materia`: si son apuntes, guión de corrección o solución modelo.
2. `disciplina_detectada`:
   - Usa "{requested_disciplina}" si ya viene fijada (distinto de "auto").
   - Si es "auto", clasifícalo en `pintura`, `arquitectura`, `escultura` o `general` (si mezcla varias).
3. `resumen_markdown`:
   - {"Genera un documento Markdown limpio y bien estructurado listo para usar por el corrector automático: si es rúbrica, tabla Markdown con apartados y puntuaciones; si es modelo_examen, guía de corrección/criterios esperados por cada pregunta; si es materia, resumen estructurado." if generar_markdown else "Devuelve una breve descripción de 1 línea."}

=== CONTENIDO DEL DOCUMENTO ===
{extracted_text[:45000]}"""

    schema_json = json.dumps(ResourceAnalysisResult.model_json_schema(), ensure_ascii=False)
    prompt_with_schema = (
        prompt
        + f"\n\n=== ESQUEMA JSON OBLIGATORIO ===\nResponde ÚNICAMENTE con JSON válido:\n{schema_json}"
    )

    gemini_client = genai.Client(api_key=provider_config.gemini_api_key) if provider_config.gemini_api_key else None
    errors: list[str] = []

    if gemini_client is not None:
        for g_model in [provider_config.gemini_model, provider_config.gemini_fallback_model]:
            if not g_model:
                continue
            try:
                raw = await _call_gemini(
                    client=gemini_client,
                    rate_limiter=rate_limiter,
                    model=g_model,
                    contents=[prompt],
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_mime_type="application/json",
                        response_schema=ResourceAnalysisResult,
                    ),
                )
                return ResourceAnalysisResult.model_validate(_extract_json_object(raw))
            except Exception as exc:
                errors.append(f"gemini:{g_model} ({exc})")

    if provider_config.groq_api_key and provider_config.groq_text_model:
        try:
            raw = await _call_openai_compat(
                api_key=provider_config.groq_api_key,
                base_url=GROQ_BASE_URL,
                model=provider_config.groq_text_model,
                messages=[{"role": "user", "content": prompt_with_schema}],
                temperature=0.1,
                json_mode=True,
            )
            return ResourceAnalysisResult.model_validate(_extract_json_object(raw))
        except Exception as exc:
            errors.append(f"groq:{provider_config.groq_text_model} ({exc})")

    if provider_config.openrouter_api_key and provider_config.openrouter_model:
        try:
            raw = await _call_openai_compat(
                api_key=provider_config.openrouter_api_key,
                base_url=OPENROUTER_BASE_URL,
                model=provider_config.openrouter_model,
                messages=[{"role": "user", "content": prompt_with_schema}],
                temperature=0.1,
                extra_headers={"X-Title": "Corrector PAU Historia da Arte"},
            )
            return ResourceAnalysisResult.model_validate(_extract_json_object(raw))
        except Exception as exc:
            errors.append(f"openrouter:{provider_config.openrouter_model} ({exc})")

    raise RuntimeError("No se pudo analizar el recurso con IA: " + " | ".join(errors))


def Path_is_pdf(filename: str) -> bool:
    return filename.lower().endswith(".pdf")


_RESOURCE_OCR_CACHE: dict[str, str] = {}


async def _build_docs_context_with_ocr(
    *,
    header: str,
    item_label: str,
    docs: list[ResourceDoc],
    config: ProviderConfig,
    rate_limiter: SlidingWindowRateLimiter,
    gemini_client: genai.Client | None,
    uploaded_refs: list[Any],
) -> str:
    if not docs:
        return ""
    with_text, need_ocr = get_selected_docs_texts(docs)
    blocks = [header]
    for doc, content in with_text:
        blocks.append(f"\n--- {item_label} [{doc.category}]: {doc.id} ---\n{content}")

    for doc in need_ocr:
        cache_key = f"{doc.id}:{doc.path.stat().st_mtime_ns}"
        ocr_text = _RESOURCE_OCR_CACHE.get(cache_key)
        if ocr_text is None:
            try:
                raw_bytes = doc.path.read_bytes()
                part = (
                    await asyncio.to_thread(_build_multimodal_part, gemini_client, raw_bytes, doc.name, uploaded_refs)
                    if gemini_client is not None
                    else None
                )
                ocr_text, _ = await _run_ocr_with_fallback(
                    config=config,
                    rate_limiter=rate_limiter,
                    gemini_client=gemini_client,
                    examen_part=part,
                    examen_bytes=raw_bytes,
                    filename=doc.name,
                    prompt_text="Transcribe fielmente todo el texto, tablas, criterios y puntuaciones visibles en este documento o imagen.",
                )
                _RESOURCE_OCR_CACHE[cache_key] = ocr_text
            except Exception as exc:
                logger.warning("No se pudo leer con OCR el recurso %s: %s", doc.id, exc)
                ocr_text = ""
        if ocr_text:
            blocks.append(f"\n--- {item_label} [{doc.category}]: {doc.id} ---\n{ocr_text}")

    return "\n".join(blocks) if len(blocks) > 1 else ""


async def run_correction_pipeline(
    *,
    provider_config: ProviderConfig,
    correction_options: CorrectionOptions | None = None,
    examen_bytes: bytes,
    examen_filename: str,
    rate_limiter: SlidingWindowRateLimiter,
    on_stage: StageCallback | None = None,
    on_log: LogCallback | None = None,
) -> tuple[CorreccionExamen, dict[str, str]]:
    """Ejecuta el pipeline secuencial de 3 agentes con fallback automático entre proveedores."""
    opts = correction_options or CorrectionOptions()
    gemini_client = genai.Client(api_key=provider_config.gemini_api_key) if provider_config.gemini_api_key else None
    uploaded_refs: list[Any] = []
    providers_used: dict[str, str] = {}

    async def _log(msg: str) -> None:
        if on_log:
            await on_log(msg)

    disciplina_key = (opts.disciplina or "todas").lower()
    disciplina_guidance = DISCIPLINA_GUIDANCE.get(disciplina_key, DISCIPLINA_GUIDANCE["todas"])

    if opts.prohibir_mezcla_idiomas:
        idioma_rule_analyst = "- **Idioma (galego ou castelán sen mesturar):** O exame pode estar contestado en galego ou en castelán, pero **non pode mesturar ámbalas linguas**. Se o alumno mestura galego e castelán (fóra de termos técnicos ou citas puntuais), rexístrao expresamente como erro de expresión/morfosintaxe."
        idioma_rule_grader = "- **Idioma sen mesturar:** O exame pode estar en galego (`gl`) ou en castelán (`es`), pero non pode mesturar ambas linguas. Indica `mezcla_idiomas: true` se o alumno mestura galego e castelán, e reflicte o impacto na morfosintaxe/expresión e en `observaciones_generales`."
    else:
        idioma_rule_analyst = "- **Idioma:** Identifica o idioma principal (`gl` ou `es`) sen penalizar por alternancia lingüística."
        idioma_rule_grader = "- **Idioma:** Detecta o idioma principal (`gl` ou `es`) e pon `mezcla_idiomas: false` salvo mestura extrema."

    if opts.penalizar_ortografia:
        ortografia_rule_analyst = "- **Ortografía:** Enumera os erros ortográficos literais detectados na transcrición para poder calcular a penalización (`-0,1` puntos por falta, máximo `-1,0` punto na nota final)."
        ortografia_calc_rule = "  - Calcula `penalizacion_ortografia` = `min(1.0, 0.1 * len(faltas_ortografia))` (0,1 puntos por falta, máximo 1,0 punto). Calcula `nota_final` = `max(0.0, min(10.0, sumatorio_bruto - penalizacion_ortografia))` e indícao en `observaciones_generales`."
    else:
        ortografia_rule_analyst = "- **Ortografía:** Sinala as faltas ortográficas detectadas a título informativo (sen desconto numérico)."
        ortografia_calc_rule = "  - Pon `penalizacion_ortografia` = `0.0` (sen desconto por ortografía neste lote) e `nota_final` = `max(0.0, min(10.0, sumatorio_bruto))`."

    try:
        examen_part = (
            await asyncio.to_thread(
                _build_pdf_part, gemini_client, examen_bytes, examen_filename, uploaded_refs
            )
            if gemini_client is not None
            else None
        )

        # 1. Agente Extractor y Transcriptor (Visión)
        if on_stage:
            await on_stage("ocr")
        await _log(f"Iniciando lectura manuscrita (OCR) de {examen_filename}...")
        transcripcion, ocr_provider = await _run_ocr_with_fallback(
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            examen_part=examen_part,
            examen_bytes=examen_bytes,
        )
        providers_used["ocr"] = ocr_provider
        await _log(f"OCR completado con {ocr_provider} ({len(transcripcion)} caracteres).")

        # 2. Agente Analista Curricular (Texto)
        if on_stage:
            await on_stage("analysis")
        await _log("Cargando enunciado, rúbrica e materia de referencia...")
        exam_models_context = await _build_docs_context_with_ocr(
            header="=== ENUNCIADO DO EXAME MODELO A CORRIXIR ===",
            item_label="Modelo de exame",
            docs=get_filtered_exam_model_docs(opts.exam_model_ids),
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            uploaded_refs=uploaded_refs,
        )
        rubrics_context = await _build_docs_context_with_ocr(
            header="=== RÚBRICA OFICIAL DE CORRECCIÓN ===",
            item_label="Rúbrica",
            docs=get_filtered_rubric_docs(opts.rubric_ids, disciplina_key),
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            uploaded_refs=uploaded_refs,
        )
        materials_context = await _build_docs_context_with_ocr(
            header="=== MATERIA E SOLUCIÓNS MODELO DE REFERENCIA ===",
            item_label="Materia",
            docs=get_filtered_material_docs(opts.material_ids, disciplina_key),
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            uploaded_refs=uploaded_refs,
        )
        prompt_analyst = PROMPT_ART_HISTORIAN.format(
            disciplina_guidance=disciplina_guidance,
            idioma_rule=idioma_rule_analyst,
            ortografia_rule=ortografia_rule_analyst,
        )
        analyst_parts: list[str] = [prompt_analyst]
        if exam_models_context:
            analyst_parts.append(exam_models_context)
        if rubrics_context:
            analyst_parts.append(rubrics_context)
        if materials_context:
            analyst_parts.append(materials_context)
        analyst_parts.append(
            f"=== TRANSCRIPCIÓN DEL ALUMNO ({examen_filename}) ===\n{transcripcion}"
        )
        await _log("Analizando contido, erros e ortografía...")
        analisis_curricular, analysis_provider = await _run_text_with_fallback(
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            prompt_parts=analyst_parts,
            temperature=0.2,
        )
        providers_used["analysis"] = analysis_provider
        await _log(f"Análise completada con {analysis_provider}.")

        # 3. Agente Evaluador y Generador de Feedback (JSON estricto)
        if on_stage:
            await on_stage("grading")
        await _log("Calculando nota, xerando rúbrica e informe final...")
        prompt_grader = PROMPT_GRADER_CIUG.format(
            filename=examen_filename,
            idioma_rule=idioma_rule_grader,
            ortografia_calc_rule=ortografia_calc_rule,
        )
        grader_parts: list[str] = [prompt_grader]
        if exam_models_context:
            grader_parts.append(exam_models_context)
        if rubrics_context:
            grader_parts.append(rubrics_context)
        if materials_context:
            grader_parts.append(materials_context)
        grader_parts.extend(
            [
                f"=== TRANSCRIPCIÓN DEL ALUMNO ===\n{transcripcion}",
                f"=== INFORME ANALISTA CURRICULAR ===\n{analisis_curricular}",
            ]
        )
        correccion, grading_provider = await _run_json_with_fallback(
            config=provider_config,
            rate_limiter=rate_limiter,
            gemini_client=gemini_client,
            prompt_parts=grader_parts,
        )
        providers_used["grading"] = grading_provider
        await _log(f"Corrección finalizada con {grading_provider} (Nota: {correccion.nota_final:.2f}/10).")
        return correccion, providers_used
    finally:
        if gemini_client is not None:
            for ref in uploaded_refs:
                try:
                    await asyncio.to_thread(gemini_client.files.delete, name=ref.name)
                except Exception:
                    pass
