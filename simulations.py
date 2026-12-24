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

QUÉ PESA CADA COSA (100 puntos)
─────────────────────────────────
  40  required_before — repartidos entre los pares de la clave
  30  relevant incluidos — repartidos entre los ids de `relevant`
  30  distractores evitados — se resta por cada paso elegido que NO
      está en `relevant`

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


# Las tres clases de opción descartada (S2). El id viaja en la clave; el
# nombre, en el idioma del usuario, es lo que ve el alumno.
WHY_NOT_KINDS = (
    "irrelevant",   # no aporta a esta situación
    "late",         # sirve, pero después o no entre estos 4
    "bad",          # daña o salta la investigación
)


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
    key: {"required_before": [[a,b],...], "relevant": [id,...]}.
    labels: {id: texto legible}, opcional — las notas nombran el label
        en vez del id interno (hallazgo de la revisión final: el
        alumno nunca ve `dc_origin` en la UI, solo "Revisar de qué
        origen vienen los 847 fallos"; una nota con el id crudo es
        indescifrable para quien respondió). Sin `labels`, se mantiene
        el comportamiento anterior (el id crudo entre comillas), para
        no romper a quien llame a `grade()` sin pasarlo.

    Devuelve (score 0-100, notes: list[(area, verdict, text)]).
    """
    labels = labels or {}

    def fmt(item_id):
        return f"'{labels.get(item_id, item_id)}'"

    notes = []
    score = 0.0

    # Ids duplicados no se cuentan dos veces como "relevante incluido":
    # un alumno que repite el mismo id 4 veces no demuestra haber
    # elegido 4 pasos distintos.
    seen = set()
    distinct = []
    for item in answer:
        if item not in seen:
            distinct.append(item)
            seen.add(item)

    positions = {item: i for i, item in enumerate(answer)}
    relevant = key.get("relevant", [])

    # ── required_before: 40 puntos repartidos entre los pares ─────────
    #
    # La restricción es CONDICIONAL ("si elegís los dos, este va antes
    # que aquel" — SPEC-v2-APP.md §3.4), no una exigencia de elegir
    # ambos ids. Si el id que falta no es uno de los `relevant`, no
    # tiene sentido pedirle al alumno que lo elija solo para satisfacer
    # el orden: esa omisión ya se cobra, una sola vez, en la categoría
    # `relevant` de abajo. Cobrarla también acá le niega el 100 a quien
    # responde exactamente las 4 opciones relevantes en un orden válido
    # (hallazgo de la revisión final, 2026-10-13: pasaba en 5 de las 8
    # situaciones reales).
    pairs = key.get("required_before", [])
    if pairs:
        per_pair = 40 / len(pairs)
        for a, b in pairs:
            has_a, has_b = a in positions, b in positions
            if has_a and has_b:
                if positions[a] < positions[b]:
                    score += per_pair
                    notes.append(("orden", "ok",
                                  i18n_msg.tr("srv.simulations.order.ok",
                                              first=fmt(a), second=fmt(b))))
                else:
                    notes.append(("orden", "violated",
                                  i18n_msg.tr("srv.simulations.order.violated",
                                              first=fmt(a), second=fmt(b))))
            elif has_a or has_b:
                faltante = a if not has_a else b
                if faltante not in relevant:
                    # El id que falta ni siquiera era relevante elegirlo:
                    # la restricción queda satisfecha por defecto.
                    score += per_pair
                    notes.append(("orden", "ok",
                                  i18n_msg.tr("srv.simulations.order.na",
                                              first=fmt(a), second=fmt(b),
                                              missing=fmt(faltante))))
                else:
                    # Falta SOLO uno, y SÍ era relevante elegirlo: no se
                    # violó activamente el orden, pero tampoco se
                    # demostró el criterio. Pesa menos que una violación
                    # activa.
                    score += per_pair * 0.5
                    notes.append(("orden", "missing",
                                  i18n_msg.tr("srv.simulations.order.one",
                                              first=fmt(a), second=fmt(b),
                                              missing=fmt(faltante))))
            else:
                # Faltan los DOS: ni se violó ni se aplicó el criterio.
                # Sin crédito — a diferencia de "falta uno", acá no hubo
                # ningún intento de aplicarlo.
                notes.append(("orden", "missing",
                              i18n_msg.tr("srv.simulations.order.both",
                                          first=fmt(a), second=fmt(b))))

    # ── relevant incluidos: 30 puntos repartidos ───────────────────────
    if relevant:
        per_item = 30 / len(relevant)
        for r in relevant:
            if r in positions:
                score += per_item
            else:
                notes.append(("relevante", "missing",
                              i18n_msg.tr("srv.simulations.relevant.missing",
                                          item=fmt(r))))

    # ── distractores evitados: 30 puntos de base, se resta por cada uno
    # elegido ────────────────────────────────────────────────────────
    # "Evitar distractores" es una categoría con puntaje propio, igual
    # que `required_before` y `relevant` — no elegir ninguno vale los
    # 30 puntos completos; el descuento es lo que pasa cuando SÍ se
    # elige alguno. La base solo se otorga si se eligió algo: una
    # secuencia vacía no "evitó distractores con mérito", simplemente
    # no eligió nada.
    if distinct:
        score += 30
    distractors = [item for item in distinct if item not in relevant]
    if distractors:
        # Repartido sobre los slots ocupados (hasta 4), no sobre el total
        # de distractores posibles: cada slot gastado en un distractor
        # cuesta lo mismo, elegir 1 o elegir 4 escala igual.
        per_slot = 30 / max(len(distinct), 1)
        for d in distractors:
            score -= per_slot
            text = i18n_msg.tr("srv.simulations.distractor", item=fmt(d))
            # S2 (ola 3): si la clave trae el "por qué no" de esta opción,
            # la nota dice de qué clase de descarte se trataba y por qué.
            # Sin esa entrada, la nota queda genérica como antes.
            why = why_not_text(key, d)
            if why:
                text += " " + i18n_msg.tr("srv.simulations.why.not", why=why)
            notes.append(("distractor", "distractor", text))

    return max(0, min(100, round(score))), notes
