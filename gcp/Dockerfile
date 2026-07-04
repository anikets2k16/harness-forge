# HarnessForge — production container.
# Stdlib-only app → tiny image, no dependency churn.
FROM python:3.12-slim

WORKDIR /app
COPY harness/ harness/
COPY agents/ agents/
COPY pipelines/ pipelines/
COPY studio/ studio/
COPY server.py .

# Non-root: the container needs no privileges.
RUN useradd --create-home forge && chown -R forge:forge /app
USER forge

ENV PORT=8787 FORGE_PROVIDER=mock
EXPOSE 8787
CMD ["python3", "server.py"]
