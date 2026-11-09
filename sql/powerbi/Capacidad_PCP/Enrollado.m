// Informe Power BI : Capacidad PCP
// Tabla del modelo  : Enrollado (consulta)
// Lee de           : File.Contents: \\172.168.20.23\CompartidoProdLogi\CARPETAS\NUEVO INGRESOS DIARIOS\INGRESO UNIFICADO AE.xlsm · Table Tabla4 · Table.Combine (anexa otras consultas)
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(File.Contents("\\172.168.20.23\CompartidoProdLogi\CARPETAS\NUEVO INGRESOS DIARIOS\INGRESO UNIFICADO AE.xlsm"), null, true),
    Tabla4_Table = Origen{[Item="Tabla4",Kind="Table"]}[Data],
    #"Filas filtradas" = Table.SelectRows(Tabla4_Table, each ([INGRESO DE OPERACIÓN] = "ACONDICIONADO")),
    #"Otras columnas quitadas" = Table.SelectColumns(#"Filas filtradas",{"FECHA", "ORDEN FABRICACION", "CODSUT", "CANTIDAD", "TIPO", "CODPERSONA", "NOMBRE PERSONA", "PROCESO"}),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Otras columnas quitadas",{{"FECHA", type date}, {"ORDEN FABRICACION", type text}, {"CODSUT", type text}, {"TIPO", type text}, {"NOMBRE PERSONA", type text}, {"PROCESO", type text}, {"CANTIDAD", Int64.Type}, {"CODPERSONA", Int64.Type}}),
    #"Texto en mayúsculas" = Table.TransformColumns(#"Tipo cambiado",{{"ORDEN FABRICACION", Text.Upper, type text}}),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Texto en mayúsculas", {{"FECHA", null}, {"ORDEN FABRICACION", null}, {"CODSUT", null}, {"CANTIDAD", null}, {"TIPO", null}, {"CODPERSONA", null}, {"NOMBRE PERSONA", null}, {"PROCESO", null}}),
    #"Filas filtradas1" = Table.SelectRows(#"Errores reemplazados", each ([PROCESO] = "SELLADO")),
    #"Filas filtradas2" = Table.SelectRows(#"Filas filtradas1", each [FECHA] < #date(2026, 5, 18)),
    #"Otras columnas quitadas1" = Table.SelectColumns(#"Filas filtradas2",{"FECHA", "ORDEN FABRICACION", "CANTIDAD", "TIPO"}),
    #"Consulta anexada" = Table.Combine({#"Otras columnas quitadas1", #"Enrollado (2)"})
in
    #"Consulta anexada"
