// Informe Power BI : LC_Acondicionado
// Tabla del modelo  : MetaAcondicionado (consulta)
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO PCP.xlsm · Sheet PCP
// .pbix modificado  : 2026-11-05 10:28 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO PCP.xlsm"), null, true),
    PCP_Sheet = Origen{[Item="PCP",Kind="Sheet"]}[Data],
    #"Filas superiores quitadas" = Table.Skip(PCP_Sheet,9),
    #"Encabezados promovidos" = Table.PromoteHeaders(#"Filas superiores quitadas", [PromoteAllScalars=true]),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Encabezados promovidos",{{"Orden
Fabricación", type text}, {"Fecha
Producción", type text}, {"
Item", type text}, {"
Código", type text}, {"
Descripción", type text}, {"Numero
Lote", type text}, {"
Cliente", type text}, {"
Protocolo", type text}, {"Tipo
Solicitud", type text}, {"Cantidad
Programada", type text}, {"Cantidad
Pedida", type text}, {"Cantidad
Ingresada", type text}, {"Cantidad
Pendiente", type text}, {"
Transf.?", type text}, {"Pedido
Número", type text}, {"Fecha 
Entrega", type text}, {"
Estado", type text}, {"
Comentarios", type text}, {"
Periodo", type text}, {"Condición", type text}, {"Fecha de Activación", type text}, {"Rotados", type text}, {"Familia", type text}, {"Subfamilia", type text}, {"Calibre", type text}, {"Descripción Fam.", type text}, {"ACTIVO LOTEO", type text}, {"FECHA. MP", type text}, {"LOTEAR", type text}, {"CANT. E", type text}, {"ENGASTE", type text}, {"CANT. A", type text}, {"ACOND,", type text}, {"ASIG. A", type text}, {"CANT. EN", type text}, {"ENCAJADO", type text}, {"FALTA RECETA", type text}, {"OBSERVACIONES", type text}, {"PT", type text}, {"CONTRAMUESTRA", type text}, {"LOTEADO", type text}, {"DISPENSACIÓN", type text}, {"ETIQUETA", type text}, {"SECADO", type text}, {"1", type text}, {"2", type text}, {"3", type text}, {"4", type text}, {"5", type text}, {"6", type text}, {"7", type text}, {"8", type text}, {"9", type text}, {"10", type text}, {"11", type text}, {"12", type text}, {"13", type text}, {"14", type text}, {"Exportación", type text}}),
    #"Columnas quitadas" = Table.RemoveColumns(#"Tipo cambiado",{"Column60", "Column61"}),
    #"Otras columnas quitadas" = Table.SelectColumns(#"Columnas quitadas",{"Orden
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
Pedida", "Pedido
Número", "ENGASTE", "ACOND,", "ENCAJADO", "FALTA RECETA", "ETIQUETA"}),
    #"Tipo cambiado1" = Table.TransformColumnTypes(#"Otras columnas quitadas",{{"Fecha
Producción", type datetime}, {"ENGASTE", type date}, {"ACOND,", type date}, {"ENCAJADO", type date}, {"FALTA RECETA", type date}, {"ETIQUETA", type date}}),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Tipo cambiado1", {{"Orden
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
Pedida", null}, {"Pedido
Número", null}, {"ENGASTE", null}, {"ACOND,", null}, {"ENCAJADO", null}, {"FALTA RECETA", null}, {"ETIQUETA", null}}),
    #"Columnas con nombre cambiado" = Table.RenameColumns(#"Errores reemplazados",{{"FALTA RECETA", "Fecha Entrega"}}),
    #"Columnas reordenadas" = Table.ReorderColumns(#"Columnas con nombre cambiado",{"Orden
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
Pedida", "Pedido
Número", "ENGASTE", "ACOND,", "ENCAJADO", "ETIQUETA", "Fecha Entrega"}),
    #"Otras columnas quitadas1" = Table.SelectColumns(#"Columnas reordenadas",{"Orden
Fabricación", "
Item", "Tipo
Solicitud", "ACOND,","Cantidad
Programada"}),
    #"Columnas con nombre cambiado1" = Table.RenameColumns(#"Otras columnas quitadas1",{{"Cantidad
Programada", "Cantidad"}}),
    #"Filas filtradas" = Table.SelectRows(#"Columnas con nombre cambiado1", each ([#"ACOND,"] <> null)),
    #"Columnas con nombre cambiado2" = Table.RenameColumns(#"Filas filtradas",{{"Tipo
Solicitud", "TIPOSOLICITUD"}, {"
Item", "CodItem"}, {"Orden
Fabricación", "OrdenFabricacion"}, {"ACOND,", "Fecha"}}),
    #"Agregar columna personalizada" = Table.AddColumn(#"Columnas con nombre cambiado2", "Personalizado", each Int64.From(Text.Combine({Date.ToText([Fecha], "yyyy"), "0", Date.ToText([Fecha], "%M"), Date.ToText([Fecha], "dd")})), Int64.Type),
    #"Columnas quitadas1" = Table.RemoveColumns(#"Agregar columna personalizada",{"Fecha"}),
    #"Columnas con nombre cambiado3" = Table.RenameColumns(#"Columnas quitadas1",{{"Personalizado", "Fecha"}}),
    #"Tipo cambiado2" = Table.TransformColumnTypes(#"Columnas con nombre cambiado3",{{"Cantidad", Int64.Type}})
in
    #"Tipo cambiado2"
