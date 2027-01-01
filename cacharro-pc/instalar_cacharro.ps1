# Instala Cacharro (versión completa, basada en OpenUltron) y lo deja siempre encendido.
# Lo lanzan instalar_cacharro.bat y el instalador con ventana. Se puede ejecutar más de una vez sin problema.
# -Auto: no pregunta nada (la clave llega en CACHARRO_CLAVE y las casillas en CACHARRO_ARRANQUE, _DESPIERTO y _MOVIL).
# -Prueba: instala en CACHARRO_PRUEBA, sin tocar nada más del PC ni arrancarlo.
param([switch]$Auto, [switch]$Prueba)
$ErrorActionPreference = "Stop"
if ($Auto) { try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch {} }  # la ventana lo lee así
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir
function Paso($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
$conf = if ($Prueba) { $env:CACHARRO_PRUEBA } else { Join-Path $env:USERPROFILE ".openjarvis" }
$arranque = $env:CACHARRO_ARRANQUE -ne "0"
$despierto = $env:CACHARRO_DESPIERTO -ne "0"
$movil = $env:CACHARRO_MOVIL -ne "0"
$keys = Join-Path $conf "cloud-keys.env"
$port = 8765

function Para-Cacharro {
    if ($Prueba) { return }
    Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -like "*ultron.ultron_desktop*" -or $_.CommandLine -like "*ultron.cli*serve*" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

Paso "1/7 Preparando Python"
# Uno propio, de python.org, dentro de la carpeta de Cacharro: no hay que instalar nada ni cambia el que ya tengas.
$venv = Join-Path $conf "venv"  # fuera de la carpeta del código: OneDrive bloquea los archivos mientras sincroniza
$py = Join-Path $venv "Scripts\python.exe"
$base = Join-Path $conf "python"
New-Item -ItemType Directory -Force $conf | Out-Null
function Sirve-Python($exe) {
    if (-not (Test-Path $exe)) { return $false }
    $ErrorActionPreference = "SilentlyContinue"
    & $exe -c "import sys, tkinter, ssl; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 13))" 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}
function Tiene-Pip($exe) {
    $ErrorActionPreference = "SilentlyContinue"
    & $exe -m pip --version 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}
# Una instalación cortada a la mitad (se cerró, se fue la luz, el antivirus quitó algo) deja Python sin pip.
function Repara-Pip($exe) {
    if (Tiene-Pip $exe) { return $true }
    Write-Host "Se quedó a medias la otra vez: reparándolo."
    $ErrorActionPreference = "SilentlyContinue"
    & $exe -m ensurepip --upgrade --default-pip 2>$null | Out-Null
    return (Tiene-Pip $exe)
}
if ((Sirve-Python $py) -and (Repara-Pip $py)) {
    Write-Host "Ya estaba."
} else {
    Para-Cacharro
    # "completo": se crea al terminar de prepararlo; sin él, se descarga de nuevo
    if (-not ((Test-Path "$base\completo") -and (Sirve-Python "$base\python.exe") -and (Tiene-Pip "$base\python.exe"))) {
        $ver = "3.13.16"
        $sha = "bbf675bb5e763c1efbb09a3a461b259d81598a63c30c4b0d7ea11b9f063df159"
        $zip = Join-Path $conf "python.zip"
        Write-Host "Descargando Python $ver"
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        (New-Object Net.WebClient).DownloadFile("https://www.python.org/ftp/python/$ver/python-$ver-amd64.zip", $zip)
        if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $sha) {
            Remove-Item $zip
            Write-Host "La descarga de Python ha llegado mal. Vuelve a intentarlo." -ForegroundColor Red
            exit 1
        }
        if (Test-Path $base) { Remove-Item $base -Recurse -Force }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $base)
        Remove-Item $zip
        # en un Windows recién puesto faltan estas librerías de Microsoft, y la voz las necesita
        & "$base\python.exe" -m pip install msvc-runtime==14.51.36231 --no-warn-script-location --disable-pip-version-check -q
        if ($LASTEXITCODE -ne 0) { Write-Host "No se pudieron descargar las librerías de Microsoft. Comprueba internet." -ForegroundColor Red; exit 1 }
        New-Item -ItemType File -Force "$base\completo" | Out-Null
    }
    & "$base\python.exe" -m venv --clear $venv
    if ($LASTEXITCODE -ne 0 -or -not (Repara-Pip $py)) { Write-Host "No se pudo preparar Python." -ForegroundColor Red; exit 1 }
}

Paso "2/7 Instalando Cacharro (la primera vez tarda bastante: son ~2 GB)"
$env:SETUPTOOLS_SCM_PRETEND_VERSION = "0.1.0"
Para-Cacharro
$q = if ($Auto) { @("--progress-bar", "off") } else { @("-q") }
& $py -m pip install --upgrade pip --disable-pip-version-check -q
if (-not (Repara-Pip $py)) { Write-Host "No se pudo preparar pip. Mira si el antivirus ha bloqueado algo." -ForegroundColor Red; exit 1 }
& $py -m pip install -e ".[server,desktop,ultron-desktop,browser]" comtypes scipy onnxruntime @q
if ($LASTEXITCODE -ne 0) { Write-Host "Falló la instalación de dependencias." -ForegroundColor Red; exit 1 }
# Con tarjeta NVIDIA: librerías CUDA para entender la voz con la gráfica (más rápido y preciso).
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Write-Host "Tarjeta NVIDIA encontrada: instalando CUDA para el reconocimiento de voz (~1 GB)"
    & $py -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10" @q
}

