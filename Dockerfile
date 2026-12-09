# syntax=docker/dockerfile:1.7

# ---------- builder ----------
FROM python:3.15-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

COPY pyproject.toml README.md ./
COPY src ./src

# O venv nasce com pip/setuptools e o pip 26.3 carrega um setuptools 70.3.0
# vendorizado (CVE-2025-47273). Nada disso é necessário em runtime: removemos.
RUN python -m venv /opt/venv \
    && uv pip install --python /opt/venv/bin/python ".[postgres]" \
    && uv pip uninstall --python /opt/venv/bin/python pip setuptools

# ---------- runtime ----------
FROM python:3.15-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH="/opt/venv/bin:$PATH"

# O python:3.15-slim traz pip/setuptools e um wheel antigo de setuptools no
# ensurepip (70.3.0, com CVE). Nada disso é usado em runtime: removemos tudo.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/python*/ensurepip/_bundled \
    && python -m pip uninstall -y pip setuptools wheel
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

CMD ["uvicorn", "--factory", "pipeline_demo.main:create_app", \
     "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
