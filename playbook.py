"""
Motor del playbook genérico de Monitoring (spec
2026-10-14-monitoring-casos-playbook-design.md §4).

Mismo principio que drill.py/simulations.py: funciones puras, sin
Flask, sin corrección — ESTE árbol no tiene clave, porque ninguna rama
es "la incorrecta" (ver el YAML). Lo único que hace este módulo es
navegar y dejar constancia de por dónde pasó el analista.

AISLAMIENTO: no hay nada que proteger acá — a diferencia de
drill.py/simulations.py, playbook-generic.yaml no tiene una sección
`key:` separada del enunciado. Todo el árbol se puede servir entero,
siempre.
"""

from pathlib import Path

import yaml

from ticket import ensure_ticket, now
import i18n_msg  # noqa: E402  (engine/: tr() de los mensajes, spec i18n Fase 3)
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

ROOT = Path(__file__).resolve().parent
PLAYBOOK_FILE = ROOT / "training" / "playbook-generic.yaml"


def load_playbook():
    return load_content_yaml(PLAYBOOK_FILE)


def _labels_por_idioma(node_id):
    """Por cada opción del nodo (en orden), sus etiquetas en castellano y en
    inglés: el paso se acepta en cualquiera de los dos idiomas."""
    docs = [yaml.safe_load(PLAYBOOK_FILE.read_text(encoding="utf-8"))]
    en = PLAYBOOK_FILE.with_name(f"{PLAYBOOK_FILE.stem}.en{PLAYBOOK_FILE.suffix}")
    try:
        docs.append(yaml.safe_load(en.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        pass
    por_opcion = []
    for doc in docs:
        opts = (((doc or {}).get("nodes") or {}).get(node_id) or {}).get("options") or []
        for i, o in enumerate(opts):
            if i == len(por_opcion):
                por_opcion.append(set())
            if i < len(por_opcion) and isinstance(o, dict):
                por_opcion[i].add(o.get("label"))
    return por_opcion


def node(playbook, node_id):
    n = playbook["nodes"].get(node_id)
    if n is None:
        return None
    return {"id": node_id, **n}


def advance(session, node_id, choice_label):
    """
    Busca `choice_label` entre las opciones del nodo `node_id`, registra
    el paso en session["ticket"]["playbook_progress"], y devuelve el
    nodo siguiente (o terminal).

    No valida si la elección fue "buena" — solo si existe como opción
    real de ESE nodo. Elegir algo que no es una opción válida es un
    error de forma (un bug de frontend, un id viejo), no una respuesta
    incorrecta.
    """
    playbook = load_playbook()
    current = node(playbook, node_id)
    if current is None:
        return {"ok": False,
                "error": i18n_msg.tr("srv.playbook.get.existe.nodo",
                                     node_id=node_id)}
    if current.get("terminal"):
        return {"ok": False,
                "error": i18n_msg.tr("srv.playbook.node.terminal",
                                     node_id=node_id)}

    labels = _labels_por_idioma(node_id)
    match = next((o for i, o in enumerate(current["options"])
                  if o["label"] == choice_label
                  or (i < len(labels) and choice_label in labels[i])), None)
    if match is None:
        valid = ", ".join(o["label"] for o in current["options"])
        return {"ok": False,
                "error": i18n_msg.tr("srv.playbook.choice.invalid",
                                     choice_label=choice_label, valid=valid)}

    t = ensure_ticket(session)
    # `alert_id`: para que una evaluación futura (fuera de esta etapa)
    # pueda separar los pasos de una alerta de los de otra, si el
    # analista llegó a investigar más de una en la misma sesión.
    t["playbook_progress"].append(
        {"node": node_id, "label": choice_label, "ts": now(),
         "alert_id": t.get("alert_id")})

    next_node = node(playbook, match["next"])
    return {"ok": True, "node": next_node}
