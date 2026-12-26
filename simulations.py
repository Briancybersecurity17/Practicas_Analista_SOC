"""
Motor del bloque 5: simulaciones de decisión (SPEC-v2 §3.4).

Mismo principio que drill.py y escalate.py: una función de corrección
pura, sin Flask, sin estado, para que la consola y (si algún día existe)
una CLI califiquen siempre igual.

ORDEN PARCIAL, NO COINCIDENCIA (§3.4)
──────────────────────────────────────
La clave no dice "el paso 1 tiene que ser X". Dice pares `[antes,
despues]`: si el alumno eligió los dos, tienen que aparecer en ese orden
relativo. Cualquier secuencia que respete todos los pares puntúa
completo en esa parte, sin importar la posición exacta de cada paso. Es
el mismo principio que resolvió §11.3 ("coherencia sobre coincidencia")
para la matriz de acción.

QUÉ PASOS SE PIDEN
──────────────────
`relevant` son los primeros pasos, uno por casillero. Una entrada puede
ser una lista de equivalentes (vale cualquiera; el par de orden se escribe
con el primero). Fuera de ellos, `why_not` dice de qué clase es cada paso:
`valid` (aceptable: no resta ni suma), `late` e `irrelevant` (restan) y
`bad` (resta y además pone tope a la nota).

QUÉ PESA CADA COSA (100 puntos)
─────────────────────────────────
  40  required_before — repartidos entre los pares de la clave
  30  relevant incluidos — repartidos entre los ids de `relevant`
  30  distractores evitados — se resta por cada paso elegido que no
      está en `relevant` ni es aceptable
  55  tope si se eligió algún paso `bad` (por debajo del aprobado)

AISLAMIENTO: esta función recibe `key` ya resuelta por quien la llama.
No lee YAML ni decide qué se manda al navegador — eso es
responsabilidad del caller (server.py), igual que `drill.grade` y
`escalate.grade`.
"""

import random
from pathlib import Path

import yaml

import sys  # noqa: E402
_ENGINE = Path(__file__).resolve().parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)
import i18n_msg  # noqa: E402  (tr() del feedback, según el idioma del usuario)

ROOT = Path(__file__).resolve().parent
SIMULATIONS_FILE = ROOT / "training" / "simulations.yaml"


def load_simulations():
    doc = load_content_yaml(SIMULATIONS_FILE)
    return doc["situations"]


def shuffled_options(sim_id, options, key=None):
    """
    Las `options` de una situación, en un orden que NO es el del YAML.

    Hallazgo de la revisión final (2026-10-13): el YAML cura primero las
    opciones relevantes y después los distractores, por legibilidad del
    archivo. Servirlas en ese mismo orden convierte "clickear las
    primeras 4, en orden" en una estrategia que aprueba sin leer nada —
    pasaba en las 8 situaciones reales. Mezclar rompe esa correlación.

    Determinística por `sim_id` (misma mezcla cada vez que se llama con
    el mismo id): un intento se puede revisar después mirando la sesión
    guardada, sin que el orden mostrado haya sido distinto en cada carga.

    Con `key`, además se garantiza que la mezcla elegida no deja que
    "las primeras 4, en el orden servido" por sí solas alcancen el
    umbral de aprobación (60/100): un shuffle al azar puede, por pura
    coincidencia aritmética, converger a un puntaje alto sin que el
    alumno haya mirado la situación. Se prueban variantes de la seed
    hasta encontrar una que no lo permita — mismo id de situación sigue
    dando mezclas reproducibles entre sí, solo cambia cuál.
    """
    def shuffle_with(seed):
        rnd = random.Random(seed)
        out = list(options)
        rnd.shuffle(out)
        return out

    shuffled = shuffle_with(sim_id)
    if key is None:
        return shuffled

    attempt = 0
    while True:
        first_four = [o["id"] for o in shuffled[:4]]
        score, _ = grade(first_four, key)
        if score < 60 or attempt >= 50:
            return shuffled
        attempt += 1
        shuffled = shuffle_with(f"{sim_id}::{attempt}")


