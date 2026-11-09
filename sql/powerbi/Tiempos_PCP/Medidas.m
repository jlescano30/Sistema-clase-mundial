// Informe Power BI : Tiempos PCP
// Tabla del modelo  : Medidas (consulta)
// Lee de           : tabla vacía embebida (contenedor de medidas)
// .pbix modificado  : 2026-11-08 12:21 · extraído 2026-11-08

let
    Origen = Table.FromRows(Json.Document(Binary.Decompress(Binary.FromText("i44FAA==", BinaryEncoding.Base64), Compression.Deflate)), let _t = ((type nullable text) meta [Serialized.Text = true]) in type table [Columna1 = _t]),
    #"Columnas quitadas" = Table.RemoveColumns(Origen,{"Columna1"})
in
    #"Columnas quitadas"
