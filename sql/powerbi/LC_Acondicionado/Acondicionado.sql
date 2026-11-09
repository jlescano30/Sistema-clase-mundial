/* Informe Power BI : LC_Acondicionado
   Tabla del modelo  : Acondicionado
   Origen            : Sql.Database("172.168.60.20", "PROD_UNILENE2")  (ERPBD\SQLSERVER = 172.168.60.20)
   .pbix modificado  : 2026-11-05 10:28
   Extraído          : 2026-11-08 con scripts/extraer_queries_pbix.py (pbixray). SQL nativo tal cual, sin cambios.
   SOLO LECTURA: no ejecutar nada que escriba en producción. */

SELECT rc.Fecha,
    OrdenFabricacion,
    rtrim(pl.Item) CodItem,
    im.numerodeparte CodSut,
    rtrim(sf.descripcionlocal) SubFamilia,
    CASE 
        WHEN rd.Actividad='ALU' THEN 'Ensobrado AluPol'
        WHEN rd.Actividad='ENR' THEN 'Enrollado'
        WHEN rd.Actividad='ETI' THEN 'Etiquetado AluPol'
        WHEN rd.Actividad='ENS' THEN 'Ensobrado'
    END Actividad,
    rd.HoraInicio HoraInicioProceso,
    rd.HoraFin HoraFinProceso,
    
    -- Tiempo bruto en segundos
    DATEDIFF(SECOND, rd.HoraInicio, rd.HoraFin) TiempoSegundosBruto,

    -- Variables intermedias para Break
    CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)) HoraInicioBreak,
    DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))) HoraFinBreak,

    -- Variables intermedias para Almuerzo
    CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)) HoraInicioAlmuerzo,
    DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))) HoraFinAlmuerzo,

    -- TiempoSegundos NETO descontando breaks y almuerzos que caigan dentro del proceso
    DATEDIFF(SECOND, rd.HoraInicio, rd.HoraFin)

    -- Descuento Break: solo si el break se superpone con el rango del proceso
    - CASE 
        WHEN it.ValorTexto1 IS NOT NULL
         AND CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)) < CONVERT(TIME, rd.HoraFin)
         AND DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))) > CONVERT(TIME, rd.HoraInicio)
        THEN DATEDIFF(SECOND,
            -- Inicio de intersección: el mayor entre inicio_break e inicio_proceso
            CASE 
                WHEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)) > CONVERT(TIME, rd.HoraInicio)
                THEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))
                ELSE CONVERT(TIME, rd.HoraInicio)
            END,
            -- Fin de intersección: el menor entre fin_break y fin_proceso
            CASE 
                WHEN DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))) < CONVERT(TIME, rd.HoraFin)
                THEN DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)))
                ELSE CONVERT(TIME, rd.HoraFin)
            END
        )
        ELSE 0
    END

    -- Descuento Almuerzo: solo si el almuerzo se superpone con el rango del proceso
    - CASE 
        WHEN it.ValorTexto1 IS NOT NULL
         AND CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)) < CONVERT(TIME, rd.HoraFin)
         AND DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))) > CONVERT(TIME, rd.HoraInicio)
        THEN DATEDIFF(SECOND,
            -- Inicio de intersección
            CASE 
                WHEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)) > CONVERT(TIME, rd.HoraInicio)
                THEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))
                ELSE CONVERT(TIME, rd.HoraInicio)
            END,
            -- Fin de intersección
            CASE 
                WHEN DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))) < CONVERT(TIME, rd.HoraFin)
                THEN DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)))
                ELSE CONVERT(TIME, rd.HoraFin)
            END
        )
        ELSE 0
    END 
    - (ISNULL(Tiempo,0)*60.0)
    
    AS TiempoSegundos,
    case when (CASE 
        WHEN rd.Actividad='ALU' THEN TAD.Ensobrado_Alupol
        WHEN rd.Actividad='ENR' THEN TAD.Enrrollado
        WHEN rd.Actividad='ETI' THEN TAD.Etiquetado_Alupol
        WHEN rd.Actividad='ENS' THEN TAD.Ensobrado
    END)>0
    then 
    
    (DATEDIFF(SECOND, rd.HoraInicio, rd.HoraFin)

    -- Descuento Break: solo si el break se superpone con el rango del proceso
    - CASE 
        WHEN it.ValorTexto1 IS NOT NULL
         AND CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)) < CONVERT(TIME, rd.HoraFin)
         AND DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))) > CONVERT(TIME, rd.HoraInicio)
        THEN DATEDIFF(SECOND,
            -- Inicio de intersección: el mayor entre inicio_break e inicio_proceso
            CASE 
                WHEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)) > CONVERT(TIME, rd.HoraInicio)
                THEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))
                ELSE CONVERT(TIME, rd.HoraInicio)
            END,
            -- Fin de intersección: el menor entre fin_break y fin_proceso
            CASE 
                WHEN DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1))) < CONVERT(TIME, rd.HoraFin)
                THEN DATEADD(MINUTE, it.valorentero1, CONVERT(TIME, SUBSTRING(it.ValorTexto1, 1, CHARINDEX('/', it.ValorTexto1) - 1)))
                ELSE CONVERT(TIME, rd.HoraFin)
            END
        )
        ELSE 0
    END

    -- Descuento Almuerzo: solo si el almuerzo se superpone con el rango del proceso
    - CASE 
        WHEN it.ValorTexto1 IS NOT NULL
         AND CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)) < CONVERT(TIME, rd.HoraFin)
         AND DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))) > CONVERT(TIME, rd.HoraInicio)
        THEN DATEDIFF(SECOND,
            -- Inicio de intersección
            CASE 
                WHEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)) > CONVERT(TIME, rd.HoraInicio)
                THEN CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))
                ELSE CONVERT(TIME, rd.HoraInicio)
            END,
            -- Fin de intersección
            CASE 
                WHEN DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50))) < CONVERT(TIME, rd.HoraFin)
                THEN DATEADD(MINUTE, it.valorentero2, CONVERT(TIME, SUBSTRING(it.ValorTexto1, CHARINDEX('/', it.ValorTexto1) + 1, 50)))
                ELSE CONVERT(TIME, rd.HoraFin)
            END
        )
        ELSE 0
    END 
    - (ISNULL(Tiempo,0)*60.0))*1.0 /
    (CASE 
        WHEN rd.Actividad='ALU' THEN TAD.Ensobrado_Alupol
        WHEN rd.Actividad='ENR' THEN TAD.Enrrollado
        WHEN rd.Actividad='ETI' THEN TAD.Etiquetado_Alupol
        WHEN rd.Actividad='ENS' THEN TAD.Ensobrado
    END) else null end AS CantidadEsperada
    
    ,
    (CASE 
        WHEN rd.Actividad='ALU' THEN TAD.Ensobrado_Alupol
        WHEN rd.Actividad='ENR' THEN TAD.Enrrollado
        WHEN rd.Actividad='ETI' THEN TAD.Etiquetado_Alupol
        WHEN rd.Actividad='ENS' THEN TAD.Ensobrado
    END) velocidad,

    rd.Cantidad,

    rd.Merma,
    CASE 
        WHEN rd.Tipo='MA' THEN 'MANUAL'
        WHEN rd.Tipo='MQ' THEN 'MAQUINA'---20%
    END Tipo,
    rd.Maquina,
    rc.Mesa,
    pm.Persona CodPersona,
    rtrim(pm.NombreCompleto) Persona,
    ISNULL(rd.Descripcion, ib.ValorTexto1) interrupcion,
    rd.Tiempo TiempoInterrumpido
