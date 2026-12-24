"""
Puente bidireccional escenario ↔ herramienta (SPEC §9.4).

    from bridge import diagnose, exercise_for_operator, gate_for_level

Las dos direcciones que pide el spec:

  **Escenario → herramienta.** "Si te trabás escribiendo una query durante un
  incidente, el Instructor te ofrece el ejercicio T1/T2 puntual de ese
  operador. Lo resolvés en el dataset de juguete y volvés al incidente."

  **Herramienta → escenario.** "Al terminar T1 se desbloquea el primer
  escenario con andamiaje S2. No se exige T2 para empezar; se exige para los
  escenarios `level: L2`."

Por qué esto es código y no criterio del orquestador: el mapeo error→ejercicio
tiene que ser **determinista y auditable**. Si yo decidiera a ojo qué ejercicio
corresponde, el puente sería distinto cada sesión y no habría manera de
verificar que un error de `join` manda al ejercicio de `join`.

FRONTERA DE AISLAMIENTO (§4.2.4): el Instructor es un subagente ciego — "solo
el concepto que preguntaste + datasets de juguete", nunca nada del escenario
activo. Este módulo respeta esa frontera: recibe el **texto del error** y el
operador, nunca el escenario, ni sus eventos, ni la query en su contexto de
incidente. El `teaches` que devuelve sale de `exercises.yaml`, que solo habla
del dataset de juguete.
"""

import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]

import yaml  # noqa: E402

EXERCISES = ROOT / "training" / "exercises.yaml"


# ── Qué operador enseña cada ejercicio ─────────────────────────────────
#
# Los ejercicios de exercises.yaml no declaran su operador: se infiere de la
# solución S3. Hacerlo por inferencia en vez de a mano tiene una ventaja —
# agregar un ejercicio nuevo lo mete en el puente sin tocar este archivo— y
# un riesgo: si la solución usa un operador de paso, el mapeo se ensucia.
# Por eso el orden importa, y hay un test que verifica cada asociación.

OPERATOR_PATTERNS = [
    # Lo más específico primero: un ejercicio de `join` también usa `where`.
    ("join", r"\|\s*join\b"),
    ("bin", r"\bbin\s*\(|\btimechart\b|\bspan\s*="),
    ("dcount", r"\bdcount\s*\(|\bdistinct_count\b"),
    ("summarize", r"\|\s*summarize\b|\|\s*stats\b"),
    ("distinct", r"\|\s*distinct\b|\|\s*dedup\b"),
    ("top", r"\|\s*top\b|\|\s*head\b"),
    ("order", r"\|\s*(order|sort)\b"),
    ("project", r"\|\s*project\b|\|\s*table\b"),
    # `where` solo cuando es el operador. El `sourcetype=...` de la búsqueda
    # base de SPL aparece en TODA query, así que incluirlo hacía que los 12
    # ejercicios enseñaran `where` — inútil para elegir uno puntual.
    # En SPL el filtro equivalente es un `campo="valor"` en la base o un
    # `| search`, no el sourcetype.
    ("where", r"\|\s*where\b|\|\s*search\b|"
              r"sourcetype=\"[^\"]+\"\s+\w+\s*="),
]


def load_exercises():
    return yaml.safe_load(EXERCISES.read_text(encoding="utf-8"))


def exercise_operators(exercise):
    """Operadores que enseña un ejercicio, del más específico al más general."""
    scaffold = exercise.get("scaffold", {})
    s3 = scaffold.get("S3", {})
    text = " ".join(str(s3.get(k, "")) for k in ("kql", "spl"))
    found = []
    for name, pattern in OPERATOR_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            found.append(name)
    return found


