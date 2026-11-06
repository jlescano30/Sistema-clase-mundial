# 11 · Conexión a cada fuente y pestaña «Semana vs programa PCP»

Para: el equipo de Data & Analytics y quien opere la Torre. Credenciales siempre en `.env` (no se versiona), nunca por chat.

## 1. Mapa de fuentes

| Fuente | Qué aporta | Cómo se conecta | Frescura típica |
|---|---|---|---|
| **UNIFICADO PCP.xlsm** (OneDrive desarrollotic › Compartido_Produccion) | Programa por OF y etapa → «debimos»; INGRESOS → acondicionado y PT reales | `scm.sharepoint` (`SCM_SP_PCP_URL`) | cada vez que PCP guarda |
| **cuadro_margenes_mexico ok.xlsx** (sitio ProyectoLicitacin-Mxico) | Mix de la licitación (familia, calibre, 1.ª entrega) | `scm.sharepoint` (`SCM_SP_CUADRO_URL`) | cuando Comercial lo cambia |
| **Hub de Datos** (sitio HubdeDatos › Datos e IA, con subcarpetas) | Asistencia, engaste, pedidos, PT, maestros | `scm.sharepoint` (`SCM_SP_HUB_URL`) o carpeta sincronizada de OneDrive | 1 vez al día (~07–11 h) |
| **LC_Engaste.pbix / LC_Acondicionado.pbix** | Engaste y acondicionado por actividad, SQL directo | `--pbix-engaste` / `--pbix-acond` (archivo descargado del servicio) | cada refresco del informe |
| **Satélite (SatelliteCore) directo** | Engaste oficial por OF, día, turno, máquina, engastador y probador | `scm.satelite`: SP `usp_Satelite_ReporteEngasteDigitador` + `TBMEngasteDigitador` (`SCM_SATELITE_*`) | en cada «Actualizar» |
| **Vistas `torre.*`** (172.168.60.20) | Producción al minuto, todas las áreas | `SCM_VIVO_*` cuando TI cree las vistas | en vivo (caché 5 min) |

## 2. SharePoint: dos modos

Datos de la app de Entra que se usan: **Id. de directorio (inquilino)** → `SCM_TENANT_ID` e **Id. de aplicación (cliente)** → `SCM_CLIENT_ID`. El **Id. de objeto** no se usa para conectarse.

- **Modo usuario (recomendado en la PC):** sin secreto. Inicias sesión una vez con tu cuenta; el token se guarda en `%USERPROFILE%\.scm\msal_cache.json`. En la app: *Autenticación › Permitir flujos de clientes públicos = Sí*; permisos **delegados** `Files.Read.All` y `Sites.Read.All` (solo lectura).
- **Modo app (servidor / job cada 30 min):** `SCM_CLIENT_SECRET` = **Valor** del secreto (no su Id.). Permiso de **aplicación** `Sites.Selected` y que el admin conceda *read* a: HubdeDatos, ProyectoLicitacin-Mxico y el OneDrive de desarrollotic. Recomendación: mover UNIFICADO PCP a un sitio de equipo.

```powershell
.\scripts\conectar_sharepoint.ps1          # revisa .env, login, prueba y descarga
.\scripts\conectar_sharepoint.ps1 -Probar  # solo lista fecha de cada archivo
cd src; python -m scm.sharepoint --resolver "<link>"   # traduce cualquier link a unidad|ruta
```

`--todo` descarga solo lo que cambió (escritura atómica) y convierte **todas las pestañas** de PCP y cuadro en tablas: `data/bronze/sharepoint/<archivo>/<hoja>.parquet` + `_indice.csv` (`scm.hojas`).

## 3. Power BI de Producción como fuente puente

Los dos `.pbix` consultan SQL directo (`SatelliteCore.TBMEngasteDigitador`, `TBMRecordProd*`, `PROD_UNILENE2`). El CSV del Hub se extrae de madrugada y deja corto el último día. Ejemplo, 04/11: Hub de las 09:01 = 76 315; LC_Engaste refrescado a las 10:16 = 114 590. La ingesta toma, por día, la extracción más completa (`pbix.elegir_engaste`) y lo registra en `dim_fuente_engaste_dia`.

Descarga: Power BI Service › informe › *Archivo › Descargar este archivo › con datos*. Se guarda con el mismo nombre en `Sistema Produccion Clase Mundial\`.

**Hallazgo para el dueño del informe:** `MetaEngaste` y `MetaAcondicionado` arman la fecha como `yyyy & "0" & M & dd`. De octubre a diciembre eso da 9 dígitos (202601102), que no cruzan con `Calendario`, así que la meta sale vacía. Corrección: `Date.ToText([Fecha], "yyyyMMdd")`.

## 4. Pestaña «0 · Semana vs programa PCP»

- **Debimos** = Σ *Cantidad Programada* de las OF que la hoja PCP fecha ese día en ENGASTE / ACOND, / ENCAJADO. Es la misma regla de los Power BI. Si PCP re-fecha una OF, esa OF sale del día original.
- **Hicimos** = engaste por OF (Hub o Power BI); acondicionado = ingreso al ERP (INGRESOS); enrollado (Power BI); PT ingresado. El engaste oficial es el de Satélite (SP, día 07:00–06:59).
- **Segmento** por OF según la hoja PCP: **Licitación México** (Birmex / Insomed / Impoexpo), **Otras licitaciones** (canal Licitaciones) y **Regulares** (el resto). Las OF que no están en el PCP se cuentan como regulares y aparecen en `sin_pcp`.
- **Hoy** = en curso; no suma a la brecha.
- Tablas Gold: `fact_semana_dia` (fecha, etapa, segmento, programado, real, brecha, sin_pcp, ritmo_requerido, estado_dia) y `dim_fuente_engaste_dia`.

## 5. Corrida diaria

```powershell
.\scripts\actualizar_torre.ps1            # SharePoint (si hay .env) -> Hub/PCP/cuadro/pbix -> Gold -> HTML
.\scripts\actualizar_torre.ps1 -Servidor  # además http://localhost:8080/torre
```
