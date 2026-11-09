// Informe Power BI : Capacidad PCP
// Tabla del modelo  : Sin MP (consulta auxiliar (parámetro M))
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm · Sheet SIN MP
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm"), null, true),
    PCP_Sheet = Origen{[Item="SIN MP",Kind="Sheet"]}[Data],
    #"Otras columnas quitadas" = Table.SelectColumns(PCP_Sheet,{"Column1", "Column2", "Column3", "Column4", "Column5", "Column6", "Column7", "Column8", "Column9", "Column10", "Column11", "Column12", "Column13", "Column14", "Column15", "Column16", "Column17", "Column18", "Column19", "Column20"}),
    #"Encabezados promovidos" = Table.PromoteHeaders(#"Otras columnas quitadas", [PromoteAllScalars=true]),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Encabezados promovidos",{{"Tipo", type text}, {"Cod Cliente", type text}, {"Cliente", type text}, {"Nro Pedido", type text}, {"Item", type text}, {"Descripción", type text}, {"Item Componente", type text}, {"Item MP", type text}, {"Unidad", type text}, {"Tiene MP", type text}, {"Proveedor", type text}, {"F. Pedido", type date}, {"C. Pedida", Int64.Type}, {"Contramuestra", Int64.Type}, {"C. Requerida", Int64.Type}, {"S. Disponible", Int64.Type}, {"S. Actual", Int64.Type}, {"S. Ctrl Calidad", Int64.Type}, {"S. Aduanas", Int64.Type}, {"Cnt. OC", Int64.Type}}),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Tipo cambiado", {{"Tipo", null}, {"Cod Cliente", null}, {"Cliente", null}, {"F. Pedido", null}, {"Nro Pedido", null}, {"Item", null}, {"Descripción", null}, {"C. Pedida", null}, {"Contramuestra", null}, {"Item Componente", null}, {"Item MP", null}, {"Unidad", null}, {"C. Requerida", null}, {"S. Disponible", null}, {"Tiene MP", null}, {"S. Actual", null}, {"S. Ctrl Calidad", null}, {"S. Aduanas", null}, {"Cnt. OC", null}, {"Proveedor", null}})
in
    #"Errores reemplazados"
