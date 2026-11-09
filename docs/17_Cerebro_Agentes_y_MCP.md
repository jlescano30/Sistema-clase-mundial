# 17 · Cerebro de agentes y servidor MCP de la Torre

Para: Gerencia General, líderes de área, Data & Analytics y TI.
Fecha: 08/11/2026.
Código:
- `cerebro/`: plugin de skills.
- `src/scm/mcp_torre.py`: servidor MCP.
- `src/scm/clima.py`: clima de Lima.
- `src/scm/agente.py`: asistente del tablero.

## 1. Idea en una frase

Hay un solo «cerebro», que es el método de cada área escrito como skills, y un solo origen de números, que es la Torre.
Lo usan dos tipos de agente:

| Agente | Quién lo usa | Dónde | Números | Método |
|---|---|---|---|---|
| **Asistente del tablero** | Todos (planta, jefes, Gerencia) | `/torre` → «🤖 Asistente» (`POST /api/asistente`) | Herramientas de `scm/agente.py` sobre el Gold | Carga las skills relevantes del `cerebro/` en su prompt |
| **Claude del gerente y de cada líder** | Gerente General y un líder por área | Claude Desktop o Claude Code en su laptop | Servidor MCP `torre-unilene` (`scm/mcp_torre.py`) | Plugin `cerebro-torre` (las mismas skills) |

```
                       ┌──────────── cerebro/ (git, versionado) ─────────────┐
                       │  skills/torre-meta, engaste, probado, …, gerencia   │
                       └──────────┬─────────────────────────────┬────────────┘
                                  │ (system prompt acotado)      │ (plugin / recursos MCP)
 Satélite · ERP · Hub · PCP       ▼                              ▼
   └─► job / ⟳ Actualizar ─► Gold ─► API Torre :8080 ─► MCP torre-unilene :8765 ─► Claude Desktop / Code
                                  └─► /torre  ─► Asistente del tablero (scm.agente)       (gerente y líderes)
```

**Un dueño por área.** Cada líder es dueño de su `SKILL.md`. Propone cambios por pull request y Data & Analytics revisa que no tenga cifras inventadas ni nombres de personas. El Gerente General usa `gerencia-general`.

**Reglas de todos los agentes:**
- Toda cifra sale de una herramienta.
- La respuesta tiene una conclusión en una frase y 3 acciones cuantificadas.
- Se indica la fecha del dato y si es preliminar.
- **Nunca se envían nombres de personas al modelo.** Las tablas `dim_persona`, `fact_real_persona_dia` y `fact_sim_persona_dia` están bloqueadas en el MCP. Además, cualquier clave `nombre*` se elimina de las respuestas.

## 2. Skills: qué responde cada una

| Skill | Preguntas que la disparan | Herramientas MCP (en orden) |
|---|---|---|
| `torre-meta` | ¿Cómo vamos? ¿Llegamos? ¿Cuánto falta? ¿Cuánto por día? | `estado_meta` → `parte_diario` → `recomendaciones` |
| `engaste` | Máquinas, plantas, turnos, estándares, eficiencia, Satélite, ¿qué hago si no cumplo? | `parte_diario` → `debimos_hicimos(engaste)` → `estado_meta` → `simular` → `personas_hoy` |
| `probado` | Probadores, biotensil, digitación, ¿por qué Satélite muestra poco? | `parte_diario` → `debimos_hicimos(probado)` → `personas_hoy` → `simular(turnos=3)` |
| `enrollado-acondicionado` | Real vs meta, personas que faltan, cobertura | `debimos_hicimos(acondicionado)` → `personas_hoy` → `estado_meta` → `backlog_pcp` |
| `sellado-esterilizado` | ¿Es el cuello de botella? Ciclos, calor | `debimos_hicimos(esterilizado)` → `personas_hoy` → `estado_meta` → `clima_lima` |
| `etiquetado-troquelado` | ¿Etiquetado llega? (referencia: 200 mil en 24 h con 21 personas) | `estado_meta` → `personas_hoy` → `debimos_hicimos(etiquetado)` → `backlog_pcp` |
| `producto-terminado` | PT acumulado, falta, requerido por día | `estado_meta` → `debimos_hicimos(producto terminado)` → `backlog_pcp` → `personas_hoy` |
| `gerencia-general` | ¿Llegamos? ¿Qué decido hoy? Feriados 8 y 9/12, bonos, contratar, comprar máquinas, 3 turnos | `estado_meta` → `recomendaciones` → `simular` (base vs decisión) → `personas_hoy` → `backlog_pcp` |
| `simulacion` | ¿Qué pasa si…? L-S, L-D, 3 turnos, máquinas, asistencia, feriados, bono | `simular` (base y luego una palanca a la vez) |
| `personas-bienestar` | Calor, hidratación, pausas, rotación, motivación, bono, ausentismo | `clima_lima` → `personas_hoy` → `debimos_hicimos` → `simular(bono_pct / asistencia_pct)` |
| `materia-prima-backlog` | Stand by, sin MP, control de calidad, por lotear: ¿qué va y qué no? | `backlog_pcp` |
| `datos-fuentes` | ¿De dónde sale el número? Satélite vs Power BI vs Hub vs PCP | `estado_meta` / `parte_diario` (fuente y fecha) → `preguntar_asistente("¿Qué datos faltan?")` |

