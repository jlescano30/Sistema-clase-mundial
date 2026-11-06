# 13 · Satélite directo y botón «Actualizar»

Para: el equipo de Data & Analytics y TI, que operan la Torre. Las credenciales van solo en `.env`, que no se versiona.

## 1. Qué cambió

- **Grafana deja de usarse.** Se eliminaron `scm/grafana.py` y su token.
- **El engaste sale directo de Satélite (SatelliteCore, 172.168.60.20) en cada actualización,** con dos lecturas de solo lectura sobre una misma conexión:

| Lectura | Qué trae | Para qué |
|---|---|---|
| `EXEC dbo.usp_Satelite_ReporteEngasteDigitador @FechaInicio, @FechaFin, 'T'` | Cifra oficial por OF y día, con número de parte, familia, hebra y calibre | Totales del día; es la misma cifra que muestra Satélite |
| `SELECT … FROM dbo.TBMEngasteDigitador` con el mismo filtro (`Estado='R'`, día = `FechaInicio − 7 h`) | Hora de inicio y fin, máquina de engaste, código de engastador, probador y máquina de probado | Turno día/noche, máquinas en uso, personas, probadores |

El detalle se limita a las OF que devuelve el SP, así el total cuadra con el SP. Si el usuario solo tiene EXECUTE (sin SELECT), se usa la cifra del SP sin turno ni máquina, y la corrida lo avisa.

**El día de Satélite va de 07:00 a 06:59.** Lo que se digita antes de las 07:00 cae en el día anterior, igual que en Satélite. Por eso:
- el turno noche (19:00–06:59) se cuenta en el día en que empezó;
- el turno día va de 07:00 a 18:59.

**Satélite manda sobre las demás fuentes.**
- En los días que trae el SP, reemplaza al CSV del Hub y al Power BI.
- `Reales_Validados.csv` ya no corrige el engaste de esos días; queda para correcciones manuales de otras operaciones.

## 2. Una sola corrida: `python -m scm.actualizar`

La usan el botón de la app, el script de la PC y el job del servidor:

1. SharePoint, si hay sesión o secreto: descarga PCP, cuadro y Hub.
2. Ingesta: Hub, PCP, cuadro, Power BI (si está) y Satélite (`--satelite`, desde `SCM_SATELITE_DESDE`).
3. Gold: `scm.run`.
4. HTML autocontenidos: `Torre_Control_Diaria.html` y `data/gold/directorio.html`.

| Dónde | Cómo |
|---|---|
| PC | `.\scripts\actualizar_torre.ps1`. Con `-Servidor` levanta además `http://localhost:8080/torre` y `/directorio` |
| Servidor | `job_torre.sh` cada `SCM_JOB_MINUTOS` (30 por defecto), de 06:00 a 22:00 |
| App | Botón **⟳ Actualizar**: `POST /api/actualizar` corre en segundo plano (1–2 min). `GET /api/actualizar` muestra el avance. Al terminar, la Torre recarga los datos |

En el HTML autocontenido (archivo abierto desde la carpeta) el botón no puede consultar SQL: avisa que se abra la app o se ejecute el script.

Si `SCM_API_KEY` está definida y no hay proxy de Entra, el botón pide la clave una vez por sesión.

## 3. Configuración

```ini
SCM_SATELITE_SERVER=172.168.60.20
SCM_SATELITE_DATABASE=SatelliteCore
SCM_SATELITE_USER=          # si se deja vacío usa SCM_VIVO_USER
SCM_SATELITE_PASSWORD=      # si se deja vacío usa SCM_VIVO_PASSWORD
SCM_SATELITE_DESDE=2026-10-01
```

- **Driver ODBC:** se elige solo (el 18 en Docker, el 17 o 18 en Windows); `SCM_SQL_DRIVER` lo fuerza.
- **Permisos mínimos para el DBA:** `sql/satelite/permisos.sql`. Recomendación: un usuario propio `torre_lector`, en lugar de reutilizar `usrData`.
- **Consulta de detalle:** `sql/satelite/engaste_detalle.sql`.

Para probar la conexión:

```powershell
cd src; python -m scm.satelite --probar                       # total por día de los últimos 7 días
python -m scm.satelite --desde 2026-11-02 --hasta 2026-11-05
```

## 4. Lectura del 06/11/2026

| Día de Satélite | Engaste |
|---|---|
| 01/11 (noche del domingo) | 13 095 |
| 02/11 | 85 001 |
| 03/11 | 109 454 |
| 04/11 | 108 430 |
| 05/11 | 76 296 (incluye lo digitado del turno noche hasta las 06:59 del 06/11) |

**Diferencias con el CSV del Hub (día calendario):** se deben al corte de las 07:00. La madrugada pasa al día anterior.

## 5. Probar en la PC (Windows)

```powershell
cd "C:\Unilene\Proyectos IA\sistema-clase-mundial"
# 1. Dependencias (una vez)
python -m pip install -e ".[api,lakehouse,sharepoint]"
# 2. Pruebas automáticas
cd src; python -m pytest -q ..\tests; cd ..
# 3. Conexión a Satélite (solo lectura)
cd src; python -m scm.satelite --probar; cd ..
# 4. Actualización completa y app con el botón «Actualizar»
.\scripts\actualizar_torre.ps1 -Servidor
```

En `http://localhost:8080/torre`:
1. Pulse **⟳ Actualizar**. El botón muestra los segundos mientras corre.
2. Al terminar, la Torre recarga los datos.

Además:
- `http://localhost:8080/directorio` muestra la página del Directorio.
- `http://localhost:8080/api/actualizar` muestra el estado de la última corrida.

## 6. Producción (Ubuntu, Docker)

```bash
cd /opt/produccion/sistema-clase-mundial
git pull origin main
bash scripts/deploy_rapido.sh     # valida .env, la red a Satélite (1433) y la imagen; levanta api + job
```

- **`.env` del servidor:** `SCM_SATELITE_USER` y `SCM_SATELITE_PASSWORD` (o `SCM_VIVO_*`), `SCM_DATOS_HOST`, `SCM_API_KEY`.
- **Carpeta de datos `/datos`:** PCP, cuadro, Hub y reporte de asignación.
- **Red:** el servidor debe llegar a 172.168.60.20:1433.
- **Contenedores:** la API y el job comparten `data/`; el candado `data/.actualizar.lock` evita dos corridas a la vez.
