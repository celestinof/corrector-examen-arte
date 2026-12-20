import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    get_current_user,
    is_auth_enabled,
    require_auth,
    verify_credentials,
)
from app.batch_queue import BatchQueueManager
from app.gemini_pipeline import (
    CorrectionOptions,
    ProviderConfig,
    analyze_uploaded_resource_with_ai,
)
from app.knowledge_loader import (
    VALID_EXTENSIONS,
    list_exam_model_docs,
    list_material_docs,
    list_rubric_docs,
    load_rubric_templates,
    load_solution_guides,
    save_uploaded_resource,
)

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
RPM_LIMIT = int(os.getenv("GEMINI_RPM_LIMIT", "15"))

batch_manager = BatchQueueManager(rpm_limit=RPM_LIMIT)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    batch_manager.start()
    yield
    await batch_manager.stop()


app = FastAPI(
    title="Corrector PAU Historia da Arte (CIUG - Galicia)",
    description="Corrección automática de exámenes manuscritos en PDF con arquitectura multi-agente y Gemini API.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index(request: Request):
    if is_auth_enabled() and not get_current_user(request):
        return RedirectResponse(url="/login", status_code=302)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login")
async def login_page(request: Request):
    if not is_auth_enabled() or get_current_user(request):
        return RedirectResponse(url="/", status_code=302)
    return FileResponse(STATIC_DIR / "login.html")


@app.post("/api/auth/login")
async def login_api(
    username: str = Form(...),
    password: str = Form(...),
) -> JSONResponse:
    if not is_auth_enabled():
        return JSONResponse({"status": "ok", "auth_required": False})
    if not verify_credentials(username, password):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos.")

    token = create_session_token(username.strip())
    resp = JSONResponse({"status": "ok", "user": username.strip()})
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_SECONDS,
        path="/",
    )
    return resp


@app.post("/api/auth/logout")
async def logout_api() -> JSONResponse:
    resp = JSONResponse({"status": "ok"})
    resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return resp


@app.get("/api/health")
async def health(request: Request) -> dict[str, object]:
    auth_req = is_auth_enabled()
    user = get_current_user(request)
    if auth_req and not user:
        return {"status": "ok", "auth_required": True, "authenticated": False}

    guides = load_solution_guides()
    rubrics = load_rubric_templates()
    return {
        "status": "ok",
        "auth_required": auth_req,
        "authenticated": True,
        "user": user,
        "default_model": DEFAULT_MODEL,
        "rpm_limit": RPM_LIMIT,
        "has_env_api_key": bool(os.getenv("GEMINI_API_KEY")),
        "providers_configured": {
            "gemini": bool(os.getenv("GEMINI_API_KEY")),
            "groq": bool(os.getenv("GROQ_API_KEY")),
            "openrouter": bool(os.getenv("OPENROUTER_API_KEY")),
        },
        "solutions_loaded": [name for name, _ in guides],
        "rubrics_loaded": [name for name, _ in rubrics],
    }


@app.get("/api/resources")
async def resources(_user: str = Depends(require_auth)) -> dict[str, object]:
    """Lista las rúbricas, materias y modelos de examen disponibles por categoría."""
    return {
        "categories": ["pintura", "arquitectura", "escultura", "general"],
        "rubrics": [doc.to_dict() for doc in list_rubric_docs()],
        "materials": [doc.to_dict() for doc in list_material_docs()],
        "exam_models": [doc.to_dict() for doc in list_exam_model_docs()],
    }


def _build_provider_config(selected_model: str = "", api_key_override: str = "") -> ProviderConfig:
    return ProviderConfig(
        gemini_api_key=api_key_override.strip() or os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=selected_model.strip() or DEFAULT_MODEL,
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip(),
        groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
        groq_vision_model=os.getenv("GROQ_VISION_MODEL", "meta-llama/llama-4-maverick-17b-128e-instruct").strip(),
        groq_text_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        openrouter_model=os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free").strip(),
    )


@app.post("/api/resources/upload")
async def upload_resources(
    files: list[UploadFile] = File(..., description="Archivos de modelos de examen, rúbricas o materia (.pdf, .docx, .md, .txt)"),
    target_type: str = Form("auto"),
    disciplina: str = Form("auto"),
    generar_markdown: bool = Form(True),
    model: str = Form(DEFAULT_MODEL),
    api_key: str = Form(""),
    _user: str = Depends(require_auth),
) -> dict[str, object]:
    if not files:
        raise HTTPException(status_code=400, detail="Debes seleccionar al menos un archivo.")

    provider_config = _build_provider_config(model, api_key)
    needs_ai = generar_markdown or target_type == "auto" or disciplina == "auto"
    if needs_ai and not (
        provider_config.gemini_api_key or provider_config.groq_api_key or provider_config.openrouter_api_key
    ):
        raise HTTPException(
            status_code=400,
            detail="Falta al menos una clave de IA (GEMINI_API_KEY, GROQ_API_KEY u OPENROUTER_API_KEY) para clasificar o generar guías.",
        )

    saved_items: list[dict[str, object]] = []
    for upload in files:
        raw_name = upload.filename or "documento.txt"
        ext = Path(raw_name).suffix.lower()
        if ext not in VALID_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Extensión no soportada en '{raw_name}'. Usa .pdf, .docx, .md o .txt.",
            )
        content = await upload.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"El archivo '{raw_name}' está vacío.")

        resolved_type = target_type
        resolved_cat = disciplina
        generated_doc = None

        if needs_ai:
            ai_res = await analyze_uploaded_resource_with_ai(
                provider_config=provider_config,
                rate_limiter=batch_manager.rate_limiter,
                filename=raw_name,
                file_bytes=content,
                requested_type=target_type,
                requested_disciplina=disciplina,
                generar_markdown=generar_markdown,
            )
            if target_type == "auto":
                resolved_type = ai_res.tipo_detectado
            if disciplina == "auto":
                resolved_cat = ai_res.disciplina_detectada

            stored = save_uploaded_resource(raw_name, content, resolved_type, resolved_cat)
            if generar_markdown and ext != ".md" and ai_res.resumen_markdown.strip():
                md_name = f"{Path(raw_name).stem}_ia.md"
                md_target = "rubrica" if resolved_type == "rubrica" else "materia"
                generated_doc = save_uploaded_resource(
                    md_name,
                    ai_res.resumen_markdown.encode("utf-8"),
                    md_target,
                    resolved_cat,
                )
        else:
            stored = save_uploaded_resource(raw_name, content, resolved_type, resolved_cat)

        saved_items.append({
            "saved": stored.to_dict(),
            "generated_markdown": generated_doc.to_dict() if generated_doc else None,
        })

    return {"uploaded": saved_items}


