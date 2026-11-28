FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libxml2-dev \
    libxslt1-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py sitecustomize.py ./
COPY core/ ./core/
COPY connectors/ ./connectors/
COPY services/ ./services/
COPY pages/ ./pages/
COPY ui/ ./ui/
COPY prompts/ ./prompts/
COPY scripts/ ./scripts/
COPY .streamlit/config.toml ./.streamlit/config.toml

# Fail closed if the build context's legacy exclusions are lost or overridden.
RUN test ! -e /app/scripts/update_post_4529_perfect.py \
    && test ! -e /app/scripts/regenerate_draft_63.py

RUN mkdir -p /app/data /app/logs /app/exports /app/secrets

EXPOSE 8501

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
