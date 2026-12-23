FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DOOZ_HOST=0.0.0.0 \
    DOOZ_PORT=8080 \
    DOOZ_DATA_DIR=/app/data

WORKDIR /app

COPY config.py router_memory.py web_app.py agent.py system_directive.txt requirements.txt ./
COPY tools ./tools
COPY ui ./ui

RUN mkdir -p /app/data && useradd -m -u 10001 dooz && chown -R dooz:dooz /app
USER dooz

EXPOSE 8080

CMD ["python3", "web_app.py"]
