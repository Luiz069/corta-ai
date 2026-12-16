#!/usr/bin/env bash
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "Instale o Python 3 primeiro."; exit 1; }
command -v ffmpeg  >/dev/null || { echo "Instale o FFmpeg primeiro (brew install ffmpeg / sudo apt install ffmpeg)."; exit 1; }

if [ ! -d .venv ]; then
  echo "Preparando o ambiente pela primeira vez..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

echo "Corta Aí rodando em http://localhost:8765  (Ctrl+C para parar)"
( sleep 1.5 && (xdg-open http://localhost:8765 2>/dev/null || open http://localhost:8765 2>/dev/null) ) &
.venv/bin/python app.py
