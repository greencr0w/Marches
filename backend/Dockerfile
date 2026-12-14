FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml .
COPY app ./app
RUN pip install --no-cache-dir .
COPY alembic.ini .
COPY migrations ./migrations
RUN useradd --system --uid 10001 marches && mkdir -p /app/storage && chown marches /app/storage
USER marches
EXPOSE 8000
# The production compose file overrides this per service (api / worker / beat / migrate).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
