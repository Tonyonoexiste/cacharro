@echo off
rem Doble clic aquí para instalar Cacharro en este PC y dejarlo siempre encendido.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar_cacharro.ps1"
echo.
pause
