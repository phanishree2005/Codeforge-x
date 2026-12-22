FROM python:3.13-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock .python-version ./
COPY src ./src

RUN uv sync --frozen --no-dev

ENV LITELLM_LOCAL_MODEL_COST_MAP=True
EXPOSE 8000

CMD ["uv", "run", "uvicorn", "codeforge.api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
