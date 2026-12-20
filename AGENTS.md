# Arquitectura Multi-Agente: Corrector PAU Historia da Arte (CIUG - Galicia)

Este documento define los roles, responsabilidades y flujos de trabajo de los agentes encargados de corregir los exámenes manuscritos en formato PDF de la materia de **Historia da Arte** (2º de Bacharelato) según los criterios de la **CIUG (Comisión Interuniversitaria de Galicia)** para la **PAU**.

## Stack Tecnológico y Modelo de IA
* **Entorno:** Aplicación Web (Frontend + Backend ligero sin suscripciones).
* **Modelo de IA:** **Gemini API (Capa Gratuita)** - Recomendado: `gemini-1.5-flash` o `gemini-2.5-flash` (capacidad multimodal nativa para leer PDFs e imágenes manuscritas directamente sin OCR externo).
* **Entrada de datos:** Archivos `.pdf` (Exámenes escaneados de alumnos + Criterios de corrección oficiales de la CIUG).

---

## 1. Agente Extractor y Transcriptor (`agent_ocr_vision`)
* **Rol:** Especialista en paleografía moderna, lectura de manuscritos y estructuración de documentos.
* **Input:** Archivo PDF del examen manuscrito del alumno.
* **Responsabilidades:**
  * Procesar las páginas del PDF directamente mediante la visión multimodal de Gemini.
  * Transcribir fielmente el texto manuscrito en gallego o castellano, respetando la ortografía original del alumno.
  * Identificar y estructurar las respuestas según las preguntas o bloques del examen PAU (ej. análisis de obra, desarrollo de tema, definiciones).
  * Señalar partes ilegibles con la etiqueta `[ILEGIBLE]` y detectar tachones o anotaciones al margen.

## 2. Agente Analista Curricular CIUG (`agent_art_historian`)
* **Rol:** Catedrático de Historia del Arte experto en el currículo de 2º de Bachillerato de Galicia y las directrices de la CIUG.
* **Input:** Transcripción estructurada + PDF con las orientaciones y criterios de corrección de la CIUG.
* **Responsabilidades:**
  * Contrastar la respuesta del alumno con los estándares de aprendizaje evaluables de la CIUG.
  * Verificar la precisión de datos clave: **identificación de la obra, autor, cronología, estilo artístico, localización, contexto histórico-cultural y análisis formal/iconográfico**.
  * Evaluar el uso adecuado del vocabulario específico de la Historia del Arte.
  * Detectar anacronismos, errores conceptuales graves o divagaciones fuera de tema.

## 3. Agente Evaluador y Generador de Feedback (`agent_grader_ciug`)
* **Rol:** Corrector oficial de tribunal PAU.
* **Input:** Informe del Agente Analista + Rúbrica de puntuación específica del examen.
* **Responsabilidades:**
  * Asignar una puntuación numérica desglosada por cada pregunta y apartado según el baremo oficial (hasta 10 puntos).
  * Aplicar penalizaciones si las hubiera según los criterios de la CIUG (ej. falta de coherencia, errores ortográficos graves si aplica la rúbrica).
  * Redactar un informe de retroalimentación constructivo para el docente/alumno justificando la nota obtenida (puntos fuertes y carencias).
  * Generar la salida en formato JSON estructurado para su visualización en la interfaz web.