def build_index(data=None):
    """
    operador → lista de ejercicios que lo enseñan, T1 antes que T2.

    Un operador puede tener varios ejercicios; se devuelven en orden de
    dificultad para poder ofrecer el más simple primero.
    """
    data = data or load_exercises()
    index = {}

    # T0 son preguntas de opción múltiple ("¿en qué tabla vive esto?"), sin
    # `scaffold` del que inferir operador. Se indexan todas bajo la clave de
    # orientación, que es lo que enseñan.
    # En T0 sí `teaches` es la explicación: no hay scaffold del que sacarla.
    for ex in data.get("T0", []):
        index.setdefault("_orientacion", []).append({
            "id": ex["id"],
            "track": "T0",
            "task": ex["question"].strip(),
            "label": "orientación",
            "teaches": ex.get("teaches", "").strip(),
            "primary": True,
        })

    for track in ("T1", "T2"):
        for ex in data.get(track, []):
            # Un ejercicio puede declarar que enseña un CONCEPTO y no un
            # operador. Se indexa por lo que dice su campo `teaches`, no
            # por su ID: así agregar otro ejercicio del mismo concepto lo
            # suma al puente sin tocar este archivo.
            label = str(ex.get("teaches", "")).lower()
            if "orden" in label and "pipeline" in label:
                index.setdefault("_orden_pipeline", []).append({
                    "id": ex["id"],
                    "track": track,
                    "task": ex["task"].strip(),
                    "label": ex.get("teaches", "").strip(),
                    "teaches": ex.get("scaffold", {}).get("S3", {})
                                 .get("explain", "").strip(),
                    "primary": True,
                })

            # Solo el operador PRINCIPAL (el más específico que matchea,
            # exercise_operators ya los devuelve en ese orden) — no todos los
            # que aparecen de paso en la query. Un ejercicio de `join` casi
            # siempre usa `where` también; indexarlo también ahí diluía el
            # bucket de `where` por debajo de lo útil para elegir uno puntual.
            ops = exercise_operators(ex)
            if ops:
                op = ops[0]
                # `teaches` en exercises.yaml es una etiqueta corta
                # ("join", "bin / timechart"); la explicación pedagógica
                # vive en scaffold.S3.explain. El puente necesita la
                # explicación, no la etiqueta.
                index.setdefault(op, []).append({
                    "id": ex["id"],
                    "track": track,
                    "task": ex["task"].strip(),
                    "label": ex.get("teaches", "").strip(),
                    "teaches": ex.get("scaffold", {})
                                 .get("S3", {})
                                 .get("explain", "").strip(),
                    "primary": True,
                })
    # T1 primero, y dentro de cada track el que enseña ese operador como
    # tema principal antes que el que solo lo usa de paso.
    for op in index:
        index[op].sort(key=lambda e: (e["track"], not e["primary"], _id_sort_key(e["id"])))
    return index


def _id_sort_key(exercise_id):
    """
    Orden NUMÉRICO de un ID ("T2-9" antes que "T2-10"), no alfabético.

    Comparar `e["id"]` como string ordena "T2-10" antes que "T2-2" (el
    carácter '1' es menor que '2'), así que agregar un décimo ejercicio de
    `join` (T2-10, SC-004) desplazaba al que ya estaba primero (T2-2) sin
    que nadie lo haya decidido — lo encontró este mismo Task al agregarlo.
    Partir el ID en (nivel, número, sufijo de letra) ordena T2-5a..T2-5d
    igual que antes y T2-9/T2-10 en el orden real.
    """
    match = re.match(r"^T(\d+)-(\d+)([a-z]*)$", exercise_id)
    if not match:
        return (exercise_id,)
    level, number, suffix = match.groups()
    return (int(level), int(number), suffix)


# ── Escenario → herramienta ────────────────────────────────────────────
#
# Qué operador está detrás de cada clase de error. El motor ya produce
# mensajes buenos (errors.py); acá se traduce el mensaje a "qué tendrías que
# practicar", que es una pregunta distinta.

ERROR_SIGNATURES = [
    # (operador a practicar, patrón sobre el texto del error, por qué)
    ("join", r"no se pueden unir tablas|union",
     ("Querés correlacionar dos fuentes. Eso es `join`, y es el umbral de L2.",
      "You want to correlate two sources. That's `join`, and it's the L2 threshold.")),
    ("bin", r"make-series|series de tiempo|timechart",
     ("Querés agrupar por ventanas de tiempo. Eso es `bin()`.",
      "You want to group by time windows. That's `bin()`.")),
    ("summarize", r"mv-expand|transaction|\brare\b|probablemente se resuelva "
                  r"con .summarize",
     ("Lo que buscás se resuelve agregando: `summarize` / `stats`.",
      "What you're after is solved by aggregating: `summarize` / `stats`.")),
    ("where", r"no hay regex|extract|\bparse\b|\bsplit\b|\brex\b|wildcards",
     ("Filtrar por contenido parcial se hace con `contains`/`startswith`, "
      "no con regex.",
      "Filtering by partial content is done with `contains`/`startswith`, not with regex.")),
    ("project", r"no hay campos calculados|\beval\b|'extend'|\bextend\b",
     ("No hay campos calculados en este lab. Para elegir y mostrar columnas: "
      "`project` / `table`.",
      "There are no calculated fields in this lab. To choose and show columns: `project` / `table`.")),
    ("top", r"\bhead\b.*(?:no soportado|not supported)",
     ("Para quedarte con los primeros N: `top`.",
      "To keep the first N: `top`.")),
]

