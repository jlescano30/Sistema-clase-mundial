/* Informe Power BI : LC_Acondicionado
   Tabla del modelo  : Personas
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

select distinct b.persona CodEngastador, rtrim(b.NombreCompleto) Personal FROM SatelliteCore..TBMAsignacionArea A WITH (NOLOCK)
    INNER JOIN PROD_UNILENE2..PersonaMast B WITH (NOLOCK)
        ON B.Persona = A.IdEmpleado
    INNER JOIN SatelliteCore..TBMArea C WITH (NOLOCK)
        ON C.IdArea = A.IdArea
    WHERE 
        A.Estado <> 'I'
        and A.FechaAsignacion >= '2026-04-28'
        AND C.IdCentroProceso = 21
