# -*- coding: utf-8 -*-
"""Niveles de la entrevista técnica: qué pool de preguntas se sortea.

Contrato (diseño 2026-12-10): el nivel decide QUÉ preguntas salen,
nunca cómo se evalúan. La rúbrica de §14bis.3, el auto-chequeo y
`interview.round_tally` no reciben el nivel y no cambian con él.

La declaración vive en `interview-levels.yaml`, al lado del banco:

    version: 1.0
    levels:
      junior:   { base: L1, plus: [Q-06, Q-08] }
      advanced: { base: L2, plus: [] }

`base` es una regla de dificultad, no una lista de ids: una L1 que se
agregue después a interview-bank.yaml entra sola en junior. `plus`
suma puntuales que quedan fuera de la regla.

Por qué esta función existe en un módulo aparte y no en interview.py:
ese archivo (y el banco) están en la lista de no tocar. El filtrado
ocurre ANTES de que las preguntas lleguen a `pick_round`/`pick_single`,
que siguen sin saber que existe un nivel.

Todo lo que puede estar roto se descubre acá, al cargar, y no en medio
de una entrevista: nivel inexistente, `plus` que no está en el banco,
`plus` que ya cumple el `base`. Por eso las tres condiciones levantan
ValueError con el nombre del culpable en el mensaje, en vez de filtrar
en silencio.
"""

import sys
from pathlib import Path

import yaml

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

HERE = Path(__file__).resolve().parent
LEVELS_PATH = HERE / "interview-levels.yaml"

# Mismo criterio que academiaMode() (console/shell.js): el default es
# junior, que es el que prepara una posición entry-level.
DEFAULT_LEVEL = "junior"


def load_levels(path=None):
    """Lee la declaración -> {"junior": {"base", "plus"}, "advanced": ...}.

    Sólo devuelve los bloques con `base`: así una clave de metadata
    (`version`) no se cuela como si fuera un nivel.
    """
    p = Path(path) if path else LEVELS_PATH
    data = load_content_yaml(p) or {}
    levels = data.get("levels")
    if not isinstance(levels, dict) or not levels:
        raise ValueError(f"{p.name}: falta el bloque `levels`")
    out = {}
    for name, cfg in levels.items():
        if not isinstance(cfg, dict) or not cfg.get("base"):
            raise ValueError(f"{p.name}: nivel {name!r} sin `base`")
        out[name] = {"base": cfg["base"],
                     "plus": list(cfg.get("plus") or [])}
    if DEFAULT_LEVEL not in out:
        raise ValueError(f"{p.name}: falta el nivel default "
                         f"{DEFAULT_LEVEL!r}")
    return out


def pool_for(questions, level=None, path=None):
    """`questions` recortadas al nivel; `None` -> DEFAULT_LEVEL.

    El orden se conserva (primero las del `base`, después las `plus`),
    así dos llamadas con el mismo nivel devuelven la misma lista y el
    sorteo sigue siendo lo único aleatorio.

    ValueError si el nivel no existe o si la declaración no cierra
    contra el banco.
    """
    levels = load_levels(path)
    name = DEFAULT_LEVEL if level is None else level
    if name not in levels:
        raise ValueError(f"Nivel desconocido: {name!r} "
                         f"(usa uno de: {', '.join(sorted(levels))})")

    cfg = levels[name]
    base = [q for q in questions if q["difficulty"] == cfg["base"]]
    in_base = {q["id"] for q in base}

    for qid in cfg["plus"]:
        if not any(q["id"] == qid for q in questions):
            raise ValueError(f"Nivel {name!r}: `plus` {qid!r} no existe "
                             "en el banco de preguntas")
        if qid in in_base:
            raise ValueError(f"Nivel {name!r}: `plus` {qid!r} ya entra "
                             "por el `base` (duplicado)")

    plus_ids = set(cfg["plus"])
    plus = [q for q in questions if q["id"] in plus_ids]
    return base + plus
