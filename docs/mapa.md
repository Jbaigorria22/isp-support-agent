# Mapa del proyecto, en castellano

Documento de orientación. No explica cómo funciona cada librería: explica
**qué hace el sistema, qué archivo hace cada cosa, y en qué orden**.

---

## 1. Qué es esto, en una frase

Un sistema que atiende por chat a clientes de un proveedor de internet
(FiberLab, inventado), hace el diagnóstico técnico que haría un operador de
nivel 1, y después resuelve el problema o lo deriva a nivel 2 con el
diagnóstico ya hecho.

Es, básicamente, el trabajo que hacías en el call center, automatizado.

---

## 2. La conversación que ya tuviste, paso a paso

Esto es lo que pasó realmente cuando corriste el agente:

| # | En la pantalla | Qué archivo lo hizo | Qué hizo |
|---|---|---|---|
| 1 | "Hola, necesito tu número de cliente..." | `agent/graph.py`, nodo `start` | Escribió el saludo y puso los contadores en cero |
| 2 | Vos escribiste `C1002 137` | `agent/graph.py`, nodo `ask` | Se detuvo a esperarte y guardó tu respuesta |
| 3 | (invisible) sacó `C1002` y `137` del texto | `agent/brain.py` → `RuleBrain.extract_identity` | Buscó el patrón con expresiones regulares |
| 4 | (invisible) comprobó la identidad | `agent/toolbox.py` → `mcp_server.py` → `tools.py` → la base | Preguntó a la base si C1002 tiene documento 137 |
| 5 | "¡Gracias, Bruno!" | `graph.py`, nodo `verify` | Guardó el token de sesión y pidió el problema |
| 6 | Vos escribiste "no tengo internet" | `graph.py`, nodo `ask` | Esperó y guardó |
| 7 | (invisible) decidió que es `no_service` | `brain.py` → `classify_intent` | Clasificó el problema en una de 6 categorías |
| 8 | (invisible) juntó datos | `graph.py`, nodo `diagnose` | Llamó 2 herramientas: cortes de zona, estado del modem |
| 9 | (invisible) decidió qué hacer | `agent/rules.py` → `decide()` | Vio "modem offline, sin corte de zona" → ofrecer reinicio |
| 10 | "¿Querés que lo reinicie?" | `graph.py`, nodo `offer_restart` | Pidió autorización |
| 11 | Vos escribiste "si" | `brain.py` → `is_affirmative` | Interpretó que es un sí |
| 12 | (invisible) reinició el modem | `tools.py` → `restart_modem` | Escribió en la base: status = online |
| 13 | "¡Listo! Ya figura conectado." | `graph.py`, nodo `restart` | Cerró con outcome = solved |

**Lo que hay que ver en esa tabla:** todo lo que es *decidir* lo hace
`graph.py` y `rules.py`. Todo lo que es *entender o escribir texto* lo hace
`brain.py`. Todo lo que *toca datos* lo hace `tools.py`. No se mezclan.

---

## 3. Las piezas

### El backend falso (`tools.py`, `backend/seed.py`)
Una base SQLite con 7 clientes inventados, sus modems, cortes de zona y
mediciones de velocidad. `tools.py` tiene las 9 operaciones: consultar el
modem, reiniciarlo, crear un ticket, cambiar la clave WiFi, etc.

**Esto representa los sistemas reales del ISP.** En la vida real serían APIs
de la empresa; acá son funciones sobre una base local.

### El servidor de herramientas (`mcp_server.py`)
Envuelve esas 9 funciones y las ofrece por un protocolo estándar llamado MCP.
Son 9 bloques de 3 líneas cada uno.

**Para qué sirve:** el agente no necesita saber nada de la base de datos. Pide
herramientas por nombre y recibe resultados. Si mañana cambias la base, el
agente no se toca.

### El cerebro (`brain.py`)
Lo único que habla con el modelo de IA. Hace cinco cosas, todas de texto:
sacar datos de un mensaje, clasificar el problema, interpretar un sí/no,
redactar una guía, redactar el resumen del ticket.

Tiene dos versiones: `BedrockBrain` (el modelo real, cuesta plata) y
`RuleBrain` (reglas con palabras clave, gratis, para tests y para el modo
`--offline` que usaste hoy).

### El flujo (`graph.py` + `rules.py`)
El corazón. `graph.py` es la máquina de estados: 14 pasos y las reglas de cómo
se va de uno a otro. `rules.py` tiene las decisiones técnicas puras: dado
"modem offline y sin corte de zona", ¿qué hago?

### La base de conocimiento (`knowledge_base/*.md` + `agent/retrieval.py`)
9 guías de troubleshooting escritas como el árbol del call center. Cuando el
agente necesita darle pasos al cliente, busca la guía más parecida al
problema y el modelo la redacta en lenguaje amable.

### Las pruebas (`tests/` y `evals/`)
- `tests/` — 52 pruebas automáticas. Responden: **¿el código hace lo que escribí?**
- `evals/` — 30 casos de conversación. Responden: **¿el agente decide bien?**

### Las métricas (`metrics.py`) ← acá estamos
Nueve números para saber **cómo se está portando el sistema en conjunto**
(cuántas resuelve, cuánto tarda, cuánto cuesta). Hoy solo están medidas las
llamadas a herramientas; el resto está declarado y vacío.

---

## 4. Lo que el sistema NO hace (y es a propósito)

| No hace | Por qué |
|---|---|
| El modelo de IA **no elige** qué herramientas llamar | Las llama el código. Así un mensaje malicioso del cliente no puede reiniciar el modem de otra persona |
| El modelo **nunca ve** la clave WiFi nueva | Va directo del cliente a la herramienta. Ni al modelo ni al registro de la conversación |
| No atiende temas de facturación, planes ni TV | FiberLab es solo internet. Eso se deriva |
| No guarda la clave WiFi en texto | Solo el hash |

Estas cuatro cosas son las decisiones de diseño más valiosas del proyecto.
Están documentadas en `docs/adr/`.

---

## 5. Las 7 etapas: dónde estamos

| Etapa | Qué es | Estado |
|---|---|---|
| 0 | Brief y primera ADR | ✅ |
| 1 | Backend falso + servidor de herramientas | ✅ |
| 2 | El flujo de conversación | ✅ |
| 3 | Base de conocimiento + búsqueda | ✅ |
| 4 | Evaluación con 30 casos | ✅ |
| **5** | **Métricas y paneles** | **a medias** |
| 6 | Protecciones de seguridad | ⬜ |
| 7 | Interfaz web + despliegue en AWS | ⬜ |

---

## 6. Si tuvieras que contarlo en una entrevista

> "Es un agente de soporte técnico de nivel 1 para un ISP. Clasifica el
> problema, consulta los sistemas del proveedor con herramientas expuestas por
> un servidor MCP propio, decide con reglas deterministas si puede resolverlo o
> hay que derivar, y cuando deriva manda el ticket con el diagnóstico ya hecho.
>
> La decisión de diseño principal es que el modelo de IA solo entiende y
> escribe texto: las herramientas las llama el código, no el modelo. Eso acota
> el daño que puede hacer una inyección de prompt.
>
> Tiene 52 pruebas unitarias y un conjunto de 30 casos de evaluación para medir
> si clasifica bien, con 100% en los casos no ambiguos."
