// Informe Power BI : Capacidad PCP
// Tabla del modelo  : evolutivoPCP (consulta)
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm · Sheet evol
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm"), null, true),
    PCP_Sheet = Origen{[Item="evol",Kind="Sheet"]}[Data],
    #"Encabezados promovidos" = Table.PromoteHeaders(PCP_Sheet, [PromoteAllScalars=true]),
    #"Filas filtradas1" = Table.SelectRows(#"Encabezados promovidos", each ([ENGASTE] = "Control de calidad" or [ENGASTE] = "En proceso de fab." or [ENGASTE] = "PT Abril" or [ENGASTE] = "PT Marzo" or [ENGASTE] = "SIN MP" or [ENGASTE] = "Total de pedido" or [ENGASTE] = "X LOTEAR")),
    #"Personalizada agregada" = Table.AddColumn(#"Filas filtradas1", "Proceso", each if Text.Contains([ENGASTE],"PT ") then "Entrega Almacen" else [ENGASTE]),
    #"Columnas quitadas" = Table.RemoveColumns(#"Personalizada agregada",{"TOTAL ENGASTE", "ENGASTE"}),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Columnas quitadas", {{"Compra Directa", 0}, {"Exportación", 0}, {"Licitaciones", 0}, {"Stock Permanente", 0}, {"Venta Muestra", 0}, {"Venta Horizontal", 0}, {"total", 0}}),
    #"Otras columnas quitadas" = Table.SelectColumns(#"Errores reemplazados",{"Compra Directa", "Exportación", "Stock Permanente", "Licitaciones", "Venta Muestra", "Venta Horizontal", "total","Proceso", "Fecha "}),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Otras columnas quitadas",{{"Compra Directa", Int64.Type}, {"Exportación", Int64.Type}, {"Stock Permanente", Int64.Type}, {"Licitaciones", Int64.Type}, {"Venta Muestra", Int64.Type}, {"Venta Horizontal", Int64.Type}, {"total", Int64.Type}, {"Fecha ", type date}}),
    #"Otras columnas con anulación de dinamización" = Table.UnpivotOtherColumns(#"Tipo cambiado", {"Fecha ","Proceso"}, "Tipo Solicitud", "Pendiente Produccion"),
    #"Tipo cambiado1" = Table.TransformColumnTypes(#"Otras columnas con anulación de dinamización",{{"Proceso", type text}})
in
    #"Tipo cambiado1"
