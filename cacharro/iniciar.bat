@echo off
cd /d "%~dp0"
if not exist .venv (
  echo Primera vez: instalando dependencias...
  python -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
)
if not exist data\vosk-model-es .venv\Scripts\python descargar_modelo.py
.venv\Scripts\python server.py
