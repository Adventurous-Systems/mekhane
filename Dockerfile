# syntax=docker/dockerfile:1
# mekhane in one image: the editor is built with Node, then served by the service on port 8000.
# ffmpeg is included so the service can convert browser recordings (WebM) to MP4 and GIF.
# Licences: the engine is Apache-2.0; the editor and service are AGPL-3.0-or-later; see NOTICE,
# which also covers the third-party packages this image contains.

FROM node:22-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.11-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.11.32 \
    && useradd --create-home --uid 10001 mekhane
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE COMMERCIAL.md ./
COPY src ./src
COPY service ./service
COPY examples ./examples
RUN cd service && uv sync --frozen --no-dev --no-editable
COPY --from=web /src/web/dist ./web/dist
ENV PATH="/app/service/.venv/bin:$PATH" \
    MEKHANE_HOST=0.0.0.0 \
    MEKHANE_PORT=8000 \
    MEKHANE_EXAMPLES=/app/examples \
    MEKHANE_WEB_DIST=/app/web/dist
USER mekhane
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
CMD ["mekhane-service"]
