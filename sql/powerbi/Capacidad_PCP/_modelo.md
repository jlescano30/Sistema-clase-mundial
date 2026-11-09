# Modelo de «Capacidad PCP» (extraído 2026-11-08)

## Tablas

- Asistencia
- Calendario
- Cantidad Días Límite
- Engaste
- Enrollado
- EntregaAlmacen
- EntregaCC
- OperariosPCPSuturas
- OrdFabricacion
- PCP
- Pedidos
- PendientesProduccion
- SeguimietoProduccion
- TipoVenta
- actualizacion
- evolutivoPCP

## Relaciones

| Desde | Hacia | Cardinalidad | Activa |
|---|---|---|---|
| Pedidos[TipoVenta] | TipoVenta[IdTipoVenta] | M:1 | 1 |
| PCP[TipoSolicitud] | TipoVenta[TipoVenta] | M:M | 1 |
| Enrollado[TIPO] | TipoVenta[TipoVenta] | M:M | 1 |
| OrdFabricacion[TipoVenta] | TipoVenta[IdTipoVenta] | M:1 | 1 |
| SeguimietoProduccion[TipoVenta] | TipoVenta[IdTipoVenta] | M:1 | 1 |
| evolutivoPCP[Tipo Solicitud] | TipoVenta[TipoVenta] | M:M | 1 |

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

## Tablas calculadas (DAX)

### Calendario
```dax
SmartCalendarUDF(
        DATE(2026, 1, 1),
        DATE(2028, 12, 31),
        1,      // Año fiscal
        "PE",   // 16 Países
        TRUE(),  // Incluir Feriado
        "ES"
    )
```
### Cantidad Días Límite
```dax
GENERATESERIES(10, 25, 1)
```
