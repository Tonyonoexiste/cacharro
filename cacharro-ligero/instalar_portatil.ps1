# Convierte este portátil en el servidor de Cacharro, siempre encendido.
# Lo lanza instalar_portatil.bat. Se puede ejecutar más de una vez sin problema.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir
function Paso($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }

Paso "1/5 Comprobando Python"
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Host "No hay Python. Instálalo desde https://www.python.org/downloads/ marcando 'Add python.exe to PATH' y vuelve a ejecutar esto." -ForegroundColor Yellow
    exit 1
}
python --version

Paso "2/5 Instalando dependencias (la primera vez tarda unos minutos)"
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip -q
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -q
if (-not (Test-Path "data\vosk-model-es")) { & .\.venv\Scripts\python.exe descargar_modelo.py }

Paso "3/5 Activando el acceso desde el móvil"
& .\.venv\Scripts\python.exe -c "import store; c = store.load(); c['settings']['remote_access'] = True; store.save(c); print('Clave de la app del movil:', c['settings']['app_token'])"

Paso "4/5 Arranque automático al encender el portátil"
$startup = [Environment]::GetFolderPath("Startup")
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$startup\Cacharro.lnk")
$lnk.TargetPath = "$env:WINDIR\System32\wscript.exe"
$lnk.Arguments = "`"$dir\arrancar_oculto.vbs`""
$lnk.WorkingDirectory = $dir
$lnk.Description = "Cacharro (servidor en segundo plano)"
$lnk.Save()
Write-Host "Creado: $startup\Cacharro.lnk"

Paso "5/5 Que el portátil no se duerma enchufado (ni al cerrar la tapa)"
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
Write-Host "Hecho. La pantalla sí se puede apagar sola; eso no afecta a Cacharro."

# Permiso en el cortafuegos para que el móvil pueda conectar (pide permiso de administrador)
$rule = 'New-NetFirewallRule -DisplayName "Cacharro (puerto 8765)" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow -Profile Private,Domain -ErrorAction SilentlyContinue | Out-Null'
try {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile", "-Command", $rule
    Write-Host "Regla del cortafuegos creada (puerto 8765)."
} catch {
    Write-Host "No se pudo crear la regla del cortafuegos. Si Windows pregunta al arrancar Cacharro, pulsa 'Permitir'." -ForegroundColor Yellow
}

# Parar una copia que ya estuviera en marcha y arrancar la nueva
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*server.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process "$env:WINDIR\System32\wscript.exe" "`"$dir\arrancar_oculto.vbs`""
Start-Sleep 5

Write-Host "`nCacharro está funcionando en segundo plano y arrancará solo cada vez que enciendas el portátil." -ForegroundColor Green
Write-Host "Panel: http://localhost:8765  (ahí ves la dirección y la clave para la app del móvil)"
Write-Host "Para usarlo fuera de casa instala Tailscale: https://tailscale.com/download (aquí y en el móvil, con la misma cuenta)."
Start-Process "http://localhost:8765"
