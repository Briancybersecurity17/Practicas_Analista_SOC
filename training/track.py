"""
Pista de entrenamiento: lógica compartida entre la CLI y la consola web.

POR QUÉ ESTE MÓDULO EXISTE
──────────────────────────
`practice.py` ya sabía cargar ejercicios, ejecutar la query del alumno y
juzgar el resultado. Cuando la consola web necesitó lo mismo, había dos
caminos: reimplementarlo del otro lado, o extraerlo acá. Reimplementar
significa que el día que cambie un criterio, la CLI y la web califican
distinto y el alumno no sabe a cuál creerle.

FRONTERA DE AISLAMIENTO (SPEC §4.2, aplicada al entrenamiento)
──────────────────────────────────────────────────────────────
`exercises.yaml` contiene las respuestas: el índice correcto de cada T0 y
la query resuelta en `scaffold.S3`. Si el navegador recibe el ejercicio
entero, la respuesta está en el DOM y F12 la muestra.

Pero acá la regla NO es la misma que con `answer-key.yaml`. En entrenamiento
el alumno **debe** poder pedir la solución: para eso existe S3. La diferencia
es otra:

    la solución se entrega cuando se pide, no cuando se carga la pantalla.

`public_view()` devuelve el ejercicio sin respuesta. `reveal()` entrega la
solución y deja registrado que se la pidió. Ver la respuesta es legítimo;
verla sin querer, o sin que quede constancia, no.

El andamiaje S2 es un caso aparte: tiene huecos, no respuestas, así que
viaja en la vista pública. Es el andamiaje, no la solución.
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

if str(ROOT / "engine" / "query") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine" / "query"))
# i18n_msg vive en engine/ (spec i18n Fase 3): acá sólo estaba engine/query.
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

import yaml  # noqa: E402

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

import i18n_msg  # noqa: E402  (tr() de los mensajes, spec i18n Fase 3)
from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402

LEVELS = ("T0", "T1", "T2")

LEVEL_TITLES = {
    "T0": "Orientación — dónde vive cada dato",
    "T1": "Operadores base — filtrar, proyectar, contar",
    "T2": "Pivoteo — join y bin. El umbral de L2",
}

SCAFFOLDS = ("S3", "S2", "S1", "S0")

SCAFFOLD_TEXT = {
    "S3": "Query completa con explicación.",
    "S2": "Plantilla con huecos para completar.",
    "S1": "Solo la intención; la query la escribís vos.",
    "S0": "Sin ayuda.",
}


# ── Carga ──────────────────────────────────────────────────────────────

#  Archivos de referencia que traen sus propios `exercises:` (igual patrón
#  que event-ids.yaml: el ejercicio vive junto a la ficha que lo respalda,
#  para que editar uno sin ver el otro sea difícil de hacer por accidente).
REFERENCE_EXERCISE_FILES = ("event-ids.yaml", "forensic-triage.yaml",
                            "powershell-triage.yaml")


def load_exercises(path=None, event_ids=True):
    """
    Los ejercicios, con los de los archivos de referencia ya incorporados.

    POR QUÉ SE FUSIONAN ACÁ Y NO EN CADA CONSUMIDOR
    ───────────────────────────────────────────────
    Los ejercicios de referencia (T0-5..T0-7 de Event IDs, T0-8 de
    Velociraptor...) viven junto a la ficha que explican, porque editarlos sin
    ver la ficha que los respalda es como se escriben datos falsos. Pero para
    todo lo que corre después —`find()`, el puente de errores, la CLI, el mapa
    de la pista— tienen que ser T0 como cualquier otro.

    Fusionarlos en la carga resuelve las dos cosas: un solo lugar los junta, y
    nadie más abajo necesita saber en qué archivo estaban.
    """
    path = Path(path) if path else HERE / "exercises.yaml"
    data = load_content_yaml(path)

    if event_ids:
        existing = {i["id"] for i in data.get("T0", [])}
        for fname in REFERENCE_EXERCISE_FILES:
            extra = HERE / fname
            if not extra.exists():
                continue
            doc = load_content_yaml(extra) or {}
            for item in doc.get("exercises", []):
                # Un ID repetido sería un ejercicio que tapa a otro según el
                # orden de carga. Falla acá, donde se ve, no en el mapa.
                if item["id"] in existing:
                    raise ValueError(
                        f"El ejercicio {item['id']} de {fname} ya existe "
                        f"en otro archivo de ejercicios")
                existing.add(item["id"])
                data.setdefault("T0", []).append(item)

    return data


def dataset_path(data, item=None):
    """
    Qué dataset usa un ejercicio (Task 4 del plan sellado de SC-002).

    `exercises.yaml` declara un `dataset:` default para todo el archivo. Un
    ejercicio puede declarar el suyo propio (ej. telemetría Linux, para no
    mezclar procesos Linux con el dataset Windows de oficina-limpia) — si no
    lo declara, usa el default, igual que siempre.
    """
    if item and item.get("dataset"):
        return item["dataset"]
    return data["dataset"]


def load_dataset(data, base=None, item=None):
    base = Path(base) if base else HERE
    path = dataset_path(data, item)
    return yaml.safe_load((base / path).read_text(encoding="utf-8"))


def find(data, exercise_id):
    """(nivel, ejercicio) o (None, None). Case-insensitive a propósito:
    nadie debería fallar por escribir `t1-9`."""
    wanted = (exercise_id or "").strip().lower()
    for level in LEVELS:
        for item in data.get(level, []):
            if item["id"].lower() == wanted:
                return level, item
    return None, None


def all_ids(data):
    """Los IDs en orden de pista: T0-1, T0-2, ..., T2-4. El orden importa
    porque define qué significa "el siguiente ejercicio"."""
    out = []
    for level in LEVELS:
        for item in data.get(level, []):
            out.append(item["id"])
    return out


def next_id(data, exercise_id):
    ids = all_ids(data)
    try:
        return ids[ids.index(exercise_id) + 1]
    except (ValueError, IndexError):
        return None


# ── Vista pública: el ejercicio SIN su respuesta ───────────────────────

def public_view(level, item, stack, scaffold="S2"):
    """
    Lo que puede viajar al navegador.

    Para T0 van las opciones pero NO `answer`. Para T1/T2 va la tarea y el
    andamiaje hasta S2 (plantilla con huecos), pero NO `scaffold.S3`, que es
    la query resuelta. S3 se pide aparte, con `reveal()`.
    """
    scaffold = (scaffold or "S2").upper()
    view = {
        "id": item["id"],
        "level": level,
        "stack": stack,
        "teaches": item.get("teaches", ""),
        # Operadores que el ejercicio necesita (solo sintaxis, nunca tabla
        # ni columna) — el encabezado lo muestra como "requiere:" ANTES de
        # responder y recién después cambia a "enseña:". Vacío en los T0.
        "requires": (item.get("requires") or "").strip(),
        # Resumen corto del slot "enseña:" (los 9 T0 de B0): tira de ≤30
        # chars escrita a mano y visible ANTES de responder, así que nunca
        # contiene la respuesta (lo verifica test_exercise_headers). Sin
        # este campo el navegador cae a la primera oración de `teaches`,
        # que en los T0 es una frase entera que el slot corta a la mitad.
        "summary": (item.get("summary") or "").strip(),
        "kind": "choice" if level == "T0" else "query",
        "scaffold": scaffold,
        "scaffold_help": SCAFFOLD_TEXT.get(scaffold, ""),
    }

    if level == "T0":
        view["question"] = item["question"]
        view["options"] = list(item["options"][stack])
        return view

    view["task"] = item["task"].strip()
    view["expect"] = describe_expectation(item.get("expect", {}))

    blocks = item.get("scaffold", {})
    if scaffold == "S2":
        view["template"] = (blocks.get("S2", {}).get(stack) or "").strip()
    elif scaffold == "S1":
        view["hint"] = (blocks.get("S1") or "").strip()
    # S3 no va acá. S0 no lleva nada, que es justamente el punto.

    # Qué ayudas existen, para que la UI sepa qué botones ofrecer sin
    # tener que recibir su contenido.
    view["available"] = {
        "S2": bool(blocks.get("S2", {}).get(stack)),
        "S1": bool(blocks.get("S1")),
        "S3": bool(blocks.get("S3", {}).get(stack)),
    }
    return view


def describe_expectation(expect):
    """
    El criterio en palabras, para mostrarlo ANTES de responder.

    Esto no es filtrar la respuesta: saber "se esperan 2 filas y 3 columnas"
    no te dice qué query escribir. Y no saberlo es la diferencia entre
    "fallé" y "fallé sin entender qué se pedía" — que es exactamente lo que
    hizo que quien juega se sintiera perdido.
    """
    parts = []
    if "rows" in expect:
        parts.append(f"{expect['rows']} fila(s)")
    if "min_rows" in expect:
        parts.append(f"al menos {expect['min_rows']} fila(s)")
    if "columns" in expect:
        parts.append(f"{expect['columns']} columna(s)")
    if expect.get("join"):
        parts.append(i18n_msg.tr("srv.track.expect.join"))
    if expect.get("order"):
        direction = "descendente" if expect["order"] == "desc" else "ascendente"
        field = expect.get("first_field", "")
        parts.append(f"ordenado por {field} {direction}".strip())
    return parts


def reveal(level, item, stack):
    """
    La solución, porque el alumno la pidió.

    Quien llame a esto debería registrarlo (ver `Progress.record`): pedir la
    respuesta no es trampa, pero es información sobre cómo va el
    aprendizaje, y el andamiaje automático de la Fase 8 la usa.
    """
    if level == "T0":
        return {
            "id": item["id"],
            "answer_index": item["answer"],
            "answer_text": item["options"][stack][item["answer"]],
            "explain": (item.get("teaches") or "").strip(),
        }

    block = item.get("scaffold", {}).get("S3", {})
    return {
        "id": item["id"],
        "query": (block.get(stack) or "").strip(),
        "explain": (block.get("explain") or "").strip(),
    }


# ── Verificación ───────────────────────────────────────────────────────

def check_expectation(result, expect):
    """
    ¿El resultado cumple lo que el ejercicio pide?

    Compara el RESULTADO, no el texto de la query. Si llegás al mismo
    resultado por otro camino, vale: en un SIEM real no hay una query buena.
    """
    problems = []

    if "rows" in expect and result.count != expect["rows"]:
        problems.append(
            f"se esperaban {expect['rows']} filas, trajiste {result.count}")

    if "min_rows" in expect and result.count < expect["min_rows"]:
        problems.append(
            f"se esperaba al menos {expect['min_rows']} fila(s), "
            f"trajiste {result.count}")

    if "columns" in expect and len(result.columns) != expect["columns"]:
        problems.append(
            f"se esperaban {expect['columns']} columnas, "
            f"trajiste {len(result.columns)}")

    # Sin esto, un ejercicio de correlación se aprueba filtrando una sola
    # tabla hasta juntar la misma cantidad de filas.
    if expect.get("join") and not result.joined:
        problems.append(i18n_msg.tr("srv.track.expect.nojoin"))

    if expect.get("order") and result.rows:
        field = expect.get("first_field")
        if field and field in result.rows[0]:
            values = [r.get(field) for r in result.rows]
            ordered = sorted(values, reverse=expect["order"] == "desc")
            if [str(v) for v in values] != [str(v) for v in ordered]:
                problems.append(
                    f"las filas no están ordenadas por {field} {expect['order']}")

    return problems


# Huecos del andamiaje. Si el alumno ejecuta la plantilla sin completarla,
# el motor da un error de columna que no nombra la causa real. Lo detectamos
# antes: es el fallo que trabó al usuario ocho clics seguidos (SPEC-v2 §0.1bis).
HOLE = re.compile(r"_{2,}")


def verify(engine, item, query_text):
    """
    Resultado estructurado de verificar una query.

    Devuelve siempre la misma forma para que la CLI y la web muestren lo
    mismo: `ok`, qué falló y —cuando la query corrió— la tabla.
    """
    query_text = (query_text or "").strip()

    if not query_text:
        return {"ok": False, "stage": "empty",
                "message": i18n_msg.tr("srv.track.query.empty")}

    if HOLE.search(query_text):
        holes = sorted(set(HOLE.findall(query_text)))
        return {
            "ok": False,
            "stage": "hole",
            "message": i18n_msg.tr("srv.track.query.holes",
                                   holes=", ".join(holes)),
        }

    try:
        result = engine.run(query_text)
    except QueryError as e:
        # str(e) es el mensaje didáctico del motor: queda en español
        # (decisión de Brian 2026-12-22, material de aprendizaje).
        return {"ok": False, "stage": "engine", "message": str(e)}

    problems = check_expectation(result, item.get("expect", {}))

    return {
        "ok": not problems,
        "stage": "checked",
        "problems": problems,
        "count": result.count,
        "columns": list(result.columns),
        "rows": [dict(r) for r in result.rows[:50]],
        "truncated": result.count > 50,
    }


def check_choice(item, chosen):
    """T0: una opción, no una query."""
    try:
        chosen = int(chosen)
    except (TypeError, ValueError):
        return {"ok": False,
                "message": i18n_msg.tr("srv.track.choice.pick.one")}

    correct = item["answer"]
    return {
        "ok": chosen == correct,
        "chosen": chosen,
        "correct": correct,
        "explain": (item.get("teaches") or "").strip(),
    }


def make_engine(events, stack):
    return QueryEngine(events, stack=stack)
