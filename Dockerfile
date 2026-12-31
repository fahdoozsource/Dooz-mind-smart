FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DOOZ_HOST=0.0.0.0 \
    DOOZ_PORT=8080 \
    DOOZ_DATA_DIR=/app/data

WORKDIR /app

# Copy every runtime module web_app imports (single-line COPYs keep the layer cache friendly).
COPY *.py ./
COPY system_directive.txt requirements.txt ./
COPY tools ./tools
COPY zimil ./zimil
COPY ui ./ui
COPY scripts ./scripts

RUN mkdir -p /app/data && useradd -m -u 10001 dooz && chown -R dooz:dooz /app
USER dooz

EXPOSE 8080

CMD ["python3", "web_app.py"]
