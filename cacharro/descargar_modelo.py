"""Descarga el modelo de reconocimiento de voz en español de Vosk (~40 MB) a data/vosk-model-es.

Fuente oficial: https://alphacephei.com/vosk/models
"""
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

URL = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
DEST = Path(__file__).parent / "data" / "vosk-model-es"

if DEST.exists():
    print("El modelo ya está descargado:", DEST)
else:
    print("Descargando", URL, "...")
    data = urllib.request.urlopen(URL).read()
    tmp = DEST.parent / "_vosk_tmp"
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
    inner = next(tmp.iterdir())
    shutil.move(str(inner), str(DEST))
    shutil.rmtree(tmp)
    print("Listo:", DEST)
