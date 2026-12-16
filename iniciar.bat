@echo off
chcp 65001 >nul
cd /d %~dp0
title Corta Ai

where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado. Instale em https://www.python.org/downloads/
  echo marcando a opcao "Add python.exe to PATH" e rode de novo.
  pause
  exit /b 1
)
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg nao encontrado. Instale com:  winget install Gyan.FFmpeg
  echo Feche e abra este arquivo de novo depois de instalar.
  pause
  exit /b 1
)

if not exist .venv (
  echo Preparando o ambiente pela primeira vez...
  python -m venv .venv
  .venv\Scripts\pip install -q -r requirements.txt
)

echo.
echo Corta Ai rodando! Abrindo http://localhost:8765
echo Para parar, feche esta janela.
echo.
start "" http://localhost:8765
.venv\Scripts\python app.py
pause
