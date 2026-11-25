<#
  Sube los cambios al repo (rama + commit + push + PR + merge a main) y, si se pide, actualiza el servidor.

  Uso (desde la carpeta del repo, en PowerShell):
    .\scripts\subir.ps1 -Mensaje "Que cambio"               # pruebas + rama + commit + push + PR + merge
    .\scripts\subir.ps1 -Mensaje "Que cambio" -Servidor     # ademas actualiza el servidor por SSH
    .\scripts\subir.ps1 -Servidor                           # solo actualiza el servidor (sin subir nada)
  Opciones: -SinPruebas (no corre pytest) - -SinMerge (deja el PR abierto para revisarlo en GitHub)

  Requisitos una sola vez:  gh auth login   (GitHub CLI, para crear y fusionar el PR)
  Seguridad: nunca sube .env, data/, .archify/ ni archivos con secretos (estan en .gitignore y ademas se revisa aqui).
#>
param(
  [string]$Mensaje = "",
  [switch]$Servidor,
  [switch]$SinPruebas,
  [switch]$SinMerge,
  [string]$UsuarioServidor = "rquispel@UNILENELAB.NET",
  [string]$HostServidor = "172.168.20.34",
  [string]$Python = "$env:LOCALAPPDATA\anaconda3\python.exe"
)
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
function Ok($t) { Write-Host "  OK  $t" -ForegroundColor Green }
function Paso($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fallo($t) { Write-Host "`n  X  $t" -ForegroundColor Red; exit 1 }
function Git-Ok { & git @args; if ($LASTEXITCODE -ne 0) { Fallo "git $args" } }

if ($Mensaje) {
  Paso "1/5 Cambios a subir"
  $cambios = git status --porcelain
  if (-not $cambios) { Write-Host "  No hay cambios para subir." -ForegroundColor Yellow }
  else {
    $cambios | ForEach-Object { Write-Host "     $_" }
    $peligro = $cambios | Where-Object { $_ -match '(\.env($|\.)|(^|[ /])data/|\.archify/|secret|credential|\.pem$|\.pfx$|id_rsa)' -and $_ -notmatch '\.env\.example' }
    if ($peligro) { Fallo "Hay archivos que no deben ir a git: $($peligro -join ', ')" }
    $r = Read-Host "  Subir estos cambios? (s/n)"
    if ($r -ne "s") { Fallo "Cancelado" }

    if (-not $SinPruebas) {
      Paso "2/5 Pruebas"
      if (-not (Test-Path $Python)) { $Python = "python" }
      & $Python -m pytest -q -p no:cacheprovider
      if ($LASTEXITCODE -ne 0) { Fallo "Las pruebas fallaron: no se sube nada" }
      Ok "pruebas"
    }

    Paso "3/5 Rama, commit y push"
    $rama = "cambio/" + (Get-Date -Format "yyyyMMdd-HHmm")
    Git-Ok checkout -b $rama
    Git-Ok add -A
    Git-Ok commit -m $Mensaje
    Git-Ok push -u origin $rama
    Ok "rama $rama en GitHub"

    Paso "4/5 Pull request"
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Fallo "Falta GitHub CLI (gh). Abra el PR en GitHub a mano." }
    cmd /c "gh auth status >nul 2>&1"
    if ($LASTEXITCODE -ne 0) { Fallo "gh no tiene sesion: ejecute una vez  gh auth login  y vuelva a correr con -Servidor si hace falta" }
    & gh pr create --base main --head $rama --title $Mensaje --body "Subido con scripts/subir.ps1 (pruebas OK)."
    if ($LASTEXITCODE -ne 0) { Fallo "No se pudo crear el PR" }
    if ($SinMerge) { Ok "PR abierto (sin merge): reviselo en GitHub"; $Servidor = $false }
    else {
      & gh pr merge $rama --merge --delete-branch
      if ($LASTEXITCODE -ne 0) { Fallo "No se pudo fusionar el PR (revise en GitHub si pide aprobacion o checks)" }
      Ok "PR fusionado en main"
    }
    Git-Ok checkout main
    Git-Ok pull --ff-only origin main
    Ok "main local al dia: $(git log --oneline -1)"
  }
}

if ($Servidor) {
  Paso "5/5 Servidor $HostServidor"
  Write-Host "  Pide la clave del servidor y luego la passphrase de la clave SSH de GitHub." -ForegroundColor Yellow
  & ssh -t "$UsuarioServidor@$HostServidor" "bash /opt/produccion/sistema-clase-mundial/scripts/actualizar_servidor.sh"
  if ($LASTEXITCODE -ne 0) { Fallo "La actualizacion del servidor fallo (vea el mensaje de arriba)" }
  Ok "Servidor actualizado: http://${HostServidor}:8280/"
}
if (-not $Mensaje -and -not $Servidor) { Get-Help $PSCommandPath; exit 0 }
