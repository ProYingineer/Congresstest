FROM python:3.12-slim
WORKDIR /app
# repo layout expected by tcm.config.REPO_ROOT: /app/{db,pipelines,web}
COPY pipelines/ /app/pipelines/
COPY db/ /app/db/
RUN pip install --no-cache-dir -e /app/pipelines
WORKDIR /app/pipelines
ENTRYPOINT ["tcm"]
