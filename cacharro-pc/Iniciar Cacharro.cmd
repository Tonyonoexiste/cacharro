@echo off
rem Abre Cacharro. Si no estaba en marcha, lo arranca (icono junto al reloj).
cd /d "%~dp0"
start "" "%USERPROFILE%\.openjarvis\venv\Scripts\pythonw.exe" -m ultron.ultron_desktop --open
