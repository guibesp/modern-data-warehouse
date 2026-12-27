FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir ".[sources]" "fastapi==0.169.0" "uvicorn==0.58.0" "psycopg[binary]==3.3.11"

RUN useradd --uid 50000 --create-home app
USER app
CMD ["uvicorn", "source_simulator.api:app", "--host", "0.0.0.0", "--port", "8000"]
