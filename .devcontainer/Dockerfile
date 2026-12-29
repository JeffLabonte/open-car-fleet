FROM mcr.microsoft.com/devcontainers/python:1-3.13-bookworm

ENV POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /tmp/project
COPY pyproject.toml poetry.lock ./

RUN pip install --no-cache-dir poetry==2.5.1 \
    && poetry install --no-root --with test \
    && rm -rf /root/.cache/pip /root/.cache/pypoetry

WORKDIR /workspace

USER vscode
