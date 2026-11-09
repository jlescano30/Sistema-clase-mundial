// Capacidad PCP · Enrollado (2): pasos M completos
let
    Origen = Sql.Database("ERPBD\SQLSERVER", "SatelliteCore", [Query="SELECT [FechaProduccion] Fecha
      ,[OrdenFabricacion]
      ,[Cantidad]-[MermaSobre] Cantidad
  FROM [SatelliteCore].[dbo].[TBMAcondicionadoDigitador] with (nolocK)
  where estado!='E'"]),
    #"Tipo cambiado" = Table.TransformColumnTypes(Origen,{{"Fecha", type date}}),
    #"Columnas con nombre cambiado" = Table.RenameColumns(#"Tipo cambiado",{{"Fecha", "FECHA"}, {"OrdenFabricacion", "ORDEN FABRICACION"}, {"Cantidad", "CANTIDAD"}})
in
    #"Columnas con nombre cambiado"
