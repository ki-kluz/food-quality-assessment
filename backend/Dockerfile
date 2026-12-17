# Контекст сборки — корень репозитория (см. docker-compose.yml): нужны и backend/, и frontend/.
FROM python:3.11-slim
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements.txt
COPY backend/ .
COPY db/ db/
COPY frontend/ static/
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
