# Single container: builds the React app, serves it and the API from FastAPI. (Not built in the authoring environment: Docker unavailable.)
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /srv
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/fieldpilot_agent ./fieldpilot_agent
COPY --from=web /web/dist /srv/frontend_dist
ENV FRONTEND_DIST=/srv/frontend_dist
RUN useradd -m app && chown -R app /srv
USER app
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}