# Un error de sintaxis seco no dice qué operador practicar, pero sí en qué
# falló la escritura. Estos son los patrones que el motor produce.
SYNTAX_SIGNATURES = [
    # v2.0 — los tres errores de columna NO son el mismo problema, y el
    # puente los mandaba todos a T0. Van primero porque son más
    # específicos que los patrones de abajo.
    #
    # (a) El hueco sin rellenar: no es falta de conocimiento, es que no se
    #     entendió que el andamiaje deja espacios. Ningún ejercicio arregla
    #     eso — lo arregla leer la instrucción de la plantilla.
    ("_sin_ejercicio", r"hueco sin completar|unfilled placeholder",
     ("Eso no es un error de conocimiento: la plantilla del andamiaje te "
      "dejó un espacio para completar. Reemplazá los guiones por un nombre "
      "de columna y volvé a ejecutar.",
      "That's not a knowledge gap: the scaffolding template left you a blank to fill in. Replace the dashes with a column name and run it again.")),

    # (b) La columna existe pero el pipeline la descartó: es el ORDEN de
    #     los operadores, no dónde vive el dato ni qué hace `project`.
    #     Va a su propia clave porque el ejercicio correcto es T1-9, y el
    #     índice de `project` devolvería T1-2 primero — que enseña qué hace
    #     `project`, no que el orden importa.
    ("_orden_pipeline", r"existe en la tabla, pero ya no est|exists in the table, but it.s no longer",
     ("La columna existe: el problema es el ORDEN del pipeline. Cada etapa "
      "solo ve lo que le pasó la anterior, así que un `project` antes del "
      "`where` deja fuera la columna que el filtro necesita.",
      "The column exists: the problem is the ORDER of the pipeline. Each stage only sees what the previous one passed on, so a `project` before the `where` leaves out the column the filter needs.")),

    ("where", r"se esperaba un valor|operador de comparaci[óo]n|"
              r"comilla sin cerrar|expected a value|comparison operator",
     ("El error está en la condición del `where`: falta un valor, "
      "una comilla o el operador de comparación.",
      "The error is in the `where` condition: a value, a quote or the comparison operator is missing.")),
    # Una columna inexistente es un problema de orientación —qué campos
    # tiene esta tabla—, no de cómo se proyecta. T0 es la pista que entrena
    # exactamente eso: "¿dónde vive este dato y cómo se llama?".
    ("_orientacion", r"columna no encontrada|column not found",
     ("Ese campo no existe en esa tabla. No es un error de escritura: es no "
      "tener mapeado qué campos tiene cada fuente. El mensaje del motor "
      "lista las columnas disponibles — esa lista es la respuesta.",
      "That field doesn't exist in that table. It's not a typo: it's not having mapped which fields each source has. The engine's message lists the available columns — that list is the answer.")),
    # Una tabla inexistente NO es un problema de `where`: es no saber dónde
    # vive el dato, que es exactamente lo que entrena T0. Mandarlo a un
    # ejercicio de filtrado sería enseñar lo que no falló.
    ("_orientacion", r"fuente desconocida|unknown source",
     ("Esa tabla no existe en este stack. El problema no es cómo filtrás, es "
      "saber dónde vive el dato — y eso es la pista T0.",
      "That table doesn't exist in this stack. The problem isn't how you filter, it's knowing where the data lives — and that's track T0.")),
]


def _lang():
    """El idioma del alumno (i18n_msg); sin él, castellano."""
    try:
        import i18n_msg
    except ImportError:  # pragma: no cover
        return "es"
    return i18n_msg.get_lang()