def _parse_id_list(raw: str) -> list[str] | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith("["):
        parsed = json.loads(cleaned)
        return [str(x) for x in parsed if str(x).strip()] or None
    return [part.strip() for part in cleaned.split(",") if part.strip()] or None


def _validate_pdf_upload(upload: UploadFile, content: bytes) -> None:
    filename = (upload.filename or "").lower()
    if not filename.endswith(".pdf") and upload.content_type != "application/pdf":
        raise HTTPException(
            status_code=400,
            detail=f"El archivo '{upload.filename}' no parece ser un PDF válido.",
        )
    if not content:
        raise HTTPException(
            status_code=400,
            detail=f"El archivo '{upload.filename}' está vacío.",
        )


@app.post("/api/batches", status_code=202)
async def create_batch(
    examenes_pdf: list[UploadFile] = File(..., description="Uno o más PDFs de exámenes manuscritos"),
    model: str = Form(DEFAULT_MODEL),
    api_key: str = Form(""),
    disciplina: str = Form("todas"),
    rubric_ids: str = Form(""),
    material_ids: str = Form(""),
    penalizar_ortografia: bool = Form(True),
    prohibir_mezcla_idiomas: bool = Form(True),
    _user: str = Depends(require_auth),
) -> dict[str, object]:
    resolved_gemini_key = api_key.strip() or os.getenv("GEMINI_API_KEY", "").strip()
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()

    if not (resolved_gemini_key or groq_key):
        raise HTTPException(
            status_code=400,
            detail="Falta clave de visión (GEMINI_API_KEY o GROQ_API_KEY en .env, o clave Gemini en la interfaz).",
        )

    if not examenes_pdf:
        raise HTTPException(status_code=400, detail="Debes subir al menos un examen en PDF.")

    selected_rubric_ids = _parse_id_list(rubric_ids)
    selected_material_ids = _parse_id_list(material_ids)

    all_rubrics = list_rubric_docs()
    if not all_rubrics:
        raise HTTPException(
            status_code=400,
            detail="No hay ninguna rúbrica (.md, .txt, .pdf) en rubricas/ ni en plantilla_correccion/.",
        )

    if selected_rubric_ids:
        id_set = set(selected_rubric_ids)
        active_rubrics = [r for r in all_rubrics if r.id in id_set]
    elif disciplina.lower() in {"pintura", "arquitectura", "escultura"}:
        active_rubrics = [r for r in all_rubrics if r.category in (disciplina.lower(), "general")] or all_rubrics
    else:
        active_rubrics = all_rubrics

    criterios_filename = ", ".join(r.name for r in active_rubrics)

    examenes_data: list[tuple[str, bytes]] = []
    for exam_file in examenes_pdf:
        exam_bytes = await exam_file.read()
        _validate_pdf_upload(exam_file, exam_bytes)
        examenes_data.append((exam_file.filename or "examen.pdf", exam_bytes))

    selected_model = model.strip() or DEFAULT_MODEL
    provider_config = ProviderConfig(
        gemini_api_key=resolved_gemini_key,
        gemini_model=selected_model,
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip(),
        groq_api_key=groq_key,
        groq_vision_model=os.getenv("GROQ_VISION_MODEL", "meta-llama/llama-4-maverick-17b-128e-instruct").strip(),
        groq_text_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        openrouter_api_key=openrouter_key,
        openrouter_model=os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free").strip(),
    )
    correction_options = CorrectionOptions(
        disciplina=disciplina.strip().lower() or "todas",
        rubric_ids=selected_rubric_ids,
        material_ids=selected_material_ids,
        penalizar_ortografia=penalizar_ortografia,
        prohibir_mezcla_idiomas=prohibir_mezcla_idiomas,
    )

    batch = batch_manager.create_batch(
        criterios_filename=criterios_filename,
        examenes=examenes_data,
        model=selected_model,
        provider_config=provider_config,
        correction_options=correction_options,
    )
    return batch.to_dict()


@app.get("/api/batches/{batch_id}")
async def get_batch(batch_id: str, _user: str = Depends(require_auth)) -> dict[str, object]:
    batch = batch_manager.get_batch(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Lote no encontrado.")
    return batch.to_dict()
