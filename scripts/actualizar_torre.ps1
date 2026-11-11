# Actualiza la Torre y el Directorio (y opcionalmente levanta la app).
#   .\scripts\actualizar_torre.ps1 -Servidor        -> Satélite + Hub + PCP -> Gold y levanta http://localhost:8080/tablero
#   .\scripts\actualizar_torre.ps1 -SoloServidor    -> solo levanta la app (el tablero lee producción en vivo; no espera la ingesta)
#   .\scripts\actualizar_torre.ps1 -ConSharePoint   -> además descarga de SharePoint (requiere que TI habilite la app o
#                                                     SCM_CLIENT_SECRET; si no, el inicio de sesión queda esperando)
# Toda la lógica está en python -m scm.actualizar (la misma que usa el botón de la app y el job del servidor).
# Requisitos: Python con las dependencias del repo (pip install -e ".[api,lakehouse]") y .env con SCM_SATELITE_* (o SCM_VIVO_*).
param([switch]$Servidor, [switch]$SoloServidor, [switch]$ConSharePoint, [switch]$SinSharePoint, [string]$Python = $env:SCM_PYTHON)
if ($SoloServidor) { $Servidor = [switch]$true }

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $conda = Join-Path $env:LOCALAPPDATA "anaconda3\python.exe"
    $Python = if (Test-Path $conda) { $conda } else { "python" }
}
& $Python -c "import pandas, openpyxl, pyodbc" 2>$null
if ($LASTEXITCODE -ne 0) { throw "El Python '$Python' no tiene pandas/pyodbc. Ejecute: $Python -m pip install -e `"$repo[api,lakehouse]`"" }

$datos = if ($env:SCM_DATOS) { $env:SCM_DATOS } else { Join-Path (Split-Path -Parent $repo) "Sistema Produccion Clase Mundial\Proyecto Mexico" }
$env:SCM_DATOS = $datos
$env:PYTHONIOENCODING = "utf-8"

Push-Location (Join-Path $repo "src")
try {
    $a = @("-m", "scm.actualizar")
    if (-not $ConSharePoint) { $a += "--sin-sharepoint" }  # por defecto sin SharePoint (ver encabezado)
    if ($SoloServidor) { $global:LASTEXITCODE = 0 } else { & $Python @a }
    if ($LASTEXITCODE) {
        $goldPrevio = Join-Path $repo "data\gold\gold_scm.xlsx"
        if ($Servidor -and (Test-Path $goldPrevio)) {
            # Sin red de planta/VPN no hay SQL: se levanta igual con el último Gold para poder revisar el tablero
            Write-Warning ("La actualización falló (¿VPN/red de planta?). Se usa el último Gold del " + (Get-Item $goldPrevio).LastWriteTime)
        } else { throw "La actualización terminó con error (ver arriba)" }
    }
    if ($Servidor) {
        # Si quedó una Torre anterior escuchando en 8080 (python), se detiene para no ver la versión vieja
        foreach ($c in (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue)) {
            $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            if ($proc -and $proc.ProcessName -like "python*") {
                Write-Warning "Deteniendo una Torre anterior en el puerto 8080 (PID $($proc.Id))"
                Stop-Process -Id $proc.Id -Force
            } elseif ($proc) { throw "El puerto 8080 lo usa '$($proc.ProcessName)' (PID $($proc.Id)). Use: cd src; python -m uvicorn scm.api:app --port 8099" }
        }
        Write-Host "App en http://localhost:8080/tablero, /torre, /directorio y /pcp  (Ctrl+C para detener)" -ForegroundColor Green
        Start-Process "http://localhost:8080/tablero"
        & $Python -m uvicorn scm.api:app --host 0.0.0.0 --port 8080
    } else {
        Start-Process (Join-Path $datos "Torre_Control_Diaria.html")
        Start-Process (Join-Path $repo "data\gold\directorio.html")
    }
} finally { Pop-Location }