### Ejemplos de preguntas y respuestas esperadas

Las cifras de estos ejemplos son ilustrativas. Las reales salen siempre de las herramientas.

**Gerente:** «¿Llegamos al 5 de enero?»
> **No al ritmo actual.** Faltan 7,556,390 por engastar. Se necesitan 236,000 por día hábil y el ritmo de los últimos 5 días es 80,000 (34 %).
> 1. Llevar las 40 máquinas de día al estándar: +X por día (`simular` con eficiencia 1.0 frente al caso base).
> 2. Reparar las 5 inoperativas y sumar 6 máquinas a la noche: +Y por día.
> 3. Sábados L-S: +Z al cierre.
>
> No recomiendo comprar máquinas todavía: con 3 turnos y las máquinas actuales la cobertura sube a W %.
> *Dato al 07/11, fuente: Gold.*

**Gerente:** «¿Trabajamos el 8 y 9 de diciembre?»
> Con los dos feriados se suman 2 días de engaste: +N (`simular(feriados_trabajados=[…])` frente al caso base).
> Recomiendo trabajar **solo** en engaste y en el cuello de botella (hoy, esterilizado), con voluntarios y pago según ley (CONFIRMAR con RRHH).
> No convocar a toda la planta: los procesos con cobertura mayor al 100 % no suman producto terminado.

**Líder de engaste:** «¿Cuánto hicimos ayer en la noche?»
> Ayer el turno noche hizo X con N máquinas, que es Z por máquina. El estándar de noche es 2,000 por máquina.
> 1. Sumar M máquinas libres en la noche: +… por día.
> 2. Revisar la digitación pendiente de la noche.
> 3. Asignar OF de México a la noche.

**Líder de sellado:** «Hace calor, ¿qué hago esta semana?»
> `clima_lima` da 3 días con máxima ≥ 27 °C (mar, mié, jue).
> 1. Rotar cada 2 h los puestos de sellado.
> 2. Tomar 1 vaso de agua cada 20–30 min.
> 3. Hacer una pausa activa de 5 min cada 2 h.

**PCP:** «¿Qué no va esta semana?»
> STAND BY: X und en N OF. SIN MP: Y. Por lotear: Z.
> 1. Liberar el stand by de México con Comercial.
> 2. Pedir a Compras la fecha de llegada de MP para las 5 OF más grandes.
> 3. Lotear Z.

## 3. Servidor MCP `torre-unilene`

### Herramientas

| Herramienta | Qué devuelve | Fuente |
|---|---|---|
| `estado_meta()` | Meta 9,064,608; vamos y falta (total, México, regulares, PT); requerido por día hábil; ritmo de 5 días; ayer; semáforo; cuello de botella | `dim_parte_hoy`, `dim_estado_general` |
| `parte_diario(desde?, hasta?)` | El parte del panel; con fechas, el detalle día por día | `dim_parte_hoy`, `fact_parte_diario` (reutiliza `scm.agente.ejecutar`) |
| `debimos_hicimos(area, desde?, hasta?)` | Meta frente a real por día y en total, plan PCP, presentes, días sin dato. Por defecto, los últimos 7 días cerrados (máximo 62) | `fact_ciclo_dia` (área → etapa: probado→ENGASTE, enrollado→ACONDICIONADO, sellado→ESTERILIZADO, etiquetado→ENCAJADO) |
| `personas_hoy()` | Por proceso: asignados, presentes, % de asistencia, und/persona, requeridos, faltan, cobertura. También por turno | `agg_personal_proceso`, `fact_headcount_proceso_turno` |
| `simular(calendario, turnos, maquinas_p1, maquinas_p2, maquinas_noche, asistencia_pct, feriados_trabajados, bono_pct, eficiencia)` | Producción por día, días de trabajo, producible, si cumple, cobertura, brecha, máquinas extra necesarias, supuestos y alertas | `scm.simulacion` si existe; si no, la simulación simple de engaste (ver abajo) |
| `backlog_pcp()` | Foto del PCP (backlog por etapa y canal, Sin MP, Calidad, Por lotear), OF por condición, OF detenidas y qué va y qué no | `config/directorio_pcp.json` y `plan_pcp_of` |
| `recomendaciones()` | Acciones priorizadas con su impacto en und/día y las recomendaciones del parte | `fact_recomendaciones`, `dim_parte_hoy` |
| `clima_lima(dias=7)` | Pronóstico de Lima (máx, mín, sensación, UV, lluvia) y recomendación de hidratación si la máxima es ≥ 27 °C | Open-Meteo, sin API key, timeout de 10 s (`scm/clima.py`) |
| `preguntar_asistente(pregunta)` | La respuesta del asistente del tablero | `POST /api/asistente`; sin API, `scm.agente.responder` local |

