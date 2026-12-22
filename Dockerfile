FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

RUN mkdir -p /app/rubricas/pintura /app/rubricas/arquitectura /app/rubricas/escultura \
    /app/materia/pintura /app/materia/arquitectura /app/materia/escultura \
    /app/modelos_examen/pintura /app/modelos_examen/arquitectura /app/modelos_examen/escultura \
    /app/plantilla_correccion /app/soluciones /app/data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
