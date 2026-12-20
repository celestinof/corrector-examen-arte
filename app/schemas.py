from typing import Literal
from pydantic import BaseModel, Field


class DesglosePregunta(BaseModel):
    pregunta: str = Field(..., description="Identificador de la pregunta (ej. Pregunta 1 - Obra A)")
    transcripcion: str = Field(..., description="Transcripción literal del manuscrito del alumno")
    puntuacion_obtenida: float = Field(..., ge=0.0, description="Puntuación obtenida en la pregunta")
    puntuacion_maxima: float = Field(..., ge=0.0, description="Puntuación máxima según la rúbrica")
    aciertos: list[str] = Field(default_factory=list, description="Aspectos correctos identificados")
    errores_u_omisiones: list[str] = Field(
        default_factory=list, description="Errores conceptuales, anacronismos u omisiones respecto a la rúbrica"
    )
    comentario_corrector: str = Field(..., description="Justificación constructiva de la puntuación")


class FilaRubrica(BaseModel):
    exercicio: str = Field(..., description="Ejercicio al que pertenece (ej. EXERCICIO 1, EXERCICIO 2, EXERCICIO 3)")
    apartado: str = Field(..., description="Apartado exacto de la rúbrica (ej. Concepto 1 · Identificación, Tratamento formal e estilístico)")
    puntuacion_obtenida: float = Field(..., ge=0.0, description="Nota obtenida en este apartado")
    puntuacion_maxima: float = Field(..., ge=0.0, description="Nota máxima de este apartado según la rúbrica")
    motivo_breve: str = Field(..., description="Motivo breve y claro (1-2 frases) que justifica la nota asignada en este apartado")


class CorreccionExamen(BaseModel):
    alumno_id: str = Field(..., description="Identificador del alumno extraído del examen o nombre de archivo")
    idioma_detectado: Literal["gl", "es"] = Field(..., description="Idioma principal del examen: gl (galego) o es (castellano)")
    mezcla_idiomas: bool = Field(
        default=False,
        description="True si el alumno mezcla gallego y castellano en el mismo examen",
    )
    sumatorio_bruto: float = Field(
        default=0.0,
        ge=0.0,
        le=10.0,
        description="Suma de las puntuaciones de todos los apartados antes de restar la penalización por ortografía",
    )
    nota_final: float = Field(..., ge=0.0, le=10.0, description="Nota final del examen sobre 10 tras aplicar penalizaciones")
    faltas_ortografia: list[str] = Field(
        default_factory=list,
        description="Lista detallada de cada falta de ortografía detectada según la normativa del idioma del examen (gl o es), indicando la forma errónea y la correcta",
    )
    penalizacion_ortografia: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Descuento aplicado por ortografía (0.1 por falta, máximo 1.0 punto)",
    )
    hoja_rubrica: list[FilaRubrica] = Field(
        default_factory=list,
        description="Hoja de rúbrica completa rellena apartado por apartado con su nota y motivo breve",
    )
    desglose_preguntas: list[DesglosePregunta] = Field(default_factory=list)
    observaciones_generales: str = Field(..., description="Informe global del examen: errores de contenido, ortografía y valoración")
