# Modelo de «LC_Acondicionado» (extraído 2026-11-08)

## Tablas

- Acondicionado
- Actualizacion
- Asistencia
- Calendario
- Grupo de cálculo
- Item
- Medidas
- MetaAcondicionado
- Personas

## Relaciones

| Desde | Hacia | Cardinalidad | Activa |
|---|---|---|---|
| Asistencia[Persona] | Personas[CodEngastador] | M:1 | 1 |
| Acondicionado[CodPersona] | Personas[CodEngastador] | M:1 | 1 |
| Acondicionado[CodItem] | Item[CodItem] | M:1 | 1 |
| MetaAcondicionado[CodItem] | Item[CodItem] | M:1 | 1 |

## Columnas calculadas (DAX)

### Calendario[Fecha]
```dax
int(FORMAT(Calendario[Date],"yyyymmdd"))
```
### Calendario[AñoNum]
```dax
YEAR(Calendario[Date])
```
### Calendario[Año]
```dax
IF(Calendario[AñoNum]=YEAR(TODAY()),"Año actual",FORMAT(Calendario[Date],"yyyy"))
```
### Calendario[Hoy]
```dax
[Date] = TODAY()
```
### Calendario[Ayer]
```dax
[Date] = TODAY() - 1
```
### Calendario[MesActual]
```dax
YEAR([Date]) = YEAR(TODAY()) && MONTH([Date]) = MONTH(TODAY())
```
### Calendario[MesAnterior]
```dax
VAR PrevMonth = EOMONTH(TODAY(), -1)
			                RETURN YEAR([Date]) = YEAR(PrevMonth) && MONTH([Date]) = MONTH(PrevMonth)
```
### Calendario[Dia]
```dax
IF(Calendario[Date]=TODAY(),"Hoy",IF(Calendario[Date]=TODAY()-1,"Ayer",FORMAT(Calendario[Date],"dd/mm/yyyy")))
```
### Calendario[Fin de Semana]
```dax
NOT WEEKDAY([Date]) =1
```
### Calendario[esFuturo]
```dax
Calendario[Date]>TODAY()
```
### Calendario[Periodonum]
```dax
int(FORMAT(Calendario[Date],"yyyymm"))
```
### Calendario[Periodo]
```dax
IF(Calendario[MesActual]=TRUE(),"Mes actual",IF(Calendario[MesAnterior],"Mes anterior", FORMAT(Calendario[Date],"mmm yyyy")))
```

## Tablas calculadas (DAX)

### Calendario
```dax
CALENDAR("21/05/2026","31/12/2026")
```
