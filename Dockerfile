FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY project_watch ./project_watch
RUN pip install --no-cache-dir -e . cryptography redis
EXPOSE 8000
CMD ["uvicorn", "project_watch.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
