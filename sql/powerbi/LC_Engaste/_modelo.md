# Modelo de «LC_Engaste» (extraído 2026-11-08)

## Tablas

- Actualizacion
- Asistencia
- BonoEngaste
- Calendario
- Engastador
- Engaste
- Grupo de cálculo
- Item
- MermaEngaste
- MetaEngaste

## Relaciones

| Desde | Hacia | Cardinalidad | Activa |
|---|---|---|---|
| Asistencia[Persona] | Engastador[CodEngastador] | M:1 | 1 |
| Engaste[CodEngastador] | Engastador[CodEngastador] | M:1 | 1 |
| Engaste[CodItem] | Item[CodItem] | M:1 | 1 |
| MermaEngaste[CodItem] | Item[CodItem] | M:1 | 1 |
| MermaEngaste[CodPersona] | Engastador[CodEngastador] | M:1 | 1 |
| BonoEngaste[CodEngastador] | Engastador[CodEngastador] | M:1 | 1 |
| BonoEngaste[Item] | Item[CodItem] | M:1 | 1 |
| MetaEngaste[CodItem] | Item[CodItem] | M:1 | 1 |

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
### Calendario[Periodo]
```dax
INT(FORMAT(Calendario[Date],"yyyymm"))
```
### Calendario[Mes]
```dax
IF(Calendario[MesActual]=TRUE(),"Mes actual",FORMAT(Calendario[Date],"mmmm yyyy"))
```

## Tablas calculadas (DAX)

### Calendario
```dax
CALENDAR("28/04/2026","31/12/2026")
```
