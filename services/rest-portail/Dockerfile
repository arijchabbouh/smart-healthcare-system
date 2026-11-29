# Service REST (FastAPI). Contexte de build : racine du projet.
FROM python:3.10-slim
WORKDIR /app

# 1) Dépendances d'abord : cette couche reste en cache tant que requirements.txt ne change pas
COPY services/rest-portail/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2) Puis le code
COPY services/rest-portail/app ./app

# Utilisateur sans privilèges (bonne pratique de sécurité)
RUN useradd --create-home appuser
USER appuser

EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
