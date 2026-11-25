# CLAUDE.md — Sistema de Producción Clase Mundial

## Contexto
Torre de control del Proyecto México (licitación 28 M de suturas, 1.ª entrega 5.5 M el 2027-01-05, más 3.3 M regulares).
El cuello de botella modelado es ENGASTE: 45 máquinas, 2 turnos (T1 07–17, HE 17–20, T2 19–05).

## Reglas
- Los números salen de `src/scm/engine.py`. El LLM/agente solo explica; nunca calcula ni inventa cifras.
- Eficiencia = Σcantidad / Σcantidad esperada. Nunca promediar eficiencias.
- No renombrar hojas ni columnas de `inputs_scm.xlsx` ni de `gold_scm.xlsx`: el dashboard y el pipeline las leen por nombre.
- `data/` nunca va a git (nombres de personas). Las pruebas usan datos sintéticos.
- Fuentes de producción en solo lectura: SQL Server 172.168.60.20 (SatelliteCore, PROD_UNILENE2) y Gold en 172.168.60.28 (DWH_DATASET_UNILENE). Credenciales en `.env`.
- Supuestos marcados como SUPUESTO / CONFIRMAR deben verse en el dashboard; no ocultarlos.

## Comandos
- `cd src && python -m scm.ingest --hub --pcp <xlsm> --control <xlsx>` → refresca inputs
- `cd src && python -m scm.run` → regenera `data/gold/gold_scm.xlsx` (incluye ciclo y asesor)
- `cd src && python -m scm.reporte_torre` → Torre de control autocontenida (logo + datos)
- `python -m pytest -q` → pruebas
- App: `cd src && uvicorn scm.api:app --port 8080` → `/` (Torre única; `/torre`, `/detalle`, `/directorio` redirigen), `/pcp`, `/api/resumen`, `/api/tablero` (ver docs/22)
- El asistente (`scm/agente.py`) solo lee el Gold mediante herramientas; nunca escribe ni calcula.

## Skills útiles
`multi-agent-erp` (agente de Teams y optimizador), `forecast-ventas` (pronóstico de asistencia y demanda).
