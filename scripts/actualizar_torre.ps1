# Actualiza la Torre de Control y (opcional) levanta la app.
#   .\scripts\actualizar_torre.ps1            -> refresca datos y abre Torre_Control_Diaria.html
#   .\scripts\actualizar_torre.ps1 -Servidor  -> ademas levanta http://localhost:8080/torre
# Requisitos: Python con las dependencias del repo (pip install -e ".[api,ia]").
# Carpeta de datos: SCM_DATOS (por defecto ..\Sistema Produccion Clase Mundial\Proyecto Mexico).
param([switch]$Servidor, [string]$Python = $env:SCM_PYTHON)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $conda = Join-Path $env:LOCALAPPDATA "anaconda3\python.exe"
    $Python = if (Test-Path $conda) { $conda } else { "python" }
}
& $Python -c "import pandas, openpyxl" 2>$null
if ($LASTEXITCODE -ne 0) { throw "El Python '$Python' no tiene pandas. Ejecute: $Python -m pip install -e `"$repo[api,ia]`"" }

$datos = if ($env:SCM_DATOS) { $env:SCM_DATOS } else { Join-Path (Split-Path -Parent $repo) "Sistema Produccion Clase Mundial\Proyecto Mexico" }
$pcp = Join-Path $datos "UNIFICADO PCP.xlsm"
$control = Join-Path $datos "Control_Diario_Produccion.xlsx"
$reales = Join-Path $datos "Reales_Validados.csv"
$cuadro = Join-Path $datos "cuadro_margenes_mexico ok.xlsx"
$html = Join-Path $datos "Torre_Control_Diaria.html"

$cfg = @{}
$envFile0 = Join-Path $repo ".env"
if (Test-Path $envFile0) {
    foreach ($l in Get-Content $envFile0 -Encoding UTF8) { if ($l -match '^\s*([A-Z_]+)\s*=\s*([^#]*)') { $v = $matches[2].Trim().Trim('"'); if ($v) { $cfg[$matches[1]] = $v } } }
}
$sistema = Split-Path -Parent $datos
$pbixEng = if ($cfg["SCM_PBIX_ENGASTE"]) { $cfg["SCM_PBIX_ENGASTE"] } else { Join-Path $sistema "LC_Engaste.pbix" }
$pbixAco = if ($cfg["SCM_PBIX_ACOND"]) { $cfg["SCM_PBIX_ACOND"] } else { Join-Path $sistema "LC_Acondicionado.pbix" }
$hubSp = Join-Path $repo "data\sharepoint\hub\Produccion"

function Test-Grafana {
    if ($env:GRAFANA_TOKEN -or $env:GRAFANA_USER) { return $true }
    $envFile = Join-Path $repo ".env"
    if (Test-Path $envFile) {
        foreach ($linea in Get-Content $envFile) {
            if ($linea -match '^\s*(GRAFANA_TOKEN|GRAFANA_USER)\s*=\s*\S+') { return $true }
        }
    }
    return $false
}

Push-Location (Join-Path $repo "src")
try {
    if (Test-Grafana) {
        Write-Host "0/3 Leyendo Grafana (solo lectura) -> $reales" -ForegroundColor Cyan
        & $Python -m scm.grafana --reales $reales
        if ($LASTEXITCODE) { Write-Warning "No se pudo leer Grafana; se usa Reales_Validados.csv tal como esta." }
    } else {
        Write-Host "0/3 Grafana sin credenciales (GRAFANA_TOKEN en .env): se usa Reales_Validados.csv manual" -ForegroundColor DarkGray
    }
    if ($cfg["SCM_CLIENT_ID"] -and $cfg["SCM_TENANT_ID"]) {
        Write-Host "0/3 SharePoint: descargando PCP, cuadro y Hub si cambiaron (scm.sharepoint)" -ForegroundColor Cyan
        & $Python -m scm.sharepoint --todo
        if ($LASTEXITCODE) { Write-Warning "SharePoint no respondió del todo (¿sesión vencida? .\scripts\conectar_sharepoint.ps1). Se usan los archivos locales." }
    }
    # Hub: la descarga directa (si existe y es más nueva) manda sobre la carpeta sincronizada por OneDrive
    $hubArg = @("--hub")
    if (Test-Path (Join-Path $hubSp "Engaste.csv")) {
        $sync = Join-Path $HOME "Unilene SAC\Hub de Datos - Datos e IA\Produccion\Engaste.csv"
        if (-not (Test-Path $sync) -or (Get-Item (Join-Path $hubSp "Engaste.csv")).LastWriteTime -ge (Get-Item $sync).LastWriteTime) { $hubArg = @("--hub", $hubSp) }
    }
    $args_ingest = @("-m", "scm.ingest") + $hubArg + @("--pcp", $pcp)
    if (Test-Path $pbixEng) { $args_ingest += @("--pbix-engaste", $pbixEng) }
    if (Test-Path $pbixAco) { $args_ingest += @("--pbix-acond", $pbixAco) }
    if (Test-Path $control) { $args_ingest += @("--control", $control) }
    if (Test-Path $reales) { $args_ingest += @("--reales", $reales) }
    if (Test-Path $cuadro) { $args_ingest += @("--cuadro", $cuadro) }
    Write-Host "1/3 Leyendo Hub de Datos (copia local OneDrive), PCP, cuadro licitacion, Control diario y reales validados..." -ForegroundColor Cyan
    & $Python @args_ingest; if ($LASTEXITCODE) { throw "fallo la ingesta" }
    Write-Host "2/3 Calculando Gold (metas, asesor, simulador, ~1 min)..." -ForegroundColor Cyan
    & $Python -m scm.run; if ($LASTEXITCODE) { throw "fallo scm.run" }
    Write-Host "3/3 Generando $html" -ForegroundColor Cyan
    & $Python -m scm.reporte_torre --copia $html; if ($LASTEXITCODE) { throw "fallo reporte_torre" }
    if ($Servidor) {
        # Si quedó una Torre anterior escuchando en 8080 (python), se detiene para no ver la versión vieja
        $ocupado = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue
        foreach ($c in $ocupado) {
            $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            if ($proc -and $proc.ProcessName -like "python*") {
                Write-Warning "Deteniendo una Torre anterior en el puerto 8080 (PID $($proc.Id), iniciada $($proc.StartTime))"
                Stop-Process -Id $proc.Id -Force
            } elseif ($proc) { throw "El puerto 8080 lo usa '$($proc.ProcessName)' (PID $($proc.Id)). Ciérrelo o use: cd src; python -m uvicorn scm.api:app --port 8099" }
        }
        Write-Host "App en http://localhost:8080/torre  (Ctrl+C para detener)" -ForegroundColor Green
        Start-Process "http://localhost:8080/torre"
        & $Python -m uvicorn scm.api:app --host 0.0.0.0 --port 8080
    } else {
        Start-Process $html
    }
} finally { Pop-Location }
