"""
El camino de entrenamiento como seis bloques (SPEC-v2 §3.2).

POR QUÉ ESTE MÓDULO EXISTE APARTE DE track.py
─────────────────────────────────────────────
`track.py` sabe de ejercicios: cargarlos, verificar una query, revelar la
solución. Eso no cambia.

Lo que falta es el **camino**: seis tramos, cada uno con una pregunta que
responde, y cada uno mezclando cosas de distinta naturaleza — fichas de
lectura, ejercicios de query, drills de criterio, casos de escalado. Un bloque
no es un nivel de dificultad; es un tramo.

La distinción tiene una consecuencia concreta: T1-5 es un T1 para el motor y
un ítem del bloque 2 para el camino, y las dos cosas son ciertas a la vez.
Renombrar los niveles habría cambiado los IDs T1-4..T1-8, y con ellos la CLI,
el puente de errores y buena parte de los tests, sin que el alumno gane nada.

LO QUE NO HACE
──────────────
No corrige nada. La corrección de un ejercicio sigue en `track.verify`, la de
un drill en `drill.grade` y la de un escalado en `escalate.grade`. Acá se
resuelve QUÉ contiene cada bloque y CÓMO VA el alumno; calificar es de otro.

Esa frontera es la que evita el bug que ya nos pasó en la v1: dos lugares
calificando el mismo ejercicio terminan calificando distinto, y el alumno no
sabe a cuál creerle.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# simulations.py vive en la raíz del repo, al lado de drill.py/escalate.py
# (no en training/) — mismo motivo que ellos: una CLI standalone, si
# existiera algún día, lo importaría igual sin pasar por training/.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

import track  # noqa: E402

# Los `kind` que un ítem puede tener. Un kind desconocido es un error de
# carga: un bloque con un paso que nadie sabe mostrar se nota acá, no tres
# pantallas después.
KINDS = ("card", "exercise", "drill", "escalation", "simulation")

# Qué bloques hay que completar para abrir el modo análisis.
#
# POR QUÉ B0 Y B1 Y NO MÁS: es la misma regla que ya aplicaba `progress_track`
# con T0+T1 — "nadie debería ver una alerta antes de poder responderla" —
# traducida a bloques. Subido de (B0, B1) a (B0..B3) el 2026-11-09: una
# auditoría pedagógica (soc-mentor) encontró que el umbral viejo dejaba
# entrar a un caso real sin haber tocado nunca agregación ni pivoteo, pese a
# que este mismo archivo los llama "el umbral de L2" -- el alumno llegaba a
# una alerta que exige `join`/`summarize` de entrada sin haberlos practicado
# en un entorno de bajo riesgo. B4/B5 (criterio, TP/FP/escalado) siguen
# opcionales: esa decisión se practica en vivo, con el ticket del caso real.
GATE_BLOCKS = ("B0", "B1", "B2", "B3")


# ── Carga ──────────────────────────────────────────────────────────────

def load_blocks(path=None):
    path = Path(path) if path else HERE / "blocks.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_event_ids(path=None):
    path = Path(path) if path else HERE / "event-ids.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_atomic_tests(path=None):
    path = Path(path) if path else HERE / "atomic-tests.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_telemetry_architecture(path=None):
    path = Path(path) if path else HERE / "telemetry-architecture.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_forensic_triage(path=None):
    path = Path(path) if path else HERE / "forensic-triage.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_sysmon_reference(path=None):
    path = Path(path) if path else HERE / "sysmon-reference.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_powershell_triage(path=None):
    path = Path(path) if path else HERE / "powershell-triage.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_drills(path=None):
    path = Path(path) if path else HERE / "action-drills.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_escalations(path=None):
    path = Path(path) if path else HERE / "escalation-cases.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_simulations(path=None):
    if path:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["situations"]
    import simulations as sim_engine
    return sim_engine.load_simulations()


def cards_by_id(doc):
    return {c["id"]: c for c in doc.get("cards", [])}


# ── Resolución de ítems ────────────────────────────────────────────────
#
# Cada ítem del YAML es un `{kind, id}`. Resolverlo es encontrar su contenido
# en el archivo que corresponde y devolver la forma mínima que la UI necesita
# para pintarlo en el mapa: título, qué es, y nada de la respuesta.

def resolve_item(item, ctx):
    """
    Un ítem del bloque, listo para el mapa. SIN respuestas.

    `ctx` trae los documentos ya cargados (`cards`, `exercises`, `drills`,
    `escalations`) para no releer cuatro archivos por ítem.

    AISLAMIENTO: lo que vuelve de acá va al navegador. Para un drill se manda
    `signal`/`context` pero NUNCA `key`; para un escalado, `case` pero nunca
    `key`. Es la misma regla que ya aplicaba `api_drill_get`: mandar la clave
    y "no mostrarla" en el frontend es no tener aislamiento, porque está en el
    DOM y se lee con F12.
    """
    kind = item.get("kind")
    item_id = item.get("id")

    if kind not in KINDS:
        raise ValueError(
            f"Ítem '{item_id}' tiene kind '{kind}', que no existe. "
            f"Los válidos son: {', '.join(KINDS)}")

    if kind == "card":
        card = ctx["cards"].get(item_id)
        if not card:
            raise ValueError(f"La ficha '{item_id}' no está en blocks.yaml")
        return {
            "kind": "card",
            "id": item_id,
            "title": card["title"],
            "takeaway": card.get("takeaway", ""),
        }

    if kind == "exercise":
        level, found = track.find(ctx["exercises"], item_id)
        if not found:
            raise ValueError(
                f"El ejercicio '{item_id}' no está en exercises.yaml ni en "
                f"event-ids.yaml")
        text = found.get("task") or found.get("question", "")
        return {
            "kind": "exercise",
            "id": item_id,
            "level": level,
            "title": " ".join(text.strip().split())[:90],
            "teaches": (found.get("teaches") or "").strip().split("\n")[0],
            "interaction": "choice" if level == "T0" else "query",
        }

    if kind == "drill":
        found = next((d for d in ctx["drills"]["signals"]
                      if d["id"] == item_id), None)
        if not found:
            raise ValueError(
                f"La señal '{item_id}' no está en action-drills.yaml")
        return {
            "kind": "drill",
            "id": item_id,
            "title": " ".join(found["signal"].strip().split())[:90],
            "interaction": "matrix",
        }

    if kind == "escalation":
        found = next((c for c in ctx["escalations"]["cases"]
                      if c["id"] == item_id), None)
        if not found:
            raise ValueError(
                f"El caso '{item_id}' no está en escalation-cases.yaml")
        return {
            "kind": "escalation",
            "id": item_id,
            "title": " ".join(found["case"].strip().split())[:90],
            "interaction": "escalation",
        }

    found = next((s for s in ctx["simulations"]
                  if s["id"] == item_id), None)
    if not found:
        raise ValueError(
            f"La situación '{item_id}' no está en simulations.yaml")
    return {
        "kind": "simulation",
        "id": item_id,
        "title": " ".join(found["situation"].strip().split())[:90],
        "interaction": "sequence",
    }


def context(exercises=None):
    """Los documentos que `resolve_item` necesita, cargados una vez."""
    return {
        "cards": cards_by_id(load_blocks()),
        "exercises": exercises if exercises is not None
        else track.load_exercises(),
        "drills": load_drills(),
        "escalations": load_escalations(),
        "simulations": load_simulations(),
    }


def find_card(card_id, doc=None):
    """La ficha completa, con su cuerpo. Una ficha no tiene respuesta que
    proteger: es material de lectura, va entera."""
    doc = doc if doc is not None else load_blocks()
    return cards_by_id(doc).get(card_id)


def find_block(block_id, doc=None):
    doc = doc if doc is not None else load_blocks()
    wanted = (block_id or "").strip().upper()
    for block in doc.get("blocks", []):
        if block["id"].upper() == wanted:
            return block
    return None


def all_items(doc=None):
    """Todos los ítems del camino, en orden, como tuplas (bloque, ítem)."""
    doc = doc if doc is not None else load_blocks()
    out = []
    for block in doc.get("blocks", []):
        for item in block.get("items", []):
            out.append((block["id"], item))
    return out


# ── El mapa del camino ─────────────────────────────────────────────────

def block_map(doc, ctx, done):
    """
    Los seis bloques con su avance. Es lo que pinta la pantalla.

    `done` es un callable `(kind, id) -> bool`: si ese ítem está hecho. Se
    pasa desde afuera porque el progreso de un ejercicio vive en
    `progress_track.json` y el de un drill en la sesión del lab — dos
    almacenamientos distintos que este módulo no tiene por qué conocer.

    Un bloque `status: pending` (hoy B5) viaja con su aviso y sin ítems. Se
    muestra en el mapa a propósito: que se vea lo que falta del camino es
    información, y esconderlo haría que el alumno crea que terminó.
    """
    blocks = []
    total_done = total_items = 0

    for block in doc.get("blocks", []):
        items = []
        for raw in block.get("items", []):
            resolved = resolve_item(raw, ctx)
            resolved["done"] = bool(done(resolved["kind"], resolved["id"]))
            items.append(resolved)

        count = sum(1 for i in items if i["done"])
        pending = block.get("status") == "pending"

        blocks.append({
            "id": block["id"],
            "title": block["title"],
            "question": block["question"],
            "teaches": (block.get("teaches") or "").strip(),
            "note": (block.get("note") or "").strip(),
            "pending": pending,
            "items": items,
            "done": count,
            "total": len(items),
            # Un bloque sin ítems no está "completo": está pendiente. Sin esta
            # distinción B5 contaría como terminado y el camino se vería hecho
            # al 100% con un sexto del contenido sin construir.
            "complete": bool(items) and count == len(items),
        })

        if not pending:
            total_done += count
            total_items += len(items)

    return {
        "blocks": blocks,
        "done": total_done,
        "total": total_items,
    }


def resume_item(mapped):
    """
    El primer ítem sin hacer: dónde retomar.

    Salta los bloques pendientes —no se puede retomar lo que no existe— y
    devuelve None si está todo hecho, para que la UI muestre el camino
    completo en vez de abrir un ítem.
    """
    for block in mapped["blocks"]:
        if block["pending"]:
            continue
        for item in block["items"]:
            if not item["done"]:
                return {"block": block["id"], **item}
    return None


def gate(mapped):
    """
    ¿Puede entrar al modo análisis?

    Devuelve el estado completo, no un booleano: la pantalla tiene que poder
    decir QUÉ falta. Un candado sin explicación es el mismo problema de
    onboarding con otra cara.
    """
    missing = []
    required = 0
    for block in mapped["blocks"]:
        if block["id"] not in GATE_BLOCKS:
            continue
        required += block["total"]
        for item in block["items"]:
            if not item["done"]:
                missing.append(item["id"])

    titles = [b["title"].lower() for b in mapped["blocks"]
              if b["id"] in GATE_BLOCKS]

    return {
        "open": not missing,
        "missing": missing,
        "required": required,
        "done": required - len(missing),
        "blocks": list(GATE_BLOCKS),
        "titles": titles,
        "why": (
            "Nadie debería ver una alerta antes de poder responderla. "
            f"Completá {' y '.join(titles)} y se abre el modo análisis."
        ),
    }


def validate(doc=None, ctx=None):
    """
    Que todo ID del YAML exista de verdad.

    Se corre en los tests y al arrancar el server. Un bloque que referencia un
    ejercicio borrado tiene que fallar al cargar, no al hacer clic: el camino
    es la puerta de entrada del simulador, y una puerta que se rompe a mitad
    de camino es el fallo de onboarding de la v1 otra vez.

    Devuelve la lista de problemas; vacía significa que está sano.
    """
    doc = doc if doc is not None else load_blocks()
    ctx = ctx if ctx is not None else context()
    problems = []

    seen = {}
    for block in doc.get("blocks", []):
        if not block.get("items") and block.get("status") != "pending":
            problems.append(
                f"El bloque {block['id']} no tiene ítems y no está marcado "
                f"como pending")

        for raw in block.get("items", []):
            try:
                resolve_item(raw, ctx)
            except ValueError as e:
                problems.append(str(e))
                continue

            key = (raw["kind"], raw["id"])
            if key in seen:
                problems.append(
                    f"{raw['id']} aparece en {seen[key]} y en {block['id']}; "
                    f"un ítem repetido se cuenta dos veces en el avance")
            else:
                seen[key] = block["id"]

    # Un ejercicio que existe pero que ningún bloque usa es invisible en el
    # camino: se puede llegar por el puente de errores, pero nadie lo
    # encuentra navegando.
    used = {i for (kind, i) in seen if kind == "exercise"}
    for eid in track.all_ids(ctx["exercises"]):
        if eid not in used:
            problems.append(
                f"El ejercicio {eid} no está en ningún bloque: existe pero no "
                f"se puede llegar desde el camino")

    return problems
