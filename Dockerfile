FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Paris \
    DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
 && useradd --create-home --uid 1000 bot \
 && mkdir -p /data && chown bot:bot /data

COPY app ./app
COPY config ./config

USER bot
# mode « pour moi seul » vers Notion ; le bot Telegram d'origine : python -m app.main
CMD ["python", "-m", "app.solo"]
