# Especificación de Habilidades Técnicas (Skills)

Este archivo detalla las capacidades técnicas que debe implementar la aplicación web y las instrucciones (prompts/herramientas) que ejecutará la API gratuita de Gemini para automatizar la corrección sin costes de infraestructura.

## 1. Procesamiento Nativo de PDFs (`skill_pdf_multimodal_ingestion`)
* **Descripción:** Capacidad de enviar archivos PDF directamente a la API de Gemini sin necesidad de herramientas OCR de terceros (como Tesseract o Textract).
* **Implementación Web:**
  * El usuario sube dos tipos de PDF en la web: `criterios_ciug.pdf` y `examen_alumno.pdf`.
  * Se utiliza la File API de Gemini (incluida en el *Free Tier*) o codificación Base64 (para archivos < 20MB) para pasar los documentos al contexto del modelo.
* **Restricciones Capa Gratuita:** Respetar el límite de peticiones por minuto (RPM) de la capa gratuita (ej. 15 RPM en Gemini Flash) implementando una cola sencilla en el frontend/backend si se suben varios exámenes en lote.

## 2. Reconocimiento de Escritura Manuscrita (`skill_handwriting_recognition`)
* **Descripción:** Extracción precisa de texto escrito a mano en condiciones variables de caligrafía y escaneo.
* **Directrices de ejecución:**
  * Mantener el idioma original utilizado por el alumno (Galego o Castelán).
  * No corregir automáticamente las faltas de ortografía durante la fase de transcripción para que el Agente Evaluador pueda valorarlas si es necesario.
  * Asociar cada bloque de texto extraído al número de pregunta correspondiente del modelo PAU.

## 3. Evaluación Basada en Rúbrica Dinámica (`skill_rubric_alignment`)
* **Descripción:** Capacidad de adaptar la corrección estrictamente al documento de criterios proporcionado por el usuario para esa convocatoria específica (PAU 2027).
* **Directrices de ejecución:**
  * Extraer los pesos de cada pregunta del PDF de criterios de la CIUG.
  * Evaluar por separado:
    1. *Catalogación/Identificación* (Obra, autor, estilo, cronología).
    2. *Análisis formal y técnico* (Materiales, composición, luz, color, perspectiva, elementos arquitectónicos).
    3. *Contexto histórico e interpretación iconográfica* (Función, significado, relación con la época).
  * Evitar alucinaciones: si un dato exigido en la rúbrica no está en la transcripción del alumno, puntuar ese sub-apartado con `0`.

## 4. Salida Estructurada para Interfaz Web (`skill_structured_json_output`)
* **Descripción:** Garantizar que la respuesta de la IA sea consumible directamente por el código de la web (HTML/JS/React) para pintar las notas y comentarios.
* **Esquema de salida obligatorio (`response_mime_type: "application/json"`):**
  ```json
  {
    "alumno_id": "string (extraído si es visible o nombre de archivo)",
    "idioma_detectado": "gl | es",
    "nota_final": 0.0,
    "desglose_preguntas": [
      {
        "pregunta": "string (ej. Pregunta 1 - Obra A)",
        "transcripcion": "string",
        "puntuacion_obtenida": 0.0,
        "puntuacion_maxima": 0.0,
        "aciertos": ["string"],
        "errores_u_omisiones": ["string"],
        "comentario_corrector": "string"
      }
    ],
    "observaciones_generales": "string"
  }
  ```