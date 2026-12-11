# One image for the web app and the data scripts.
FROM node:22-alpine AS vendor
WORKDIR /v
RUN npm install --no-audit --no-fund leaflet@1.9.4

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY warstories ./warstories
COPY data/seed ./data/seed
COPY data/schema.sql ./data/schema.sql
COPY static ./static
COPY --from=vendor /v/node_modules/leaflet/dist ./static/vendor/leaflet
RUN useradd --create-home app && mkdir -p /app/data/images && chown app /app/data/images
USER app
EXPOSE 8000
CMD ["uvicorn", "warstories.web:app", "--host", "0.0.0.0", "--port", "8000"]