# Las clases de opción que no está en `relevant` (S2). El id viaja en la
# clave; el nombre, en el idioma del usuario, es lo que ve el alumno.
WHY_NOT_KINDS = (
    "irrelevant",   # no aporta a esta situación
    "late",         # sirve, pero después o no entre estos 4
    "bad",          # daña o salta la investigación
    "valid",        # aceptable: un líder de turno no lo corregiría
)

# Nota máxima con un paso dañino en la secuencia: queda bajo el aprobado (60).
BAD_CAP = 55


def relevant_slots(key):
    """`relevant` como lista de grupos: cada uno son pasos equivalentes."""
    return [list(r) if isinstance(r, list) else [r]
            for r in key.get("relevant", [])]


def why_not_text(key, option_id):
    """El "por qué no" de una opción descartada, con su clase al frente.

    Devuelve "" si la clave no tiene entrada para esa opción (una clave
    anterior a S2, o una opción relevante): quien llama cae en la nota
    genérica, no revienta.
    """
    entry = (key.get("why_not") or {}).get(option_id)
    if not isinstance(entry, dict):
        return ""
    text = " ".join(str(entry.get("text", "")).split())
    if not text:
        return ""
    kind = entry.get("kind")
    kind = (i18n_msg.tr("srv.simulations.kind." + kind)
            if kind in WHY_NOT_KINDS else "")
    return f"({kind}) {text}" if kind else text


def grade(answer, key, labels=None):
    """
    answer: lista ordenada de ids elegidos por el alumno (hasta 4).
    key: {"required_before": [[a,b],...], "relevant": [id | [id,...]],
          "why_not": {id: {kind, text}}}.
    labels: {id: texto legible}, opcional — las notas nombran el label
        en vez del id interno. Sin `labels`, va el id entre comillas.

    Devuelve (score 0-100, notes: list[(area, verdict, text)]).
    """
    out = grade_detail(answer, key, labels)
    return out["score"], out["notes"]


