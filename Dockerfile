FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml requirements.txt ./
COPY app ./app
COPY config ./config
COPY mock_services ./mock_services
COPY mock_sydle ./mock_sydle
COPY application.json ./

RUN python -m pip install --no-cache-dir .
