FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY web_app.py ./
COPY .streamlit/ ./.streamlit/
COPY tests/ ./tests/

# data 目录用于 SQLite（项目/章节/记忆），运行时由 volume 挂载覆盖
RUN mkdir -p /app/data

EXPOSE 8080 8501

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