def grade_detail(answer, key, labels=None):
    """
    Lo mismo que `grade`, con lo que muestra la pantalla de resultado:
    {"score", "notes",
     "breakdown": {"order", "coverage", "discards", "capped"},
     "picks": [{"id", "status", "why"}]}  — un elemento por paso elegido.

    `status`: counts (suma), valid (no resta), late, irrelevant, bad, o
    extra (descartado sin `why_not` en la clave).
    """
    labels = labels or {}

    def fmt(item_id):
        return f"'{labels.get(item_id, item_id)}'"

    slots = relevant_slots(key)
    # Cada equivalente se lee como el primero de su grupo.
    canon = {member: group[0] for group in slots for member in group}
    relevant = [group[0] for group in slots]
    why_not = key.get("why_not") or {}

    # Ids duplicados no se cuentan dos veces como paso elegido.
    distinct = list(dict.fromkeys(answer))

    positions = {}  # id canónico -> posición en la secuencia
    used = {}       # id canónico -> id que el alumno puso
    for i, item in enumerate(answer):
        c = canon.get(item, item)
        positions.setdefault(c, i)
        used.setdefault(c, item)

    def name(c):
        return fmt(used.get(c, c))

    notes = []
    order = coverage = discards = 0.0

    # ── required_before: 40 puntos repartidos entre los pares ─────────
    #
    # La restricción es CONDICIONAL ("si elegís los dos, este va antes
    # que aquel" — SPEC-v2-APP.md §3.4). Si el id que falta no es de los
    # pedidos, la restricción se da por cumplida y no genera nota: la
    # pantalla solo habla de pasos pedidos o elegidos.
    pairs = key.get("required_before", [])
    if pairs:
        per_pair = 40 / len(pairs)
        for a, b in pairs:
            a, b = canon.get(a, a), canon.get(b, b)
            has_a, has_b = a in positions, b in positions
            if has_a and has_b:
                if positions[a] < positions[b]:
                    order += per_pair
                    notes.append(("orden", "ok",
                                  i18n_msg.tr("srv.simulations.order.ok",
                                              first=name(a), second=name(b))))
                else:
                    notes.append(("orden", "violated",
                                  i18n_msg.tr("srv.simulations.order.violated",
                                              first=name(a), second=name(b))))
            elif has_a or has_b:
                faltante = a if not has_a else b
                if faltante not in relevant:
                    order += per_pair
                else:
                    # Falta SOLO uno, y sí se pedía: no se violó el orden,
                    # pero tampoco se demostró el criterio.
                    order += per_pair * 0.5
                    notes.append(("orden", "missing",
                                  i18n_msg.tr("srv.simulations.order.one",
                                              first=name(a), second=name(b),
                                              missing=name(faltante))))
            elif a in relevant and b in relevant:
                notes.append(("orden", "missing",
                              i18n_msg.tr("srv.simulations.order.both",
                                          first=name(a), second=name(b))))
            elif a in relevant or b in relevant:
                notes.append(("orden", "missing",
                              i18n_msg.tr("srv.simulations.order.skipped",
                                          first=name(a if a in relevant else b))))

    # ── relevant incluidos: 30 puntos repartidos ───────────────────────
    if relevant:
        per_item = 30 / len(relevant)
        for group in slots:
            if group[0] in positions:
                coverage += per_item
            else:
                item = i18n_msg.tr("srv.simulations.or").join(
                    fmt(m) for m in group)
                notes.append(("relevante", "missing",
                              i18n_msg.tr("srv.simulations.relevant.missing",
                                          item=item)))

    # ── descartes: 30 puntos de base, se resta por cada paso que sobra ─
    # La base solo se otorga si se eligió algo.
    picks = []
    counted = set()
    for item in distinct:
        c = canon.get(item)
        if c is not None and c not in counted:
            counted.add(c)
            status = "counts"
        elif c is not None:
            status = "valid"   # el segundo de dos equivalentes
        else:
            kind = (why_not.get(item) or {}).get("kind")
            status = kind if kind in WHY_NOT_KINDS else "extra"
        why = "" if status == "counts" else why_not_text(key, item)
        if status == "valid" and c is not None:
            why = i18n_msg.tr("srv.simulations.alt")
        picks.append({"id": item, "status": status, "why": why})

    if distinct:
        discards = 30.0
        # Repartido sobre los slots ocupados: cada uno gastado de más
        # cuesta lo mismo.
        per_slot = 30 / len(distinct)
        for pick in picks:
            status, why = pick["status"], pick["why"]
            if status == "counts":
                continue
            if status == "valid":
                text = i18n_msg.tr("srv.simulations.valid",
                                   item=fmt(pick["id"]))
                area = verdict = "valid"
            else:
                discards -= per_slot
                text = i18n_msg.tr("srv.simulations.distractor",
                                   item=fmt(pick["id"]))
                area = verdict = "distractor"
            if why:
                key_id = ("srv.simulations.why.yes" if status == "valid"
                          else "srv.simulations.why.not")
                text += " " + i18n_msg.tr(key_id, why=why)
            notes.append((area, verdict, text))

    score = max(0, min(100, round(order + coverage + discards)))
    capped = score > BAD_CAP and any(p["status"] == "bad" for p in picks)
    if capped:
        score = BAD_CAP
        notes.append(("tope", "violated",
                      i18n_msg.tr("srv.simulations.cap", cap=BAD_CAP)))

    breakdown = {"order": round(order, 1), "coverage": round(coverage, 1),
                 "discards": round(max(0.0, discards), 1), "capped": capped}
    return {"score": score, "notes": notes, "breakdown": breakdown,
            "picks": picks}
