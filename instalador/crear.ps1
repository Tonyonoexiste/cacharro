# Crea descargas\Instalar-Cacharro.exe con lo que hay en cacharro-pc (solo lo que está en git).
$ErrorActionPreference = "Stop"
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$raiz = Split-Path -Parent $aqui
Set-Location $raiz
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = Join-Path ([IO.Path]::GetTempPath()) "cacharro-programa.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
$z = [IO.Compression.ZipFile]::Open($zip, "Create")
$n = 0
foreach ($f in git -c core.quotepath=off ls-files cacharro-pc/src cacharro-pc/configs cacharro-pc/scripts/install cacharro-pc/deploy/windows cacharro-pc/pyproject.toml cacharro-pc/README.md cacharro-pc/LICENSE cacharro-pc/NOTICE cacharro-pc/CACHARRO.md cacharro-pc/instalar_cacharro.ps1) {
    if ($f -match "cloud-keys\.env|phone\.key|cuentas-.*\.json|(^|/)data/|credentials\.json|(^|/)\.env$") { throw "No debe ir en el instalador: $f" }
    [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, (Join-Path $raiz $f), $f.Substring("cacharro-pc/".Length), "Optimal")
    $n++
}
$z.Dispose()
$exe = "descargas\Instalar-Cacharro.exe"
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /target:winexe /platform:x64 /optimize "/out:$exe" "/win32icon:$aqui\cacharro.ico" "/win32manifest:$aqui\manifiesto.xml" "/resource:$zip,programa" "/resource:$aqui\cacharro.png,icono" /r:System.Management.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll "$aqui\Instalador.cs"
if ($LASTEXITCODE -ne 0) { throw "No compila" }
Remove-Item $zip
(Get-FileHash $exe -Algorithm SHA256).Hash + "  Instalar-Cacharro.exe" | Set-Content "$exe.sha256" -Encoding ascii
"$n archivos, $([math]::Round((Get-Item $exe).Length / 1MB, 1)) MB"
