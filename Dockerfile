# One image, two processes: the user API (8080) and the caller API (8081). See deploy/compose.yaml.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY identity_service ./identity_service
COPY apps.yaml .
RUN useradd --uid 10001 --no-create-home identity && mkdir /data && chown identity /data
USER identity
EXPOSE 8080 8081
CMD ["uvicorn", "--factory", "identity_service.main:user_app", "--host", "0.0.0.0", "--port", "8080"]
