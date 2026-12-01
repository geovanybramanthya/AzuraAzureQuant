FROM python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_CONCURRENT_INSTALLS=2

# Minimal runtime OS dependencies (build-essential & ta-lib C compile removed: TA-Lib 0.8.2 wheel bundles libta-lib)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/*

# Setup working directory
WORKDIR /app

# Install uv for rapid deterministic Python dependency resolution
RUN pip install --no-cache-dir uv

# Install explicitly pinned Freqtrade 2026.10 CI-tested matrix + CCXT 4.5.94 + companion service dependencies
RUN uv pip install --system --no-cache \
    "ta-lib==0.8.2" \
    "freqtrade==2026.10" \
    "ccxt==4.5.94" \
    "pandas==3.0.6" \
    "numpy==2.5.4" \
    "SQLAlchemy==2.1.5" \
    "aiohttp==3.14.5" \
    "fastapi==0.146.0" \
    "pydantic==2.14.1" \
    "uvicorn==0.54.0" \
    "psutil==7.2.2" \
    "requests==2.34.2" \
    "feedparser==6.0.14" \
    "vaderSentiment==3.3.2" \
    "scrapling==0.4.15" \
    "python-telegram-bot==22.8"

# Default test entrypoint
CMD ["freqtrade", "--version"]