**Recursos:** `cerebro://readme` y `cerebro://skills/<nombre>`, con el contenido de cada `SKILL.md`. Sirven en clientes que no cargan plugins.

**De dónde lee:**
1. Primero, la API de la Torre: `SCM_TORRE_URL`, por defecto `http://localhost:8080`. Pide `GET /api/gold/{tabla}` y `POST /api/asistente`, con la cabecera `X-Api-Key: $SCM_API_KEY` si la variable existe. La disponibilidad se revisa con `/api/health` (3 s) y queda en memoria 60 s.
2. Si la API no responde, lee el Gold local (`GoldStore`: `data/gold/gold_scm.xlsx` o SQL según `SCM_GOLD_SOURCE`).

Cada respuesta trae `fuente_datos`.

**Simulación simple de engaste (respaldo).** Se usa mientras no exista `scm/simulacion.py`, que está marcado como TODO en el código.
- **Fórmula:** producción por día = Σ máquinas × estándar por turno × asistencia × eficiencia × (1 + efecto del bono).
- **Estándares por máquina y turno:** P1 2,500; P2 3,500; noche 2,000. Con la configuración estándar suman 141,000 por día.
- **Eficiencia:** si no se indica, se usa la observada, que es el ritmo de 5 días ÷ 141,000.
- **Con 3 turnos:** los turnos 15–23 y 23–07 trabajan con `maquinas_noche` al estándar de noche (SUPUESTO).
- **Bono:** cada 10 % de bono suma 2.5 % de productividad, con tope de 8 % (SUPUESTO, CONFIRMAR con RRHH).
- **Plazo:** se cuenta hasta el fin de engaste (`fin_engaste`, 27/12), sin feriados salvo los que se indiquen como trabajados.
- **Si existe `scm.simulacion.simular`:** la herramienta le pasa los parámetros que su firma acepta. También le pasa `hoy`, `falta` y `fin` si los pide por nombre.

## 4. Instalación paso a paso

### 4.1 Servidor (una vez, Data & Analytics y TI)

```bash
cd /opt/produccion/sistema-clase-mundial
git pull
pip install -e ".[api,ia,mcp]"            # o: pip install "mcp>=1.2"
# .env: SCM_TORRE_URL=http://localhost:8080, SCM_API_KEY=<clave>, SCM_MCP_PORT=8765
cd src && python -m scm.mcp_torre --http --host 0.0.0.0 --port 8765
# → http://<servidor>:8765/mcp
```

**Con Docker.** La imagen ya incluye `mcp` y `cerebro/`. Para levantarlo hay que agregar este servicio a `docker-compose.yml`:

```yaml
  mcp:
    image: scm:latest
    restart: unless-stopped
    env_file: .env
    environment:
      SCM_TORRE_URL: http://api:8080
      TZ: America/Lima
    ports: ["8765:8765"]
    volumes: ["./data:/app/data"]          # respaldo: Gold local si la API no responde
    command: ["python", "-m", "scm.mcp_torre", "--http", "--host", "0.0.0.0", "--port", "8765"]
    depends_on: [api]
```

**Seguridad:**
- Exponer el puerto 8765 solo en la red interna o detrás del mismo proxy (Entra Application Proxy) que la Torre.
- El MCP es de solo lectura.
- Las credenciales de SQL y la `ANTHROPIC_API_KEY` quedan en el `.env` del servidor y nunca en las laptops.

### 4.2 Laptop del gerente o de un líder: Claude Code

