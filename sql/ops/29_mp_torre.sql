/* =====================================================================================
   ops · MATERIA PRIMA DE LAS LÍNEAS SIN LOTE (todos los proyectos) · última carga del job RptTorre_MP
   Servidor 172.168.60.20 · PROD_UNILENE2 · SOLO LECTURA (solo SELECT). Parámetros sin uso.
   Las tablas RptTorre_MP_* las llena el job de SQL Agent sql/jobs/RptTorre_MP_job.sql (misma lógica que
   Query_infoMP_Mex_V2.sql, que usa SP). La Torre solo lee la última carga con Estado OK.
   Una fila por registro, con `tipo` = lineas | detalle | alternos | oc (mismas columnas que los Excel V2 que lee
   scm.datos_torre, en minúsculas). Si las tablas aún no existen, la consulta falla y la Torre usa los Excel de
   SharePoint «0.Datos/MP».
   ===================================================================================== */
-- <parametros>
DECLARE @desde date = '2026-11-01', @hasta date = '2026-11-24';
-- </parametros>
DECLARE @carga datetime = (SELECT MAX(FechaCarga) FROM PROD_UNILENE2.dbo.RptTorre_MP_Carga WITH (NOLOCK) WHERE Estado = 'OK');

SELECT 'lineas' AS tipo, @carga AS fecha_carga, l.Referencia AS referenciaorigen, l.Linea AS lineaorigen, l.Item AS itemorigen,
       l.Falta AS falta, CAST(NULL AS varchar(20)) AS itemcomponente, CAST(NULL AS varchar(250)) AS nombreitemcomponente,
       CAST(NULL AS varchar(50)) AS familiaitemcomponente, CAST(NULL AS decimal(16, 6)) AS cantidadnecesario,
       CAST(NULL AS decimal(16, 6)) AS stockdisponible, CAST(NULL AS varchar(1)) AS tienemp,
       CAST(NULL AS varchar(20)) AS itemalterno, CAST(NULL AS varchar(250)) AS descitemalterno, CAST(NULL AS varchar(10)) AS almacencodigo,
       CAST(NULL AS varchar(20)) AS numeroorden, CAST(NULL AS varchar(250)) AS proveedor, CAST(NULL AS decimal(16, 6)) AS pendienteoc,
       CAST(NULL AS datetime) AS fechallegada
FROM PROD_UNILENE2.dbo.RptTorre_MP_Lineas l WITH (NOLOCK) WHERE l.FechaCarga = @carga
UNION ALL
SELECT 'detalle', @carga, d.Referencia, d.Linea, d.Item, NULL, d.ItemComponente, d.NombreItemComponente, d.FamiliaItemComponente,
       d.CantidadNecesario, d.StockDisponible, d.TieneMP, NULL, NULL, NULL, NULL, NULL, NULL, NULL
FROM PROD_UNILENE2.dbo.RptTorre_MP_Detalle d WITH (NOLOCK) WHERE d.FechaCarga = @carga
UNION ALL
SELECT 'alternos', @carga, NULL, NULL, NULL, NULL, a.ItemComponente, a.DescItemComponente, NULL, NULL, a.StockDisponible, NULL,
       a.ItemAlterno, a.DescItemAlterno, a.AlmacenCodigo, NULL, NULL, NULL, NULL
FROM PROD_UNILENE2.dbo.RptTorre_MP_Alternos a WITH (NOLOCK) WHERE a.FechaCarga = @carga
UNION ALL
SELECT 'oc', @carga, NULL, NULL, NULL, NULL, o.ItemComponente, o.DescItemComponente, NULL, NULL, NULL, NULL,
       o.ItemAlterno, o.DescItemAlterno, NULL, o.NumeroOrden, o.Proveedor, o.PendienteOC, o.FechaLlegada
FROM PROD_UNILENE2.dbo.RptTorre_MP_OC o WITH (NOLOCK) WHERE o.FechaCarga = @carga;
