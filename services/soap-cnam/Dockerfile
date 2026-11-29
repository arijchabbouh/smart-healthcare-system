# Service SOAP (Spyne, servi par waitress). Contexte de build : racine du projet.
FROM python:3.10-slim
WORKDIR /app

COPY services/soap-cnam/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY services/soap-cnam/app ./app

RUN useradd --create-home appuser
USER appuser

EXPOSE 8002
CMD ["python", "-m", "app.main"]
