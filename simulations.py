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

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
SIMULATIONS_FILE = ROOT / "training" / "simulations.yaml"


def load_simulations():
    doc = yaml.safe_load(SIMULATIONS_FILE.read_text(encoding="utf-8"))
    return doc["situations"]


def grade(answer, key):
    """
    answer: lista ordenada de ids elegidos por el alumno (hasta 4).
    key: {"required_before": [[a,b],...], "relevant": [id,...]}.

    Devuelve (score 0-100, notes: list[(area, verdict, text)]).
    """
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

    # ── required_before: 40 puntos repartidos entre los pares ─────────
    pairs = key.get("required_before", [])
    if pairs:
        per_pair = 40 / len(pairs)
        for a, b in pairs:
            has_a, has_b = a in positions, b in positions
            if has_a and has_b:
                if positions[a] < positions[b]:
                    score += per_pair
                    notes.append(("orden", "ok",
                                  f"'{a}' antes de '{b}': correcto."))
                else:
                    notes.append(("orden", "violated",
                                  f"Pusiste '{b}' antes de '{a}', y el "
                                  f"orden correcto es al revés."))
            elif has_a or has_b:
                # Falta SOLO uno: no se violó activamente el orden, pero
                # tampoco se demostró el criterio. Pesa menos que una
                # violación activa.
                score += per_pair * 0.5
                faltante = a if not has_a else b
                notes.append(("orden", "missing",
                              f"Para aplicar el criterio de '{a}' antes "
                              f"de '{b}' hace falta elegir los dos; te "
                              f"faltó '{faltante}'."))
            else:
                # Faltan los DOS: ni se violó ni se aplicó el criterio.
                # Sin crédito — a diferencia de "falta uno", acá no hubo
                # ningún intento de aplicarlo.
                notes.append(("orden", "missing",
                              f"No elegiste ni '{a}' ni '{b}' — no se "
                              f"puede evaluar ese criterio de orden."))

    # ── relevant incluidos: 30 puntos repartidos ───────────────────────
    relevant = key.get("relevant", [])
    if relevant:
        per_item = 30 / len(relevant)
        for r in relevant:
            if r in positions:
                score += per_item
            else:
                notes.append(("relevante", "missing",
                              f"'{r}' era un paso relevante y no lo "
                              f"elegiste."))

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
            notes.append(("distractor", "distractor",
                          f"'{d}' no era uno de los pasos relevantes de "
                          f"esta situación."))

    return max(0, min(100, round(score))), notes
