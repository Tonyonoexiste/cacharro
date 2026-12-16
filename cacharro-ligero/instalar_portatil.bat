@echo off
REM Doble clic aqui en el portatil que va a estar siempre encendido.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_portatil.ps1"
pause
