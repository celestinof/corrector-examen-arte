# Corrector PAU Historia da Arte (CIUG - Galicia)

Aplicación web (FastAPI + HTML/JS) para corregir exámenes manuscritos en PDF mediante una **arquitectura multi-agente** con visión multimodal nativa y respaldo automático entre proveedores (**Gemini → Groq → OpenRouter**).

## Características principales

- **Pipeline de 3 agentes (`app/gemini_pipeline.py`):**
  1. `agent_ocr_vision`: Transcripción fiel del manuscrito en gallego (`gl`) o castellano (`es`) sin corregir faltas automáticamente, señalando `[ILEGIBLE]`, tachones y anotaciones al margen.
  2. `agent_art_historian`: Análisis curricular contrastado con la rúbrica oficial y la materia de referencia seleccionada.
  3. `agent_grader_ciug`: Calificación estructurada en JSON (`app/schemas.py`) con desglose por pregunta, **hoja de rúbrica rellena apartado por apartado** (con motivo breve de cada nota), detección de errores de contenido, listado de faltas de ortografía y control de mezcla de idiomas.
- **Fallback automático multi-proveedor:**
  - Si Gemini falla por demanda/cuota (`429`, `503`, etc.), salta automáticamente a `gemini-3.5-flash-lite`, **Groq** (`meta-llama/llama-4-maverick-17b-128e-instruct` para visión renderizando el PDF con `pymupdf` y `openai/gpt-oss-120b` para texto/JSON) y **OpenRouter** (`nvidia/nemotron-3-ultra-550b-a55b:free`).
- **Cola por lotes (`app/batch_queue.py` + `app/rate_limiter.py`):** Procesa múltiples exámenes PDF respetando el límite de 15 RPM de la capa gratuita.
- **Organización estandarizada por disciplina (`app/knowledge_loader.py`):**
  - `rubricas/` (`pintura/`, `arquitectura/`, `escultura/`) y `plantilla_correccion/`.
  - `materia/` (`pintura/`, `arquitectura/`, `escultura/`) y `soluciones/`.
  - Acepta archivos `.md`, `.txt` y `.pdf`.
- **Interfaz web (`static/`):** Selector de disciplina, rúbrica y materia de referencia, progreso por fases en vivo, tabla de rúbrica rellena imprimible/exportable a PDF, y exportación de lotes a **JSON** y **CSV**.

## Estructura del proyecto

```text
├── app/
│   ├── main.py              # API REST FastAPI y servicio de archivos estáticos
│   ├── gemini_pipeline.py   # Orquestación multi-agente y fallback entre proveedores
│   ├── batch_queue.py       # Cola asíncrona de procesamiento por lotes
│   ├── rate_limiter.py      # Limitador de ventana deslizante (15 RPM)
│   ├── knowledge_loader.py  # Carga de rúbricas y materia (.md, .txt, .pdf)
│   └── schemas.py           # Esquemas Pydantic de salida JSON
├── static/                  # Frontend HTML, CSS y JS
├── rubricas/                # Rúbricas organizadas en pintura/, arquitectura/, escultura/
├── materia/                 # Apuntes/temas organizados en pintura/, arquitectura/, escultura/
├── plantilla_correccion/    # Rúbrica base actual
├── soluciones/              # Guías de solución actuales
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Instalación y arranque en local

1. **Crear entorno virtual e instalar dependencias:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configurar variables de entorno:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edita `.env` y añade tus claves (`GEMINI_API_KEY` y, opcionalmente, `GROQ_API_KEY` y `OPENROUTER_API_KEY` para respaldo automático).

3. **Iniciar el servidor:**
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --port 8099 --reload
   ```

4. **Abrir en el navegador:** `http://127.0.0.1:8099`

## Despliegue en Docker y Portainer

1. **Preparar carpetas de datos en el servidor Linux:**
   ```bash
   mkdir -p /mnt/datos/apps/corrector-uxia/{rubricas/{pintura,arquitectura,escultura},materia/{pintura,arquitectura,escultura},modelos_examen/{pintura,arquitectura,escultura},plantilla_correccion,soluciones}
   ```
   *(Si vas a usar la herramienta web de subida de modelos/criterios con IA, asegúrate de que la carpeta `/mnt/datos/apps/corrector-uxia/` tenga permisos de escritura para el contenedor).*

2. **En Portainer (`Stacks -> Add stack`):**
   - Selecciona **Repository** (`https://github.com/celestinof/corrector-examen-arte`) o pega el contenido de `docker-compose.yml`.
   - En **Environment variables** de Portainer (o cargando tu `.env`), añade tus claves y el acceso web:
     - `APP_USER` (usuario de acceso a la web)
     - `APP_PASSWORD` (contraseña de acceso a la web)
     - `GEMINI_API_KEY`
     - `GROQ_API_KEY`
     - `OPENROUTER_API_KEY`
   - Los volúmenes se montan desde `/mnt/datos/apps/corrector-uxia/` (`rubricas`, `materia`, `plantilla_correccion` y `soluciones`) para añadir o editar rúbricas y apuntes sin reconstruir la imagen.
   - Acceso web: `http://<IP_DEL_SERVIDOR>:10008`
