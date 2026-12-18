# Instala Cacharro (versión completa, basada en OpenUltron) y lo deja siempre encendido.
# Lo lanza instalar_cacharro.bat. Se puede ejecutar más de una vez sin problema.
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir
function Paso($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
$conf = Join-Path $env:USERPROFILE ".openjarvis"
$keys = Join-Path $conf "cloud-keys.env"
$port = 8765

Paso "1/7 Comprobando Python (hace falta 3.11, 3.12 o 3.13)"
$pyver = $null
foreach ($v in "3.13", "3.12", "3.11") {
    & py "-$v" --version 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $pyver = $v; break }
}
if (-not $pyver) {
    Write-Host "No encuentro Python 3.11-3.13. Instala Python 3.13 desde https://www.python.org/downloads/ (marca 'Add python.exe to PATH') y vuelve a ejecutar esto." -ForegroundColor Yellow
    exit 1
}
Write-Host "Usando Python $pyver"

Paso "2/7 Instalando Cacharro (la primera vez tarda bastante: son ~2 GB)"
$env:SETUPTOOLS_SCM_PRETEND_VERSION = "0.1.0"
# Fuera de la carpeta del código: OneDrive bloquea los archivos mientras sincroniza y son ~2 GB.
$venv = Join-Path $conf "venv"
$py = Join-Path $venv "Scripts\python.exe"
New-Item -ItemType Directory -Force $conf | Out-Null
if (-not (Test-Path $py)) { & py "-$pyver" -m venv $venv }
& $py -m pip install --upgrade pip -q
& $py -m pip install -e ".[server,desktop,ultron-desktop,browser]" comtypes scipy onnxruntime -q
if ($LASTEXITCODE -ne 0) { Write-Host "Falló la instalación de dependencias." -ForegroundColor Red; exit 1 }
# Con tarjeta NVIDIA: librerías CUDA para entender la voz con la gráfica (más rápido y preciso).
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Write-Host "Tarjeta NVIDIA encontrada: instalando CUDA para el reconocimiento de voz (~1 GB)"
    & $py -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" -q
}

Paso "3/7 Cerebro: Gemini o NVIDIA"
New-Item -ItemType Directory -Force $conf | Out-Null
$old = @{}
if (Test-Path $keys) {
    foreach ($l in Get-Content $keys -Encoding UTF8) {
        if ($l -match '^\s*([^#=]+?)\s*=\s*(.*)$') { $old[$Matches[1]] = $Matches[2] }
    }
}
Write-Host "  1) Google Gemini  (recomendado: el que mejor usa las herramientas)"
Write-Host "  2) NVIDIA (Nemotron)"
$actual = if ($old["ULTRON_PROVIDER"] -eq "nvidia") { "2" } else { "1" }
$elige = (Read-Host "Elige 1 o 2 [Enter = $actual]").Trim()
if (-not $elige) { $elige = $actual }
if ($elige -eq "2") {
    $prov = "nvidia"; $var = "NVIDIA_API_KEY"; $web = "https://build.nvidia.com (inicia sesión > Get API Key; empieza por nvapi-)"
} else {
    $prov = "gemini"; $var = "GEMINI_API_KEY"; $web = "https://aistudio.google.com/apikey"
}
$k = $old[$var]
if ($k) {
    Write-Host "Ya hay una clave guardada (termina en ...$($k.Substring([Math]::Max(0, $k.Length - 4))))."
    $n = Read-Host "Pega otra para cambiarla, o pulsa Enter para dejarla"
    if ($n.Trim()) { $k = $n.Trim() }
} else {
    Write-Host "Consíguela gratis en $web"
    $k = (Read-Host "Pega aquí tu clave").Trim()
}
$hud = if (Get-Command node -ErrorAction SilentlyContinue) { "1" } else { "0" }
$old[$var] = $k
$old["ULTRON_PROVIDER"] = $prov
$old["ULTRON_API_PORT"] = "$port"
$old["CACHARRO_LANG"] = "es"
$old["CACHARRO_REMOTO"] = "1"
if (-not $old.ContainsKey("CACHARRO_HUD")) { $old["CACHARRO_HUD"] = $hud }
$old.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" } |
    Set-Content -Path $keys -Encoding UTF8
Write-Host "Guardado en $keys (solo en este PC; nunca se sube a GitHub)."

Paso "4/7 Arranque automático al encender el PC"
$pyw = Join-Path $venv "Scripts\pythonw.exe"
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Ultron" -Value "`"$pyw`" -m ultron.ultron_desktop"
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Cacharro.lnk"))
$lnk.TargetPath = $pyw
$lnk.Arguments = "-m ultron.ultron_desktop --open"
$lnk.WorkingDirectory = $dir
$lnk.Description = "Cacharro, tu asistente"
$ico = Join-Path $conf "cacharro.ico"
& $py -c "from ultron import cacharro_sphere as c; c.frames('speaking',256,'#00e5ff','#ff9a1e')[10].save(r'$ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])" 2>$null
if (Test-Path $ico) { $lnk.IconLocation = $ico }
$lnk.Save()
Write-Host "Arrancará solo con Windows. También hay un acceso 'Cacharro' en el escritorio."

Paso "5/7 Que el portátil no se duerma enchufado (ni al cerrar la tapa)"
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
Write-Host "Hecho. La pantalla sí se puede apagar sola; eso no afecta a Cacharro."

Paso "6/7 Permiso del cortafuegos para el móvil (pide permiso de administrador)"
$rule = "New-NetFirewallRule -DisplayName 'Cacharro (puerto $port)' -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Private,Domain -ErrorAction SilentlyContinue | Out-Null"
try {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile", "-Command", $rule
    Write-Host "Regla creada (puerto $port, solo redes privadas)."
} catch {
    Write-Host "No se pudo crear la regla. Si Windows pregunta al arrancar Cacharro, pulsa 'Permitir'." -ForegroundColor Yellow
}

Paso "7/7 Arrancando Cacharro"
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*ultron.ultron_desktop*" -or $_.CommandLine -like "*ultron.cli*serve*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Process $pyw -ArgumentList "-m", "ultron.ultron_desktop" -WorkingDirectory $dir
$clave = & $py -c "from ultron import phone_link; print(phone_link.ensure_paired())"

Write-Host "`nCacharro está en marcha (icono junto al reloj) y arrancará solo cada vez que enciendas el PC." -ForegroundColor Green
Write-Host "La primera vez descarga el modelo de voz (Whisper), espera un par de minutos."
Write-Host "Di: 'Oye cacharro, ¿qué hora es?'"
Write-Host "`nApp del móvil -> Dirección: la IP de este PC con :$port   Clave: $clave" -ForegroundColor Yellow
Write-Host "(También la ves en el icono de la bandeja > 'Conectar el móvil')."
Write-Host "Para usarlo fuera de casa instala Tailscale: https://tailscale.com/download (aquí y en el móvil, con la misma cuenta)."
