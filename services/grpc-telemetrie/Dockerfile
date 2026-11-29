# Service gRPC de télémétrie (+ capteur virtuel, même image). Contexte de build : racine du projet.
FROM python:3.10-slim
WORKDIR /app

COPY services/grpc-telemetrie/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Le contrat et le script de génération, puis le code du service
COPY proto ./proto
COPY scripts ./scripts
COPY services/grpc-telemetrie/app ./app
COPY services/grpc-telemetrie/capteur_virtuel.py .
RUN python scripts/generer_grpc.py app/generated

RUN useradd --create-home appuser
USER appuser

EXPOSE 50051
CMD ["python", "-m", "app.server"]
