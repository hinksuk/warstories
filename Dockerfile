# syntax=docker/dockerfile:1
# One image for the web app and the data scripts.
#
# Layers are ordered from least to most often changed, so editing code or YAML only
# redoes the last few cheap COPY steps. pip and npm only rerun when requirements*.txt
# or the Leaflet version change.
#
# Targets:
#   (default)  the production image
#   dev        same Python deps plus pytest; code is bind-mounted by docker-compose.dev.yml

FROM node:22-alpine AS vendor
WORKDIR /v
RUN --mount=type=cache,target=/root/.npm \
    npm install --no-audit --no-fund leaflet@1.9.4

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --create-home app && mkdir -p /app/data/images && chown app /app/data/images
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt
COPY --from=vendor /v/node_modules/leaflet/dist ./vendor/leaflet
EXPOSE 8000

FROM base AS dev
COPY requirements-dev.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements-dev.txt
USER app
CMD ["uvicorn", "warstories.web:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS prod
COPY data/schema.sql ./data/schema.sql
COPY data/seed ./data/seed
COPY static ./static
COPY warstories ./warstories
USER app
CMD ["uvicorn", "warstories.web:app", "--host", "0.0.0.0", "--port", "8000"]
