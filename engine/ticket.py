"""
El ciclo de vida del ticket (SPEC-v2, recursos externos del 2026-10-12).

QUÉ PROBLEMA RESUELVE
──────────────────────
Hasta acá, "trabajar SC-001" era: abrís la consola, escribís queries, al
final corrés `close.py` y escribís un informe largo. No había un momento
donde el sistema preguntara "¿tomás este caso?" ni "¿es real o no?" antes
del informe completo.

Un SOC real no funciona así (LetsDefend, TryHackMe SOC Simulator): la
mayoría de las alertas que llegan a una cola son falsos positivos, y se
cierran en minutos con una justificación corta. El informe L2 completo —
hipótesis, TTPs, alcance, escalado— es el camino de la minoría de casos que
SÍ son reales. Tratar cada alerta como si mereciera el tratamiento completo
no es más riguroso: es entrenar mal el reflejo de triage, que es la primera
habilidad de un L1/L2, antes que investigar a fondo.

EL ESTADO DEL TICKET
─────────────────────
    new          → llegó, nadie la tomó
    in_progress  → el analista la tomó, está investigando
    closed       → tiene veredicto y está cerrada

Y el veredicto, una vez que se decide cerrar:
    verdict: "TP" | "FP"
    verdict_reason: por qué (obligatorio, con un mínimo de caracteres —
                    mismo patrón que `error_cost` en los drills de criterio)

LA FRONTERA DE AISLAMIENTO, APLICADA ACÁ (SPEC §4.2 / scenarios/ISOLATION.md)
──────────────────────────────────────────────────────────────────────────
Este módulo NO sabe si el veredicto del analista es correcto. No puede
saberlo: la respuesta vive en `answer-key.yaml`, que solo lee el subagente
evaluador al cerrar el caso, nunca el servidor ni este módulo. Comparar acá
sería la misma fuga que comparar una query contra la clave en el motor.

Lo que este módulo hace es registrar la decisión, igual que `api_timeline_add`
registra un hecho del timeline sin validar si es correcto — "esa diferencia
es justamente lo que evalúa la rúbrica" (server.py, el mismo comentario que
ya existe para el timeline, repetido acá porque es el mismo principio).

EL GATE: FP cierra, TP abre el checklist L2
────────────────────────────────────────────
Si el veredicto es FP, el caso se cierra ahí — no se exige el checklist L2
ni el informe completo, porque descartar un falso positivo con una buena
justificación ES el trabajo completo para ese caso.

Si el veredicto es TP, recién ahí `report_unlocked()` habilita el informe.
Si el analista cerró como FP un caso que en realidad era TP (o viceversa),
eso no lo sabe el servidor — lo sabe el evaluador, al leer answer-key.yaml,
y rubrics/L2.yaml#false_negatives ya penaliza desproporcionadamente
"cerró el caso como falso positivo" cuando no correspondía (peso 15,
`penalty: disproportionate`). No hace falta un criterio de evaluación
nuevo: el veredicto explícito simplemente le da al evaluador una señal más
clara que la que tenía antes, que era inferirlo de la prosa del informe.
"""

from datetime import datetime, timezone

import i18n_msg  # noqa: E402  (engine/: tr() de los mensajes, spec i18n Fase 3)

STATUSES = ("new", "in_progress", "closed")
VERDICTS = ("TP", "FP")

# Mismo umbral que exige `training/progress_track.py` y el bloque 4 para el
# costo del error de un drill: una justificación de una palabra no es una
# justificación.
MIN_REASON_CHARS = 20


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_ticket(session):
    """
    El campo `ticket` en la sesión, con sus defaults.

    Mismo patrón que `Lab.load_session()` ya usa para `timeline`/`pinned`:
    `setdefault`, no migración. Una sesión de antes de esta función sigue
    cargando sin romperse — el progreso real no se toca por un cambio de
    esquema.

    `alert_id` y `playbook_progress` (Monitoring, 2026-10-14): qué alerta
    del catálogo es este ticket, y el historial append-only de lo que el
    analista fue respondiendo en el playbook. `ensure_ticket()` NO los
    toca — migrar una sesión vieja no es reiniciar el intento. Quién los
    limpia de vuelta es `restart()`, cuando se juega todo desde cero.
    """
    session.setdefault("ticket", {
        "status": "new",
        "taken_at": None,
        "verdict": None,
        "verdict_reason": None,
        "closed_at": None,
        "alert_id": None,
        "playbook_progress": [],
    })
    t = session["ticket"]
    # Una sesión creada ANTES de esta extensión ya tiene la clave
    # "ticket" (con sus 5 campos viejos) — el setdefault de arriba no la
    # toca, porque la clave ya existe. Sin esto, t["playbook_progress"]
    # revienta con KeyError en cualquier ticket que ya estuviera
    # `in_progress` o `closed` antes de esta ronda.
    t.setdefault("alert_id", None)
    t.setdefault("playbook_progress", [])
    return t


