FROM python:3.12-slim AS wheel-builder

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY config ./config
COPY mock_services ./mock_services
COPY mock_sydle ./mock_sydle
COPY application.json ./

RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Atualiza pacotes do sistema (Debian) para reduzir CVEs
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=wheel-builder /wheels /wheels
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheels onboarding-kyc \
    && rm -rf /wheels

COPY --from=wheel-builder /app/config ./config
COPY --from=wheel-builder /app/application.json ./

FROM runtime AS web

CMD ["python", "-m", "uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8002"]

FROM runtime AS mock-sydle

CMD ["python", "-m", "uvicorn", "mock_sydle.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS mock-services

CMD ["python", "-m", "uvicorn", "mock_services.main:app", "--host", "0.0.0.0", "--port", "8001"]

FROM runtime AS cli

ENTRYPOINT ["python", "-m", "app.cli"]
