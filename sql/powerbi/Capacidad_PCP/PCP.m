// Informe Power BI : Capacidad PCP
// Tabla del modelo  : PCP (consulta)
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm · Sheet PCP
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm"), null, true),
    PCP_Sheet = Origen{[Item="PCP",Kind="Sheet"]}[Data],
    #"Filas superiores quitadas" = Table.Skip(PCP_Sheet,5),
    #"Filas superiores quitadas1" = Table.Skip(#"Filas superiores quitadas",4),
    #"Encabezados promovidos1" = Table.PromoteHeaders(#"Filas superiores quitadas1", [PromoteAllScalars=true]),
    #"Otras columnas quitadas" = Table.SelectColumns(#"Encabezados promovidos1",{"Orden
Fabricación", "Fecha
Producción", "
Item", "
Código", "
Descripción", "Numero
Lote", "
Cliente", "
Protocolo", "Tipo
Solicitud", "Cantidad
Programada", "Cantidad
Pedida", "Cantidad
Ingresada", "Cantidad
Pendiente", "
Transf.?", "Pedido
Número", "Fecha 
Entrega", "
Estado", "
Comentarios", "
Periodo", "Condición", "Fecha de Activación", "Rotados", "Familia", "Subfamilia", "Calibre", "Descripción Fam.", "ACTIVO LOTEO", "FECHA. MP", "LOTEAR", "CANT. E", "ENGASTE", "CANT. A", "ACOND,", "ASIG. A", "CANT. EN", "ENCAJADO", "FALTA RECETA", "OBSERVACIONES", "PT", "CONTRAMUESTRA", "LOTEADO", "DISPENSACIÓN", "ETIQUETA", "SECADO", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "Exportación"}),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Otras columnas quitadas", {{"LOTEAR", null}}),
    #"Errores reemplazados1" = Table.ReplaceErrorValues(#"Errores reemplazados", {{"1", null}, {"2", null}, {"3", null}, {"4", null}, {"5", null}, {"6", null}, {"7", null}, {"8", null}, {"9", null}, {"10", null}, {"11", null}, {"12", null}, {"13", null}, {"14", null}, {"Exportación", null}}),
    #"Valor reemplazado1" = Table.ReplaceValue(#"Errores reemplazados1","F",null,Replacer.ReplaceValue,{"DISPENSACIÓN"}),
    #"Tipo cambiado1" = Table.TransformColumnTypes(#"Valor reemplazado1",{{"Orden
Fabricación", type text}, {"Fecha
Producción", type any}, {"
Item", type text}, {"
Código", type text}, {"
Descripción", type text}, {"Numero
Lote", type text}, {"
Cliente", type text}, {"
Protocolo", type text}, {"Tipo
Solicitud", type text}, {"Cantidad
Programada", Int64.Type}, {"Cantidad
Pedida", Int64.Type}, {"Cantidad
Ingresada", Int64.Type}, {"Cantidad
Pendiente", Int64.Type}, {"
Transf.?", type text}, {"Pedido
Número", type text}, {"Fecha 
Entrega", type text}, {"
Estado", Int64.Type}, {"
Comentarios", type datetime}, {"
Periodo", type text}, {"Condición", type text}, {"Fecha de Activación", type date}, {"Rotados", type text}, {"Familia", type text}, {"Subfamilia", type text}, {"Calibre", Int64.Type}, {"Descripción Fam.", type text}, {"ACTIVO LOTEO", type text}, {"FECHA. MP", type text}, {"LOTEAR", type text}, {"CANT. E", Int64.Type}, {"ENGASTE", type date}, {"CANT. A", Int64.Type}, {"ACOND,", type date}, {"ASIG. A", type text}, {"CANT. EN", Int64.Type}, {"ENCAJADO", type date}, {"FALTA RECETA", type any}, {"OBSERVACIONES", type text}, {"PT", type number}, {"CONTRAMUESTRA", type text}, {"LOTEADO", type text}, {"DISPENSACIÓN", type date}, {"ETIQUETA", type any}, {"SECADO", type date}, {"1", type text}, {"2", type text}, {"3", type text}, {"4", type text}, {"5", type text}, {"6", type text}, {"7", type text}, {"8", type text}, {"9", type text}, {"10", type text}, {"11", type text}, {"12", type text}, {"13", type text}, {"14", type text}, {"Exportación", type text}}),
    #"Valor reemplazado" = Table.ReplaceValue(#"Tipo cambiado1",#date(1904, 12, 15),#date(2022, 12, 15),Replacer.ReplaceValue,{"DISPENSACIÓN"}),
    #"Valor reemplazado2" = Table.ReplaceValue(#"Valor reemplazado","SIN FECHA",null,Replacer.ReplaceValue,{"FALTA RECETA"}),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Valor reemplazado2",{{"Fecha
Producción", type datetime}, {"FALTA RECETA", type date}}),
    #"Filas filtradas" = Table.SelectRows(#"Tipo cambiado", each [#"Orden
Fabricación"] <> "EN PROD"),
    #"Errores reemplazados2" = Table.ReplaceErrorValues(#"Filas filtradas", {{"Orden
Fabricación", null}, {"Fecha
Producción", null}, {"
Item", null}, {"
Código", null}, {"
Descripción", null}, {"Numero
Lote", null}, {"
Cliente", null}, {"
Protocolo", null}, {"Tipo
Solicitud", null}, {"Cantidad
Programada", null}, {"Cantidad
Pedida", null}, {"Cantidad
Ingresada", null}, {"Cantidad
Pendiente", null}, {"
Transf.?", null}, {"Pedido
Número", null}, {"Fecha 
Entrega", null}, {"
Estado", null}, {"
Comentarios", null}, {"
Periodo", null}, {"Condición", null}, {"Fecha de Activación", null}, {"Rotados", null}, {"Familia", null}, {"Subfamilia", null}, {"Calibre", null}, {"Descripción Fam.", null}, {"ACTIVO LOTEO", null}, {"FECHA. MP", null}, {"LOTEAR", null}, {"CANT. E", null}, {"ENGASTE", null}, {"CANT. A", null}, {"ACOND,", null}, {"ASIG. A", null}, {"CANT. EN", null}, {"ENCAJADO", null}, {"FALTA RECETA", null}, {"OBSERVACIONES", null}, {"PT", null}, {"CONTRAMUESTRA", null}, {"LOTEADO", null}, {"DISPENSACIÓN", null}, {"ETIQUETA", null}, {"SECADO", null}, {"1", null}, {"2", null}, {"3", null}, {"4", null}, {"5", null}, {"6", null}, {"7", null}, {"8", null}, {"9", null}, {"10", null}, {"11", null}, {"12", null}, {"13", null}, {"14", null}, {"Exportación", null}}),
    #"Columna combinada insertada" = Table.AddColumn(#"Errores reemplazados2", "Lote", each Text.Combine({[#"Orden
Fabricación"], [#"
Item"], [#"Numero
Lote"]}, "-"), type text),
    #"Consultas combinadas" = Table.NestedJoin(#"Columna combinada insertada", {"Lote"}, Prog_lote, {"ID_Prog_Lote"}, "Prog_lote", JoinKind.LeftOuter),
    #"Se expandió Prog_lote" = Table.ExpandTableColumn(#"Consultas combinadas", "Prog_lote", {"FechaLote"}, {"FechaLote"})
in
    #"Se expandió Prog_lote"
