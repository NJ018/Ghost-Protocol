# AI service. Build from the repository root: docker build -f ai_service/Dockerfile .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY ai_service/requirements.txt ai_service/requirements.txt
RUN pip install -r ai_service/requirements.txt

COPY insurance_core insurance_core
RUN pip install -e insurance_core

COPY ai_service ai_service
WORKDIR /app/ai_service

EXPOSE 8001
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
