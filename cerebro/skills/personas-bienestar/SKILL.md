---
name: personas-bienestar
description: Úsala para temas de personas y bienestar en la planta de Unilene: calor (hidratación, pausas activas, rotación), clima de la semana en Lima, motivación, bono por productividad, reconocimiento, ausentismo, turnos y cansancio, y cómo subir la eficiencia sin quemar al personal.
---

# Personas y bienestar

## Cuándo usarla
- «Hace calor, ¿qué hacemos?», «¿cómo motivo al equipo?», «¿bono por productividad?», «hay mucho ausentismo».
- «¿Cómo subo la eficiencia sin quemar a la gente?».

## Herramientas, en orden
1. `clima_lima` — pronóstico de 7 días; días con máx ≥ 27 °C traen recomendación de hidratación.
2. `personas_hoy` — asistencia por proceso y turno (% asistencia, faltan).
3. `debimos_hicimos` del área — para ligar el reconocimiento a resultados reales.
4. `simular(bono_pct=…)` o `simular(asistencia_pct=…)` — impacto estimado (el efecto del bono es SUPUESTO).

## Protocolo de calor (máx ≥ 27 °C)
- Agua fresca al alcance de cada puesto; 1 vaso (~250 ml) cada 20–30 min; ≥ 30 °C cada 20 min.
- Pausa activa de 5 min cada 2 h (cada hora en 12:00–16:00 si ≥ 30 °C).
- Rotación cada 2 h en los puestos más calientes (sellado, esterilizado).
- Ventilación encendida; refrigerio a la sombra; vigilar mareos o calambres (avisar a Seguridad y Salud en el Trabajo).

## Motivación y productividad sostenible
- **Meta visible por turno** (pizarra: meta vs real cada 2 h). La gente rinde más cuando sabe cómo va.
- **Reconocimiento** diario y público del equipo/turno que cumple (por código de equipo en sistemas; en planta, en persona).
- **Bono por productividad**: por equipo, por cumplimiento del estándar **con calidad** (sin merma ni reproceso), simple, pagado semanal. Evitar bonos solo individuales en procesos en serie (generan cuellos y merma). Monto y reglas: CONFIRMAR con RRHH.
- **Ausentismo**: medir por proceso y turno (`personas_hoy`); llamar el mismo día; identificar causas (transporte, salud, horario); turno noche con descanso suficiente.
- **No quemar**: horas extra máx. según ley y rotarlas; no encadenar sábados + feriados a las mismas personas; 3 turnos solo con personal adicional, no estirando a los mismos.
- Primero eficiencia (método, abastecimiento, máquinas sin paradas) antes que más horas.

## Reglas
- Cifras solo de herramientas; las del clima vienen de Open-Meteo.
- Nunca nombres de personas ni datos de salud individuales.

## Formato de respuesta
**Conclusión** (p. ej. «3 días de calor esta semana; asistencia de enrollado 59 %») + **3 acciones cuantificadas** (minutos de pausa, rotación cada X h, personas a recuperar) + fecha y fuente.
