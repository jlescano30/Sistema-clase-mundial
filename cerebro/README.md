# Cerebro de la Torre de Control (plugin `cerebro-torre`)

El «cerebro» es el método de trabajo del asistente de la Torre de Control de Producción de Unilene, escrito como
**skills** (una por área) que cualquier Claude puede usar: el asistente del tablero (`/torre`), Claude Desktop y Claude
Code en la laptop del gerente y de cada líder.

- **Las skills dicen cómo pensar** (qué preguntar, qué herramienta llamar, cómo interpretar, qué recomendar).
- **El servidor MCP `torre-unilene` da los números** (`src/scm/mcp_torre.py`), leídos de la API de la Torre / Gold.
- Regla de oro: **ninguna cifra sale del modelo**; todas salen de una herramienta. Nunca se envían nombres de personas.

## Skills

| Skill | Dueño (área) | Responde |
|---|---|---|
| `torre-meta` | Data & Analytics | ¿Cómo vamos? ¿Cuánto falta? ¿Cuánto por día? |
| `engaste` | Líder de engaste | Máquinas, plantas, turnos, estándares, eficiencia, Satélite, qué hacer si no cumple |
| `probado` | Líder de probado | Probadores, biotensil, digitación, retrasos en Satélite |
| `enrollado-acondicionado` | Líder de acondicionado | Real vs meta, personas, cobertura |
| `sellado-esterilizado` | Líder de sellado/esterilizado | Cuello de botella, ciclos, calor |
| `etiquetado-troquelado` | Líder de etiquetado | 200 mil en 24 h con 21 personas (referencia), cajas y soportes |
| `producto-terminado` | Líder de encajado / almacén | PT acumulado, falta, requerido por día |
| `gerencia-general` | Gerente General | ¿Llegamos? ¿Qué decido hoy? Feriados, bonos, contratar, máquinas, 3 turnos |
| `simulacion` | Data & Analytics | Cómo simular escenarios con `simular` |
| `personas-bienestar` | RRHH / SST | Calor, hidratación, pausas, motivación, bono, ausentismo |
| `materia-prima-backlog` | PCP | Stand by, sin MP, calidad, por lotear: qué va y qué no |
| `datos-fuentes` | Data & Analytics | De dónde sale cada número; Satélite vs Power BI vs Hub vs PCP |

## Buena práctica recomendada

1. **UN servidor MCP central** (`python -m scm.mcp_torre --http` en el servidor de la Torre, puerto 8765). Todos ven los
   mismos números; las credenciales de base de datos quedan en el servidor (`.env`), nunca en las laptops.
2. **UN plugin de skills versionado en git** (esta carpeta). Se instala desde el repositorio y se actualiza con un comando.
3. **Un dueño por área**: cada líder es dueño de su `SKILL.md` (propone cambios por pull request; Data & Analytics revisa
   que no meta cifras inventadas ni nombres). El gerente usa la skill `gerencia-general`.
4. **NO copiar skills sueltas a cada laptop**: se desactualizan, cada uno termina con una versión distinta y nadie sabe cuál
   vale. Siempre instalar el plugin desde git.
5. El asistente del tablero (`scm/agente.py`) carga estas mismas skills: un solo cerebro para el tablero y para Claude.

## Instalación en la laptop de cada líder

### Claude Code (recomendado)
```bash
# 1. Agregar el repositorio como marketplace (git o carpeta local)
claude plugin marketplace add <URL-git-del-repo-sistema-clase-mundial>
#    o:  claude plugin marketplace add "C:\Unilene\Proyectos IA\sistema-clase-mundial"
# 2. Instalar el plugin
claude plugin install cerebro-torre@unilene-torre
# 3. Apuntar al servidor MCP central (si no es localhost)
setx SCM_MCP_URL "http://<servidor-torre>:8765/mcp"
```
El plugin trae `.mcp.json`, que conecta el servidor `torre-unilene` en `${SCM_MCP_URL}` (por defecto
`http://localhost:8765/mcp`). Verificar con `/mcp` y `/plugin` dentro de Claude Code.

Alternativa sin marketplace: copiar la carpeta `cerebro/` y lanzar `claude --plugin-dir ./cerebro`.

### Claude Desktop
1. **MCP**: editar `claude_desktop_config.json` (Configuración → Desarrollador → Editar configuración). Ejemplos en
   `docs/17_Cerebro_Agentes_y_MCP.md` (local por stdio o servidor central por HTTP).
2. **Skills**: Configuración → Capacidades → Skills → subir cada carpeta de `cerebro/skills/<nombre>` como .zip
   (o, en plan Team/Enterprise, que el administrador las publique para toda la organización).
3. Reiniciar Claude Desktop y preguntar: «¿Cómo vamos con la meta?».

## Cómo actualizarlo
- Claude Code: `claude plugin marketplace update unilene-torre` y luego `claude plugin update cerebro-torre@unilene-torre`
  (o desde `/plugin`). Subir `version` en `.claude-plugin/plugin.json` en cada cambio.
- Claude Desktop: volver a subir las skills que cambiaron.
- Servidor MCP: `git pull` en el servidor y reiniciar el servicio `mcp_torre`.

## Cómo escribir o cambiar una skill
- Frontmatter con `name` (igual al nombre de la carpeta) y `description` en español, específica (cuándo dispara).
- Secciones: Cuándo usarla · Herramientas (en orden) · Cómo interpretar · Reglas · Formato de respuesta.
- Respuesta para un líder: **conclusión en 1 frase + 3 acciones cuantificadas** + fecha y fuente.
- Prohibido: cifras de avance escritas en la skill (los estándares de Producción sí, marcados CONFIRMAR si no están
  validados), nombres de personas, credenciales.
