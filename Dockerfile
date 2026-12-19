# EntityGuard - Docker Image
FROM python:3.14-slim

# TORCH_VARIANT=default -> torch aus PyPI (CUDA-Wheels auf amd64)
# TORCH_VARIANT=cpu     -> torch CPU-only (deutlich kleineres Image)
# TORCH_VARIANT=rocm    -> torch ROCm-Wheels für AMD-GPUs (nur linux/amd64)
ARG TORCH_VARIANT=default

# Arbeitsverzeichnis
WORKDIR /app

# Umgebungsvariablen
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_NO_CACHE=1 \
    PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/app/data/hf

# System-Abhängigkeiten für Presidio & spaCy
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    tesseract-ocr \
    tesseract-ocr-deu \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# uv installieren (gepinnt)
COPY --from=ghcr.io/astral-sh/uv:0.8.11 /uv /uvx /bin/

# Python-Abhängigkeiten installieren (nur Produktionsabhängigkeiten)
COPY pyproject.toml uv.lock ./
# ROCm: Das +rocm-Wheel deklariert seine ROCm-Bibliotheken als pip-Abhängigkeit
# rocm[libraries,device-all] (+ triton-rocm). device-all bringt Kernels für jede GPU
# (sehr groß), deshalb torch --no-deps und rocm separat mit den GPU-Familien gfx11xx
# und neuer (RDNA3/3.5/4: gfx1100-1103, gfx1150-1153, gfx1200/1201, gfx1250).
# uv bevorzugt --extra-index-url vor --index-url: der ROCm-Index muss der Extra-Index
# sein, sonst gewinnt das gleich versionierte CUDA-torch von PyPI. triton-rocm kommt erst
# nach dem Aufräumen, weil es dasselbe Paketverzeichnis `triton/` wie das CUDA-triton nutzt.
# cpu/rocm tauschen torch nach uv sync gegen die Variante aus und räumen die
# CUDA-/Triton-Reste aus dem Lockfile wieder weg (sonst lägen sie im Image).
# RapidOCR auf CUDA/ROCm nutzt torch; dessen .pth-Modelle sind nicht im Wheel und
# landen in site-packages, das zur Laufzeit (uid 10001) nicht beschreibbar ist.
# Deshalb beim Build vorladen (nicht bei TORCH_VARIANT=cpu, dort gibt es kein GPU-torch).
RUN uv sync --frozen --no-dev && \
    if [ "$TORCH_VARIANT" = "cpu" ]; then \
        uv pip install --python /app/.venv/bin/python --reinstall --no-deps torch \
            --index-url https://download.pytorch.org/whl/cpu; \
    elif [ "$TORCH_VARIANT" = "rocm" ]; then \
        uv pip install --python /app/.venv/bin/python --reinstall --no-deps torch \
            --index-url https://pypi.org/simple \
            --extra-index-url https://download.pytorch.org/whl/rocm10.2 && \
        uv pip install --python /app/.venv/bin/python \
            "rocm[libraries,device-gfx1100,device-gfx1101,device-gfx1102,device-gfx1103,device-gfx1150,device-gfx1151,device-gfx1152,device-gfx1153,device-gfx1200,device-gfx1201,device-gfx1250]==10.2.*" \
            --index-url https://pypi.org/simple \
            --extra-index-url https://download.pytorch.org/whl/rocm10.2; \
    fi && \
    if [ "$TORCH_VARIANT" != "default" ]; then \
        uv pip uninstall --python /app/.venv/bin/python \
            $(/app/.venv/bin/python -c "import importlib.metadata as m; print(' '.join(sorted(d.metadata['Name'] for d in m.distributions() if d.metadata['Name'].lower().startswith(('nvidia-', 'triton', 'cuda-')) and d.metadata['Name'].lower()!='triton-rocm')))") \
            2>/dev/null || true; \
    fi && \
    if [ "$TORCH_VARIANT" = "rocm" ]; then \
        uv pip install --python /app/.venv/bin/python "triton-rocm~=3.9.0" \
            --index-url https://pypi.org/simple \
            --extra-index-url https://download.pytorch.org/whl/rocm10.2; \
    fi && \
    if [ "$TORCH_VARIANT" != "cpu" ]; then \
        python -c "from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR; RapidOCR(params={'Det.engine_type': EngineType.TORCH, 'Cls.engine_type': EngineType.TORCH, 'Rec.engine_type': EngineType.TORCH, 'Rec.lang_type': 'de', 'Det.ocr_version': OCRVersion.PPOCRV5, 'Det.model_type': ModelType.SERVER, 'Rec.ocr_version': OCRVersion.PPOCRV6, 'Rec.model_type': ModelType.MEDIUM})"; \
    fi && \
    python -c "import torch; print('torch', torch.__version__)" && \
    python -c "import de_core_news_lg, torch; print('spaCy model loaded:', de_core_news_lg.__name__, '| torch', torch.__version__)"

# Konfiguration und Migrationsskripte kopieren
COPY alembic.ini ./
COPY alembic/ ./alembic/

# Anwendungscode kopieren
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY main.py ./
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# Nicht-root-Benutzer; /app/data (SQLite, HF-Cache) gehört ihm.
# Kein USER hier: der Entrypoint startet als root, korrigiert den Besitzer
# bestehender Volumes und wechselt dann per setpriv auf uid 10001.
RUN chmod +x /usr/local/bin/docker-entrypoint.sh && \
    useradd --system --uid 10001 --home-dir /app entityguard && \
    mkdir -p /app/data && \
    chown -R entityguard:entityguard /app/data

# Port exponieren
EXPOSE 9500

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:9500/health || exit 1

# Migrationen anwenden, dann Anwendung starten
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "main.py"]
