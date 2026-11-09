/* Informe Power BI : LC_Acondicionado
   Tabla del modelo  : Asistencia
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT
    AB.FechaKey AS Fecha,
    AB.NombreArea AS Descripcion,
    AB.Persona,

    COUNT(1) AS Total,

    SUM(F.Asistio) AS Asistio,

    CASE 
        WHEN 
            SUM(F.Permiso) + SUM(F.Licencia) + SUM(F.Vacacion)
            =
            COUNT(1) - SUM(F.Asistio)
        THEN 0
        ELSE COUNT(1) - SUM(F.Asistio)
    END AS Falto,

    SUM(F.Permiso) + SUM(F.Licencia) AS Permisos,

    SUM(F.Vacacion) AS Vacaciones,

    COUNT(1)
        - SUM(F.Asistio)
        - SUM(F.Permiso)
        - SUM(F.Licencia)
        - SUM(F.Vacacion) AS Injustificados

FROM
(
    SELECT
        FechaDia = CONVERT(DATE, A.FechaAsignacion),
        FechaKey = CONVERT(INT, CONVERT(CHAR(8), A.FechaAsignacion, 112)),
        C.NombreArea,
        A.IdEmpleado,
        B.Persona
    FROM SatelliteCore..TBMAsignacionArea A WITH (NOLOCK)
    INNER JOIN PROD_UNILENE2..PersonaMast B WITH (NOLOCK)
        ON B.Persona = A.IdEmpleado
    INNER JOIN SatelliteCore..TBMArea C WITH (NOLOCK)
        ON C.IdArea = A.IdArea
    WHERE 
        A.Estado <> 'I'
        AND A.FechaAsignacion >= '20260429'
        AND C.IdCentroProceso = 21
) AB

CROSS APPLY
(
    SELECT
        Asistio =
            CASE 
                WHEN EXISTS
                (
                    SELECT 1
                    FROM PROD_UNILENE2..AS_MarcaDMS M WITH (NOLOCK)
                    INNER JOIN PROD_UNILENE2..PersonaMast PM WITH (NOLOCK)
                        ON PM.Documento = M.Empleado
                    WHERE 
                        PM.Persona = AB.IdEmpleado
                        AND M.Fecha >= AB.FechaDia
                        AND M.Fecha < DATEADD(DAY, 1, AB.FechaDia)
                )
                THEN 1 ELSE 0
            END,

        Permiso =
            CASE 
                WHEN EXISTS
                (
                    SELECT 1
                    FROM PROD_UNILENE2..AS_AsistenciaDiaria AD WITH (NOLOCK)
                    INNER JOIN PROD_UNILENE2..EmpleadoMast EM WITH (NOLOCK)
                        ON EM.Empleado = AD.Empleado
                    INNER JOIN PROD_UNILENE2..AS_ConceptoAcceso CA WITH (NOLOCK)
                        ON CA.ConceptoAcceso = AD.ConceptoAcceso
                    WHERE 
                        AD.Empleado = AB.IdEmpleado
                        AND EM.CompaniaSocio = '01000000'
                        AND EM.TipoPlanilla IN ('EM', 'OB', 'PR')
                        AND AD.Fecha >= AB.FechaDia
                        AND AD.Fecha < DATEADD(DAY, 1, AB.FechaDia)
                        AND CA.ConceptoAccesoSistema IN ('FALT', 'PERM')
                        AND AD.ConceptoAcceso IN ('01', '14', '22', '24', 'SUBS')
                )
                THEN 1 ELSE 0
            END,

        Vacacion =
            CASE 
                WHEN EXISTS
                (
                    SELECT 1
                    FROM PROD_UNILENE2..PR_VacacionUtilizacion V WITH (NOLOCK)
                    WHERE 
                        V.Empleado = AB.IdEmpleado
                        AND V.CompaniaSocio = '01000000'
                        AND V.FechaInicio < DATEADD(DAY, 1, AB.FechaDia)
                        AND V.FechaFin >= AB.FechaDia
                )
                THEN 1 ELSE 0
            END,

        Licencia =
            CASE 
                WHEN EXISTS
                (
                    SELECT 1
                    FROM PROD_UNILENE2..HR_Licencias L WITH (NOLOCK)
                    WHERE 
                        L.Empleado = AB.IdEmpleado
                        AND L.CompanyOwner = '01000000'
                        AND L.FechaInicio < DATEADD(DAY, 1, AB.FechaDia)
                        AND L.FechaFinal >= AB.FechaDia
                )
                THEN 1 ELSE 0
            END
) F

GROUP BY
    AB.FechaKey,
    AB.NombreArea,
    AB.Persona;
