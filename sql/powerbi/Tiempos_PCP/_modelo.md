# Modelo de «Tiempos PCP» (extraído 2026-11-08)

## Tablas

- AgrupadorActivacionLoteo
- AgrupadorLoteoEntrega
- AgrupadorPedidoActivacion
- AgrupadorPedidoEntrega
- Calendario
- Producto
- SeguimietoProduccion
- TipoVenta

## Relaciones

| Desde | Hacia | Cardinalidad | Activa |
|---|---|---|---|
| SeguimietoProduccion[TipoVenta] | TipoVenta[IdTipoVenta] | M:1 | 1 |
| SeguimietoProduccion[ITEMGENERICO] | Producto[CODITEM] | M:1 | 1 |

## Columnas calculadas (DAX)

### Calendario[Semana Rango]
```dax
VAR FechaActual = Calendario[Date]
VAR InicioSemana = FechaActual - WEEKDAY(FechaActual, 2) + 1
VAR FinSemana = InicioSemana + 6
RETURN
IF(Calendario[SemanaActual]=TRUE(),"semana actual",FORMAT(InicioSemana, "dd/MM/yyyy") & " al " & FORMAT(FinSemana, "dd/MM/yyyy"))
```
### Calendario[Inicio Semana]
```dax
Calendario[Date] - WEEKDAY( Calendario[Date], 2) + 1
```
### SeguimietoProduccion[TMG Activacion Loteo]
```dax
--IF (
--    SeguimietoProduccion[FechaLoteo] = BLANK (),
--    BLANK (),
    IF (
        SeguimietoProduccion[FechaActivacion] = BLANK (),
        BLANK (),
        IF (
            COALESCE(SeguimietoProduccion[FechaLoteo],TODAY()-1) < SeguimietoProduccion[FechaActivacion],
            0,
            DATEDIFF (
                SeguimietoProduccion[FechaActivacion],
                COALESCE(SeguimietoProduccion[FechaLoteo],TODAY()-1),
                DAY
            )
        )
    )
--)
```
### SeguimietoProduccion[Fecha]
```dax
TRUNC(SeguimietoProduccion[FechaPedido])
```
### SeguimietoProduccion[Agrupador Activacion - Loteo]
```dax
IF (
    SeguimietoProduccion[FechaActivacion] = blank(),
    BLANK(),
IF (
    SeguimietoProduccion[TMG Activacion Loteo] = 0,
    "0 días",
    IF (
        SeguimietoProduccion[TMG Activacion Loteo] < 3,
        "1 a 2 días",
        IF (
            SeguimietoProduccion[TMG Activacion Loteo] < 11,
            "3 a 10 días",
            IF ( SeguimietoProduccion[TMG Activacion Loteo] < 21, "11 a 20 días", "20 días a más" )
        )
    )
)
)
```
### SeguimietoProduccion[Id Agrupador Activacion Loteo]
```dax
IF (
    SeguimietoProduccion[FechaActivacion] = BLANK(),
    BLANK(),
IF (
    SeguimietoProduccion[TMG Activacion Loteo] = 0,
    10,
    IF (
        SeguimietoProduccion[TMG Activacion Loteo] < 3,
        12,
        IF (
            SeguimietoProduccion[TMG Activacion Loteo] < 11,
            16,
            IF ( SeguimietoProduccion[TMG Activacion Loteo] < 21, 17, 18 )
        )
    )
)
)
```
### SeguimietoProduccion[TMG Pedido Entrega]
```dax
--IF (
--    SeguimietoProduccion[FechaEntregaAlmacen] = BLANK (),
 --   BLANK (),
    IF (
        COALESCE(SeguimietoProduccion[FechaEntregaAlmacen],TODAY()-1) < SeguimietoProduccion[FechaPedido],
        0,
        DATEDIFF (
            SeguimietoProduccion[FechaPedido],
            COALESCE(SeguimietoProduccion[FechaEntregaAlmacen],TODAY()-1),
            DAY
        )
    )
--)
```
### SeguimietoProduccion[Columna]
```dax
RELATED(Producto[CODITEM])
```
### SeguimietoProduccion[Agrupador Pedido - Entrega]
```dax
--IF (
 --   SeguimietoProduccion[TMG Pedido Entrega] =BLANK(),
 --   BLANK(),
IF (
    SeguimietoProduccion[TMG Pedido Entrega] <11,
    "0 - 10 días",
    IF (
        SeguimietoProduccion[TMG Pedido Entrega] < 16,
        "11 a 15 días",
        IF (
            SeguimietoProduccion[TMG Pedido Entrega] < 21,
            "16 a 20 días","21 días a más" )
        )
    )

--)
```
### SeguimietoProduccion[Id Agrupador Pedido Entrega]
```dax
--IF (
--    SeguimietoProduccion[TMG Pedido Entrega] =BLANK(),
--    BLANK(),
IF (
    SeguimietoProduccion[TMG Pedido Entrega] < 11,
    10,
    IF (
        SeguimietoProduccion[TMG Pedido Entrega] < 16,
        12,
            IF ( SeguimietoProduccion[TMG Pedido Entrega] < 21, 17, 18 )
        )
    )

--)
```
### SeguimietoProduccion[TMG Loteo Entrega]
```dax
IF (
    SeguimietoProduccion[FechaLoteo] = BLANK (),
    BLANK (),
    --IF (
     --   SeguimietoProduccion[FechaEntregaAlmacen] = BLANK (),
     --   BLANK (),
        IF (
            COALESCE(SeguimietoProduccion[FechaEntregaAlmacen],TODAY()-1) < SeguimietoProduccion[FechaLoteo],
            0,
            DATEDIFF (
                SeguimietoProduccion[FechaLoteo],
                COALESCE(SeguimietoProduccion[FechaEntregaAlmacen],TODAY()-1),
                DAY
            )
        )
    )
--)
```
### SeguimietoProduccion[Agrupador Loteo - Entrega]
```dax
IF (
    SeguimietoProduccion[FechaLoteo] = blank(),
    BLANK(),
IF (
    SeguimietoProduccion[TMG Loteo Entrega] < 11,
    "0 - 10 días",
    IF (
        SeguimietoProduccion[TMG Loteo Entrega] < 16,
        "11 a 15 días",
            IF ( SeguimietoProduccion[TMG Loteo Entrega] < 21, "16 a 20 días", "20 días a más" )
        )
    )
)
```
### SeguimietoProduccion[Id Agrupador Loteo Entrega]
```dax
IF (
    SeguimietoProduccion[FechaLoteo] =BLANK(),
    BLANK(),
IF (
    SeguimietoProduccion[TMG Loteo Entrega] < 11,
    10,
    IF (
        SeguimietoProduccion[TMG Loteo Entrega] < 16,
        12,
            IF ( SeguimietoProduccion[TMG Loteo Entrega] < 21, 17, 18 )
        )
    )

)
```
### SeguimietoProduccion[TMG Pedido Activacion]
```dax
--IF (
--    SeguimietoProduccion[FechaActivacion] = BLANK (),
--    BLANK (),
    IF (
        COALESCE(SeguimietoProduccion[FechaActivacion],TODAY()-1) < SeguimietoProduccion[FechaPedido],
        0,
        DATEDIFF (
            SeguimietoProduccion[FechaPedido],
            COALESCE(SeguimietoProduccion[FechaActivacion],TODAY()-1),
            DAY
        )
    )
--)
```
### SeguimietoProduccion[Id Agrupador Pedido Activacion]
```dax
--IF (
--    SeguimietoProduccion[TMG Pedido Activacion] =BLANK(),
--    BLANK(),
IF (
    SeguimietoProduccion[TMG Pedido Activacion] < 11,
    10,
    IF (
        SeguimietoProduccion[TMG Pedido Activacion] < 16,
        12,
            IF ( SeguimietoProduccion[TMG Pedido Activacion] < 21, 17, 18 )
        )
    )

--)
```
### SeguimietoProduccion[Agrupador Pedido - Activacion]
```dax
--IF (
--    SeguimietoProduccion[TMG Pedido Activacion] =BLANK(),
--    BLANK(),
IF (
    SeguimietoProduccion[TMG Pedido Activacion] <11,
    "0 - 10 días",
    IF (
        SeguimietoProduccion[TMG Pedido Activacion] < 16,
        "11 a 15 días",
        IF (
            SeguimietoProduccion[TMG Pedido Activacion] < 21,
            "16 a 20 días","21 días a más" )
        )
    )

--)
```
### SeguimietoProduccion[FechaAct]
```dax
TRUNC(SeguimietoProduccion[FechaActivacion])
```
### SeguimietoProduccion[FechaLot]
```dax
TRUNC(SeguimietoProduccion[FechaLoteo])
```
### SeguimietoProduccion[FechaEntreg]
```dax
TRUNC(SeguimietoProduccion[FechaEntregaAlmacen])
```

