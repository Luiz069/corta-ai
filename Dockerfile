FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg fonts-noto-core nodejs \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY public ./public

# Sem ENV PORT: a plataforma (Railway/Render) injeta $PORT e o app lê;
# localmente o padrão do app.py é 8765.
EXPOSE 8765
CMD ["python", "app.py"]
