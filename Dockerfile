FROM node:22-bookworm-slim AS frontend
ARG OMR_ACADEMIC_CONNECTION=relay
ENV OMR_ACADEMIC_CONNECTION=$OMR_ACADEMIC_CONNECTION
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
COPY release.json /build/release.json
COPY CHANGELOG.md /build/CHANGELOG.md
COPY docs/Release-*.md /build/docs/
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMR_HOSTING=true OMR_STORAGE_ROOT=/data
RUN apt-get update && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd --uid 10001 --create-home omr
COPY backend/app /app/backend/app
COPY scripts/configure_data.py /app/scripts/configure_data.py
COPY hosting /app/hosting
COPY release.json /app/release.json
COPY --from=frontend /build/frontend/dist /app/frontend/dist
RUN chown -R 10001:10001 /app
USER 10001:10001
EXPOSE 8000
CMD ["python", "hosting/start.py"]