Paso "3/7 Cerebro: Gemini o NVIDIA"
$old = @{}
if (Test-Path $keys) {
    foreach ($l in Get-Content $keys -Encoding UTF8) {
        if ($l -match '^\s*([^#=]+?)\s*=\s*(.*)$') { $old[$Matches[1]] = $Matches[2] }
    }
}
if ($Auto) {
    $prov = if ($env:CACHARRO_CLAVE -or $old["ULTRON_PROVIDER"] -ne "nvidia") { "gemini" } else { "nvidia" }
    $var = if ($prov -eq "gemini") { "GEMINI_API_KEY" } else { "NVIDIA_API_KEY" }
    $k = if ($env:CACHARRO_CLAVE) { $env:CACHARRO_CLAVE.Trim() } else { $old[$var] }
} else {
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
}
$old[$var] = $k
$old["ULTRON_PROVIDER"] = $prov
$old["ULTRON_API_PORT"] = "$port"
$old["CACHARRO_LANG"] = "es"
$old["CACHARRO_REMOTO"] = if ($movil) { "1" } else { "0" }
if (-not $old.ContainsKey("CACHARRO_HUD")) { $old["CACHARRO_HUD"] = "0" }
$old.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name)=$($_.Value)" } |
    Set-Content -Path $keys -Encoding UTF8
Write-Host "Guardado en $keys (solo en este PC; nunca se sube a GitHub)."

if ($Prueba) { Write-Host "Prueba terminada."; exit 0 }

Paso "4/7 Arranque automático al encender el PC"
$pyw = Join-Path $venv "Scripts\pythonw.exe"
if ($arranque) { Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Ultron" -Value "`"$pyw`" -m ultron.ultron_desktop" }
else { Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Ultron" -ErrorAction SilentlyContinue }
$ws = New-Object -ComObject WScript.Shell
$ico = Join-Path $conf "cacharro.ico"
& $py -c "from ultron import cacharro_sphere as c; c.frames('speaking',256,'#00e5ff','#ff9a1e')[10].save(r'$ico', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
foreach ($sitio in "Desktop", "Programs") {  # escritorio y menú Inicio
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath($sitio)) "Cacharro.lnk"))
$lnk.TargetPath = $pyw
$lnk.Arguments = "-m ultron.ultron_desktop --open"
$lnk.WorkingDirectory = $dir
$lnk.Description = "Cacharro, tu asistente"
if (Test-Path $ico) { $lnk.IconLocation = $ico }
$lnk.Save()
}
Write-Host "Hay un acceso 'Cacharro' en el escritorio y en el menú Inicio."

Paso "5/7 Que el portátil no se duerma enchufado (ni al cerrar la tapa)"
if ($despierto) {
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
Write-Host "Hecho. La pantalla sí se puede apagar sola; eso no afecta a Cacharro."
} else { Write-Host "No lo cambio." }

Paso "6/7 Permiso del cortafuegos para el móvil (pide permiso de administrador)"
$rule = "New-NetFirewallRule -DisplayName 'Cacharro (puerto $port)' -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Private,Domain -ErrorAction SilentlyContinue | Out-Null"
if ($env:CACHARRO_ACTUALIZA -eq "1") { Write-Host "Ya se hizo al instalarlo." }
elseif ($movil) { try {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList "-NoProfile", "-Command", $rule
    Write-Host "Regla creada (puerto $port, solo redes privadas)."
} catch {
    Write-Host "No se pudo crear la regla. Si Windows pregunta al arrancar Cacharro, pulsa 'Permitir'." -ForegroundColor Yellow
} }

Paso "7/7 Arrancando Cacharro"
Para-Cacharro
Start-Process $pyw -ArgumentList "-m", "ultron.ultron_desktop" -WorkingDirectory $dir
$clave = & $py -c "from ultron import phone_link; print(phone_link.ensure_paired())"

if ($Auto) { exit 0 }  # la clave del móvil no se escribe en el registro
Write-Host "`nCacharro está en marcha (icono junto al reloj) y arrancará solo cada vez que enciendas el PC." -ForegroundColor Green
Write-Host "La primera vez descarga el modelo de voz (Whisper), espera un par de minutos."
Write-Host "Di: 'Oye cacharro, ¿qué hora es?'"
Write-Host "`nApp del móvil -> Dirección: la IP de este PC con :$port   Clave: $clave" -ForegroundColor Yellow
Write-Host "(También la ves en el icono de la bandeja > 'Conectar el móvil')."
Write-Host "Para usarlo fuera de casa instala Tailscale: https://tailscale.com/download (aquí y en el móvil, con la misma cuenta)."