## Tablas calculadas (DAX)

### Calendario
```dax
SmartCalendarUDF(
        DATE(2024, 1, 1),
        TODAY()+1,
        1,      // Año fiscal
        "PE",   // 16 Países
        TRUE(),  // Incluir Feriado
        "ES"
    )
```
### AgrupadorActivacionLoteo
```dax
SUMMARIZE (
    FILTER (
        SeguimietoProduccion,
        SeguimietoProduccion[Id Agrupador Activacion Loteo] <> BLANK ()
    ),
    SeguimietoProduccion[Id Agrupador Activacion Loteo],
    SeguimietoProduccion[Agrupador Activacion - Loteo],
    "cantidad", COUNTROWS ( SeguimietoProduccion )
)
```
### AgrupadorPedidoEntrega
```dax
SUMMARIZE (
    FILTER (
        SeguimietoProduccion,
        SeguimietoProduccion[Agrupador Pedido - Entrega] <> BLANK ()
    ),
    SeguimietoProduccion[Id Agrupador Pedido Entrega],
    SeguimietoProduccion[Agrupador Pedido - Entrega],
    "cantidad", COUNTROWS ( SeguimietoProduccion )
)
```
### AgrupadorLoteoEntrega
```dax
SUMMARIZE(FILTER(SeguimietoProduccion,SeguimietoProduccion[Agrupador Loteo - Entrega]<>BLANK()),SeguimietoProduccion[Id Agrupador Loteo Entrega],SeguimietoProduccion[Agrupador Loteo - Entrega],"cantidad",COUNTROWS(SeguimietoProduccion))
```
### AgrupadorPedidoActivacion
```dax
SUMMARIZE (
    FILTER (
        SeguimietoProduccion,
        SeguimietoProduccion[Agrupador Pedido - Activacion] <> BLANK ()
    ),
    SeguimietoProduccion[Id Agrupador Pedido Activacion],
    SeguimietoProduccion[Agrupador Pedido - Activacion],
    "cantidad", COUNTROWS ( SeguimietoProduccion )
)
```
