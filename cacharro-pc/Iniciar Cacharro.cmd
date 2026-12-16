@echo off
rem Abre Cacharro. Si no estaba en marcha, lo arranca (icono junto al reloj).
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" -m ultron.ultron_desktop --open
