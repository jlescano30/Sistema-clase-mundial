// Informe Power BI : Capacidad PCP
// Tabla del modelo  : OperariosPCPSuturas (consulta)
// Lee de           : Web.Contents: https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/Informaci%C3%B3n%20operarios%20PCP%20Suturas.xlsx · Table Tabla1
// .pbix modificado  : 2026-11-03 11:50 · extraído 2026-11-08

let
    Origen = Excel.Workbook(Web.Contents("https://unilene-my.sharepoint.com/personal/desarrollotic_unilene_com/Documents/Compartido_Produccion/Informaci%C3%B3n%20operarios%20PCP%20Suturas.xlsx"), null, true),
    Tabla1_Table = Origen{[Item="Tabla1",Kind="Table"]}[Data],
    #"Texto insertado antes del delimitador" = Table.AddColumn(Tabla1_Table, "Texto antes del delimitador", each Int64.From(Int64.From(Text.AfterDelimiter(Text.From([Fecha], "es-PE"), "/", 1))*10000+ Int64.From(Text.BetweenDelimiters(Text.From([Fecha], "es-PE"), "/", "/"))*100+  Int64.From(Text.BeforeDelimiter(Text.From([Fecha], "es-PE"), "/"))), Int64.Type),
    #"Columnas quitadas" = Table.RemoveColumns(#"Texto insertado antes del delimitador",{"Fecha"}),
    #"Columnas con nombre cambiado" = Table.RenameColumns(#"Columnas quitadas",{{"Texto antes del delimitador", "Fecha"}}),
    #"Tipo cambiado" = Table.TransformColumnTypes(#"Columnas con nombre cambiado",{{"Operarios Services", Int64.Type}, {"Produccion estimada operario dia", Int64.Type}, {"Operarios Nuevos o retirados", Int64.Type}, {"Operarios Services Asistencia", Int64.Type}, {"Horas Trabajadas", Int64.Type}, {"Horas Extras", Int64.Type}})
in
    #"Tipo cambiado"