def take(session):
    """
    Tomar ownership de la alerta. 'new' → 'in_progress'.

    Tomar un caso dos veces no es un error — es releer el mismo botón, y
    LetsDefend lo permite sin quejarse. Lo que sí importa es que
    `taken_at` quede fijo en la PRIMERA vez: es el dato que mide cuánto
    tardó el analista en empezar, no cuántas veces volvió a mirar.
    """
    t = ensure_ticket(session)
    if t["status"] == "closed":
        return {"ok": False,
                "error": i18n_msg.tr("srv.ticket.closed.not.retaken")}
    if t["status"] == "new":
        t["status"] = "in_progress"
        t["taken_at"] = now()
    return {"ok": True, "ticket": t}


def submit_verdict(session, verdict, reason):
    """
    Cierra el ticket con un veredicto TP/FP y su justificación.

    No valida si el veredicto es CORRECTO — eso no lo sabe el servidor (ver
    el docstring del módulo). Valida solo que la forma de la respuesta sea
    la de una decisión real: un valor de la lista cerrada, una justificación
    con sustancia.
    """
    t = ensure_ticket(session)

    if t["status"] == "closed":
        return {"ok": False, "error": i18n_msg.tr("srv.ticket.closed")}
    if t["status"] == "new":
        return {"ok": False,
                "error": i18n_msg.tr("srv.ticket.take.first")}

    verdict = (verdict or "").strip().upper()
    if verdict not in VERDICTS:
        return {"ok": False,
                "error": i18n_msg.tr("srv.ticket.verdict.one.of",
                                     p1=", ".join(VERDICTS))}

    reason = (reason or "").strip()
    if len(reason) < MIN_REASON_CHARS:
        return {"ok": False,
                "error": i18n_msg.tr("srv.ticket.verdict.reason.short",
                                     p1=MIN_REASON_CHARS)}

    t["status"] = "closed"
    t["verdict"] = verdict
    t["verdict_reason"] = reason
    t["closed_at"] = now()
    return {"ok": True, "ticket": t}


def restart(session):
    """
    Reiniciar un ticket cerrado: la alerta vuelve a empezar desde cero.

    Existe por la misma razón que `/api/timeline/remove` existe: el
    analista se puede equivocar. Pero donde el viejo `reopen()` corregía
    el veredicto y dejaba la alerta en Investigation, `restart()`
    (2026-12-11: "si te equivocaste lo mejor sería volver a
    empezar, eso refuerza más la pedagogía") deshace el intento COMPLETO:

    - el ticket vuelve a 'new': sin taken_at, sin veredicto, sin
      alert_id y sin progreso de playbook — se juega entero de nuevo;
    - las queries y el timeline hechos DURANTE la alerta (>= taken_at)
      se descartan: si quedaran, la dimensión 8 de la rúbrica —
      "playbook antes de investigar", que compara contra la PRIMERA
      query de la sesión — daría siempre 0 en el segundo intento;
    - los hints vuelven a 0.

    Lo de ANTES de la alerta (otro caso u otra alerta de la misma
    sesión) no se toca. El aislamiento de dispositivos lo libera el
    servidor al reiniciar (edr.release_containment_for_alert): este
    módulo no sabe nada de hosts, igual que no sabe de informes.
    """
    t = ensure_ticket(session)
    if t["status"] != "closed":
        return {"ok": False, "error": i18n_msg.tr("srv.ticket.not.closed")}
    since = t["taken_at"]

    t["status"] = "new"
    t["taken_at"] = None
    t["verdict"] = None
    t["verdict_reason"] = None
    t["closed_at"] = None
    t["alert_id"] = None
    t["playbook_progress"] = []

    if since:
        session["queries"] = [q for q in (session.get("queries") or [])
                              if q.get("ts", "") < since]
        session["timeline"] = [e for e in (session.get("timeline") or [])
                               if e.get("added", "") < since]
    session["hints_used"] = 0
    return {"ok": True, "ticket": t, "cleared_since": since}


def playbook_completed_before_investigating(session):
    """
    ¿Terminó el triage del playbook antes de empezar a investigar en la
    consola? Dimensión 8 de la rúbrica L2 (fidelidad de proceso) — mide
    ORDEN, no contenido: `playbook-generic.yaml` no corrige ninguna
    respuesta (ver su propio docstring), así que esto nunca juzga qué
    eligió el analista en el árbol, solo cuándo.

    True si:
    - nunca investigó (sin queries) pero sí abrió el playbook — está en
      curso, no es una falla.
    - el último paso registrado del playbook ocurrió antes (o al mismo
      tiempo) que la primera query.

    False si nunca abrió el playbook, o si la primera query es anterior
    al último paso del playbook.
    """
    t = ensure_ticket(session)
    progress = t["playbook_progress"]
    queries = session.get("queries", [])

    if not progress:
        return False  # nunca abrió el playbook

    terminal_ts = progress[-1]["ts"]
    if not queries:
        return True  # completó (hasta ahora) el playbook, no investigó aún

    first_query_ts = queries[0]["ts"]
    return terminal_ts <= first_query_ts


def report_unlocked(session):
    """
    ¿Se puede acceder al informe L2 completo?

    Solo con veredicto TP. Un FP no necesita el checklist de 15 preguntas:
    la justificación corta del veredicto ES el cierre completo de ese caso,
    igual que en un SOC real la mayoría de las alertas no generan un
    informe de incidente.
    """
    t = ensure_ticket(session)
    return t["status"] == "closed" and t["verdict"] == "TP"
