# Conecta la Torre a SharePoint/OneDrive (SOLO LECTURA) y descarga PCP, cuadro de la licitación y Hub de Datos.
#   .\scripts\conectar_sharepoint.ps1            -> revisa .env, inicia sesión (modo usuario), prueba y descarga todo
#   .\scripts\conectar_sharepoint.ps1 -Probar    -> solo muestra cada archivo y su fecha en SharePoint
# Requisitos: .env con SCM_TENANT_ID y SCM_CLIENT_ID (y SCM_CLIENT_SECRET si SCM_SP_MODO=app).
param([switch]$Probar, [string]$Python = $env:SCM_PYTHON)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $conda = Join-Path $env:LOCALAPPDATA "anaconda3\python.exe"
    $Python = if (Test-Path $conda) { $conda } else { "python" }
}
$envFile = Join-Path $repo ".env"
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $repo ".env.example") $envFile
    Write-Warning "Se creó $envFile. Complete SCM_TENANT_ID y SCM_CLIENT_ID y vuelva a ejecutar."
    notepad $envFile; exit 2
}
$cfg = @{}
foreach ($l in Get-Content $envFile -Encoding UTF8) {
    if ($l -match '^\s*([A-Z_]+)\s*=\s*([^#]*)') { $cfg[$matches[1]] = $matches[2].Trim().Trim('"') }
}
$falta = @("SCM_TENANT_ID", "SCM_CLIENT_ID") | Where-Object { -not $cfg[$_] }
$modo = if ($cfg["SCM_SP_MODO"]) { $cfg["SCM_SP_MODO"] } elseif ($cfg["SCM_CLIENT_SECRET"]) { "app" } else { "usuario" }
if ($modo -eq "app" -and -not $cfg["SCM_CLIENT_SECRET"]) { $falta += "SCM_CLIENT_SECRET" }
if ($falta) { Write-Warning "Falta en .env: $($falta -join ', ')"; notepad $envFile; exit 2 }

& $Python -c "import msal, requests" 2>$null
if ($LASTEXITCODE -ne 0) { & $Python -m pip install -q msal requests }

Push-Location (Join-Path $repo "src")
try {
    if ($modo -eq "usuario") {
        Write-Host "1/3 Inicio de sesión (una vez; queda guardado en $HOME\.scm\msal_cache.json)" -ForegroundColor Cyan
        Write-Host "    Se mostrará un código: ábralo en https://microsoft.com/devicelogin con su cuenta Unilene." -ForegroundColor DarkGray
        & $Python -m scm.sharepoint --login; if ($LASTEXITCODE) { throw "No se pudo iniciar sesión" }
    }
    Write-Host "2/3 Probando acceso a cada fuente..." -ForegroundColor Cyan
    & $Python -m scm.sharepoint --probar
    if ($LASTEXITCODE) { throw "Alguna fuente falló (ver ERROR arriba: 403 = sin permiso, 404 = ruta)" }
    if (-not $Probar) {
        Write-Host "3/3 Descargando lo que cambió y convirtiendo todas las pestañas en tablas..." -ForegroundColor Cyan
        & $Python -m scm.sharepoint --todo; if ($LASTEXITCODE) { throw "La descarga terminó con errores" }
        Write-Host "Listo. Ahora: .\scripts\actualizar_torre.ps1" -ForegroundColor Green
    }
} finally { Pop-Location }