```bash
claude plugin marketplace add <URL-git-del-repo>        # o la carpeta local del repo
claude plugin install cerebro-torre@unilene-torre
setx SCM_MCP_URL "http://<servidor>:8765/mcp"           # Windows; reiniciar la terminal
claude                                                  # /mcp debe mostrar torre-unilene conectado
```

El plugin trae `cerebro/.mcp.json`, que conecta el servidor HTTP `torre-unilene` en `${SCM_MCP_URL:-http://localhost:8765/mcp}`.

### 4.3 Laptop del gerente o de un líder: Claude Desktop

Abrir Configuración → Desarrollador → Editar configuración (`claude_desktop_config.json`).

**A) Servidor central por HTTP** (recomendado; Claude Desktop usa el puente `mcp-remote`, que requiere Node.js):

```json
{
  "mcpServers": {
    "torre-unilene": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://<servidor>:8765/mcp"]
    }
  }
}
```

**B) Local por stdio** (laptop con el repo y Python):

```json
{
  "mcpServers": {
    "torre-unilene": {
      "command": "python",
      "args": ["-m", "scm.mcp_torre"],
      "env": {
        "PYTHONPATH": "C:\\Unilene\\Proyectos IA\\sistema-clase-mundial\\src",
        "SCM_TORRE_URL": "http://<servidor>:8080"
      }
    }
  }
}
```

Para las skills en Claude Desktop, ir a Configuración → Capacidades → Skills y subir cada carpeta `cerebro/skills/<nombre>` como .zip. En plan Team/Enterprise, el administrador puede publicarlas para toda la organización. Después, reiniciar Claude Desktop.

### 4.4 Actualizar

| Qué | Cómo |
|---|---|
| Skills (Claude Code) | `claude plugin marketplace update unilene-torre` y `claude plugin update cerebro-torre@unilene-torre`. Subir `version` en `cerebro/.claude-plugin/plugin.json` en cada cambio |
| Skills (Claude Desktop) | Volver a subir las skills cambiadas |
| Servidor MCP | `git pull` y reiniciar el proceso o contenedor `mcp` |
| Asistente del tablero | Relee `cerebro/` automáticamente cuando cambia un `SKILL.md` (se compara el mtime) |

## 5. Cómo probar en local

```bash
cd src
python -m pytest -q ../tests                         # incluye test_mcp_torre.py y test_clima.py (sin red)
python -m scm.clima                                  # pronóstico real de Lima (requiere internet)
python -m scm.mcp_torre                              # stdio: queda esperando un cliente (Ctrl+C para salir)
python -m scm.mcp_torre --http --host 127.0.0.1      # http://127.0.0.1:8765/mcp
npx @modelcontextprotocol/inspector python -m scm.mcp_torre   # MCP Inspector: listar y llamar herramientas
```

En MCP Inspector:
1. Conectar.
2. En **Tools**, llamar `estado_meta` y luego `simular` con `{"calendario": "L-S", "turnos": 3}`.
3. En **Resources**, abrir `cerebro://skills/engaste`.

Con el servidor HTTP, elegir el transporte «Streamable HTTP» y la URL `http://127.0.0.1:8765/mcp`.

Si la API de la Torre no está corriendo, el MCP responde con el Gold local y `fuente_datos` = «Gold local (gold_scm)».

## 6. El asistente del tablero usa el mismo cerebro

`scm/agente.py` arma el system prompt en dos bloques:
1. **Fijo, con caché de prompt:** las reglas de siempre, el índice del cerebro (nombre y descripción de las 12 skills, unos 3,000 caracteres) y la tabla de equivalencias de herramientas. Por ejemplo, `simular` del MCP equivale a `simular_plan` del tablero, y `personas_hoy` equivale a `personas_por_proceso`.
2. **Variable:** las hasta 2 skills más relevantes a la pregunta, por coincidencia de palabras con el nombre y la descripción, dentro de un presupuesto de 7,000 caracteres (unos 2,000 tokens).

También tiene la herramienta nueva `clima_lima`.

Sin `ANTHROPIC_API_KEY`, el comportamiento no cambia: responde `faq_asistente` (reglas).

## 7. Pendientes

- Reemplazar la simulación simple por `scm/simulacion.py` cuando exista. El MCP ya la importa si aparece.
- Validar con Producción las referencias marcadas CONFIRMAR:
  - probadores por turno;
  - 200 mil en 24 h con 21 personas en etiquetado;
  - efecto del bono;
  - supuesto de máquinas en 3 turnos.
- Agregar el servicio `mcp` a `docker-compose.yml` y publicarlo en la red interna o el proxy.
- Definir el dueño de cada skill (tabla en `cerebro/README.md`) y el flujo de PR.
