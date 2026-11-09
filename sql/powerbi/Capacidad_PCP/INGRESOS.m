// Informe Power BI : Capacidad PCP
// Tabla del modelo  : INGRESOS (consulta auxiliar (parámetro M))
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm · Sheet INGRESOS
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/UNIFICADO%20PCP.xlsm"), null, true),
    PCP_Sheet = Origen{[Item="INGRESOS",Kind="Sheet"]}[Data],
    #"Otras columnas quitadas" = Table.SelectColumns(PCP_Sheet,{"Column1", "Column2", "Column3", "Column4", "Column5", "Column6", "Column7", "Column8", "Column9", "Column10", "Column11"}),
    #"Encabezados promovidos" = Table.PromoteHeaders(#"Otras columnas quitadas", [PromoteAllScalars=true]),
    #"Errores reemplazados" = Table.ReplaceErrorValues(#"Encabezados promovidos", {{"FECHA", null}, {"semana", null}, {"MES", null}, {"Ingreso de Operación:", null}, {"Orden
Fabricación", null}, {"CODSUT", null}, {"Descripción:", null}, {"Cantidad", null}, {"Familia", null}, {"Subfamilia", null}, {"TIPO", null}}),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Errores reemplazados",{{"FECHA", type date}, {"semana", Int64.Type}, {"MES", Int64.Type}, {"Cantidad", Int64.Type}, {"TIPO", type text}, {"Subfamilia", type text}, {"Familia", type text}, {"Descripción:", type text}, {"CODSUT", type text}, {"Orden
Fabricación", type text}, {"Ingreso de Operación:", type text}})
in
    #"Tipo cambiado"
