# Copia al servidor Linux los DATOS que la Torre necesita y que NO van en GitHub (por scp, cifrado por SSH).
#
#   .\scripts\subir_datos_servidor.ps1 -Servidor usuario@172.168.x.x
#   .\scripts\subir_datos_servidor.ps1 -Servidor usuario@172.168.x.x -SinEnv    # no reemplaza el .env del servidor
#
# Qué copia:
#   data\input\inputs_scm.xlsx  -> /opt/produccion/sistema-clase-mundial/data/input/   (parámetros, metas, feriados, personal)
#   .env                        -> /opt/produccion/sistema-clase-mundial/.env          (credenciales; chmod 600)
#   Carpeta de datos (SCM_DATOS) -> /opt/produccion/scm-datos/                         (UNIFICADO PCP, cuadro México, control diario...)
# Por qué no por GitHub: inputs_scm.xlsx trae nombres de 228 trabajadores y el cuadro trae los márgenes de la licitación;
# y el job del servidor lee estos archivos de /opt/produccion/scm-datos, no de data/ del repo.
param(
    [Parameter(Mandatory = $true)][string]$Servidor,
    [string]$AppDir = "/opt/produccion/sistema-clase-mundial",
    [string]$DatosDir = "/opt/produccion/scm-datos",
    [string]$Datos = $env:SCM_DATOS,
    [switch]$SinEnv
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $Datos) { $Datos = Join-Path (Split-Path -Parent $repo) "Sistema Produccion Clase Mundial\Proyecto Mexico" }
if (-not (Get-Command scp -ErrorAction SilentlyContinue)) { throw "Falta scp (OpenSSH). Windows: Configuración > Aplicaciones > Características opcionales > Cliente OpenSSH" }

$fuentes = @("UNIFICADO PCP.xlsm", "cuadro_margenes_mexico ok.xlsx", "Control_Diario_Produccion.xlsx", "Reales_Validados.csv",
             "EVOLUCION_DIARIA_PROBADORES.xlsx", "Gran simulador base.xlsx")
$archivos = @($fuentes | ForEach-Object { Join-Path $Datos $_ } | Where-Object { Test-Path $_ })
$hub = Join-Path $Datos "hub"
$inputs = Join-Path $repo "data\input\inputs_scm.xlsx"

Write-Host "Servidor: $Servidor" -ForegroundColor Cyan
Write-Host "  inputs_scm.xlsx : $(if (Test-Path $inputs) {'sí'} else {'NO EXISTE'})"
Write-Host "  .env            : $(if ($SinEnv) {'no (-SinEnv)'} else {'sí'})"
Write-Host "  datos ($Datos): $($archivos.Count) archivos$(if (Test-Path $hub) {' + carpeta hub'})"

Write-Host "`n1/4 Creando carpetas en el servidor..." -ForegroundColor Cyan
ssh $Servidor "mkdir -p '$AppDir/data/input' '$DatosDir/hub'"
if ($LASTEXITCODE) { throw "No se pudo entrar por SSH a $Servidor" }

Write-Host "2/4 inputs_scm.xlsx..." -ForegroundColor Cyan
if (Test-Path $inputs) { scp $inputs "${Servidor}:$AppDir/data/input/"; if ($LASTEXITCODE) { throw "Falló la copia de inputs_scm.xlsx" } }
else { Write-Warning "No existe $inputs" }

Write-Host "3/4 .env..." -ForegroundColor Cyan
if (-not $SinEnv) {
    scp (Join-Path $repo ".env") "${Servidor}:$AppDir/.env"; if ($LASTEXITCODE) { throw "Falló la copia de .env" }
    ssh $Servidor "sed -i 's/\r$//' '$AppDir/.env' && chmod 600 '$AppDir/.env'"
}

Write-Host "4/4 Carpeta de datos..." -ForegroundColor Cyan
if ($archivos.Count) { scp @archivos "${Servidor}:$DatosDir/"; if ($LASTEXITCODE) { throw "Falló la copia de los datos" } }
if (Test-Path $hub) { scp -r "$hub\*" "${Servidor}:$DatosDir/hub/" }

ssh $Servidor "ls -la '$AppDir/data/input' '$DatosDir' | head -30"
Write-Host "`nListo. En el servidor: cd $AppDir && git pull origin main && bash scripts/deploy_rapido.sh --con-job" -ForegroundColor Green