FROM SatelliteCore.dbo.TBDRecordProdDetalle rd WITH (NOLOCK)
LEFT JOIN SatelliteCore.dbo.TBMRecordProdCabecera rc WITH (NOLOCK)
    ON rd.IdRecordProdCabecera = rc.IdRecordProdCabecera
LEFT JOIN PROD_UNILENE2.dbo.EP_PROGRAMACIONLOTE pl WITH (NOLOCK)
    ON cast(pl.NUMEROLOTE as varchar) = cast(rd.OrdenFabricacion as varchar)
LEFT JOIN PROD_UNILENE2.dbo.PersonaMast pm WITH (NOLOCK)
    ON cast(pm.persona as varchar) = cast(rc.Codigo as varchar)
LEFT JOIN SatelliteCore.dbo.TBDConfiguracion it WITH (NOLOCK)
    ON IdConfiguracion = 78 AND Grupo = 'CONFIGURACION_BREAK_ALMUERZO' AND it.id = rc.Break_Almuerzo
LEFT JOIN SatelliteCore.dbo.TBDConfiguracion ib WITH (NOLOCK)
    ON ib.IdConfiguracion = 78 AND ib.Grupo = 'CONFIGURACION_INTERRUPCION' AND ib.id  = rd.Interrupcion
LEFT JOIN PROD_UNILENE2.dbo.WH_ItemMast im WITH (NOLOCK)
    ON rtrim(im.item) = rtrim(pl.item)
LEFT JOIN PROD_UNILENE2.dbo.WH_ClaseSubFamilia sf WITH (NOLOCK)
    ON rtrim(im.SubFamilia) = rtrim(sf.SubFamilia)
    AND rtrim(im.Familia) = rtrim(sf.Familia)
    AND rtrim(im.Linea) = rtrim(sf.Linea)
left join SatelliteCore.dbo.tiemposAcond_Det TAD WITH (NOLOCK)
	on SUBSTRING(TAD.codsutcorto,1,5)=SUBSTRING(im.numerodeparte,3,5)
	and SUBSTRING(TAD.codsutcorto,6,5)=SUBSTRING(im.numerodeparte,8,5)
WHERE rd.Estado != 'E' and isnull(cantidad,0)>0