def diagnose(error_text, index=None):
    """
    Texto de un error del motor → qué practicar.

    Devuelve dict con `operator`, `why` y `exercises`, o None si el error no
    sugiere ninguna práctica concreta (ej. un typo sin patrón reconocible).

    Deliberadamente NO recibe el escenario ni la query en su contexto: el
    Instructor es ciego (§4.2.4). Con el texto del error alcanza.
    """
    if not error_text:
        return None

    index = index if index is not None else build_index()
    low = error_text.lower()

    for operator, pattern, whys in ERROR_SIGNATURES + SYNTAX_SIGNATURES:
        why = whys[1] if _lang() == "en" else whys[0]
        if re.search(pattern, low):
            # `_sin_ejercicio`: hay algo que decir pero ningún ejercicio que
            # ofrecer. Pasa cuando el error no revela un hueco de
            # conocimiento — por ejemplo una plantilla sin rellenar. Mandar
            # a un ejercicio ahí sería enseñar lo que no falló.
            if operator == "_sin_ejercicio":
                return {"operator": operator, "why": why, "exercises": [],
                        "kind": "uso"}

            exercises = index.get(operator, [])
            if not exercises:
                continue
            return {
                "operator": operator,
                "why": why,
                "exercises": exercises[:2],
                "kind": ("capacidad"
                         if (operator, pattern, whys) in ERROR_SIGNATURES
                         else "sintaxis"),
            }
    return None


def exercise_for_operator(operator, index=None):
    """Ejercicio puntual para practicar un operador, el más simple primero."""
    index = index if index is not None else build_index()
    found = index.get(operator.lower().strip(), [])
    return found[0] if found else None


def repeated_errors(session, threshold=2):
    """
    Operadores en los que el analista falló repetidamente en esta sesión.

    Es la señal que dispara la oferta del puente sin que tenga que pedirla:
    §9.3 dice "después de dos intentos fallidos podés pedir subir un nivel de
    andamiaje". Acá se detecta ese momento.
    """
    index = build_index()
    counts = {}
    for q in session.get("queries", []):
        if not q.get("error"):
            continue
        d = diagnose(q["error"], index)
        if d:
            counts[d["operator"]] = counts.get(d["operator"], 0) + 1
    return {op: n for op, n in counts.items() if n >= threshold}


# ── Herramienta → escenario ────────────────────────────────────────────

def track_progress(progress):
    """
    Qué ejercicios resolvió el analista, por track.

    `progress` es el dict de progress/<perfil>/training.json:
        {"solved": ["T1-1", "T1-2", ...]}
    """
    data = load_exercises()
    solved = set(progress.get("solved", []))
    out = {}
    for track in ("T0", "T1", "T2"):
        ids = [e["id"] for e in data.get(track, [])]
        done = [i for i in ids if i in solved]
        out[track] = {
            "total": len(ids),
            "done": len(done),
            "complete": len(ids) > 0 and len(done) == len(ids),
            "missing": [i for i in ids if i not in solved],
        }
    return out


def gate_for_level(level, progress):
    """
    ¿Puede el analista abrir un escenario de este nivel? (§9.4)

    La regla del spec: "al terminar T1 se desbloquea el primer escenario con
    andamiaje S2. No se exige T2 para empezar; se exige para los escenarios
    `level: L2`."

    Devuelve (permitido, andamiaje_sugerido, motivo).

    Nota de diseño: el gate **informa, no bloquea** en el caso L1. Negarle un
    escenario a alguien que todavía no hizo T1 enseña menos que dejarlo entrar
    con S3 — y §9.3 ya dice que penalizar pedir ayuda enseña a no pedirla.
    Para L2 sí es un gate real, porque un L2 sin `join` es injugable: el
    alcance de SC-001 se descubre correlacionando fuentes.
    """
    tracks = track_progress(progress)
    t1, t2 = tracks["T1"], tracks["T2"]

    if level == "L2" and not t2["complete"]:
        falta = ", ".join(t2["missing"])
        return (False, "S2",
                f"Un escenario L2 se resuelve correlacionando fuentes, y eso "
                f"es `join` + `bin` — la pista T2. Te faltan: {falta}.\n"
                f"Son {len(t2['missing'])} ejercicios sobre el dataset de "
                f"juguete; después volvés.")

    if not t1["complete"]:
        return (True, "S3",
                f"Todavía no terminaste T1 ({t1['done']}/{t1['total']}), así "
                f"que arrancás con andamiaje S3: la query completa, "
                f"explicada. No es una penalización — es el nivel que "
                f"corresponde.")

    if not t2["complete"]:
        return (True, "S2",
                f"T1 completo: se desbloquea el andamiaje S2 (plantilla con "
                f"huecos). T2 te abriría los escenarios L2.")

    return (True, "S1",
            "T1 y T2 completos. Andamiaje S1: te doy la intención, la query "
            "es tuya.")
