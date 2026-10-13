"""
Modo `realtime` — tiempo real simulado (SPEC §5.3).

    from clock import RealtimeState, advance, visible_events, outcome

Lo que §5.3 define:

    "El adversario tiene un timeline con horas fijas. Tu tiempo de triage
     consume tiempo del escenario. Triage lento = el adversario llega más
     lejos."

La diferencia con `campaign` (§5.2) no es cosmética:

    campaign  → el recurso son los TURNOS. El adversario avanza cuando
                CERRÁS. Si pensás una hora, no pasa nada.
    realtime  → el recurso es el TIEMPO. El adversario avanza con el
                reloj. Si pensás una hora, el adversario avanzó una hora.

Dos decisiones de diseño que no son obvias:

**El reloj es simulado, no de pared.** Cada query cuesta un presupuesto de
minutos del escenario; pensar no cuesta. Si el reloj fuera real, el
ejercicio premiaría escribir rápido en vez de elegir bien la query — y
castigaría a quien lee la documentación, que es lo contrario de lo que se
quiere entrenar. Lo que consume tiempo es **actuar**, no deliberar.

**Las contenciones también cuestan.** Aislar un host no es instantáneo en
un SOC real: hay que encontrarlo en la consola, confirmar, esperar. Si
contener fuera gratis, la estrategia óptima sería contener todo de entrada.

§5.3 advierte: "No recomendado antes de tener soltura en `campaign` —
frustra sin enseñar." El CLI lo chequea y avisa.

FRONTERA DE AISLAMIENTO: este módulo trabaja con el timeline del
adversario (que es público: está en `adversaries/*.yaml`) y con el estado
de la sesión. No lee `events.yaml` ni `answer-key.yaml`.
"""

import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]

import yaml  # noqa: E402


# ── El presupuesto de tiempo ───────────────────────────────────────────
#
# Minutos de escenario que consume cada acción. Los números salen de lo
# que tarda cada cosa en un SOC real, no de balancear un juego:
#
#   · Una query bien escrita contra un SIEM: 2 minutos entre pensarla,
#     escribirla y leer el resultado.
#   · Una query con error de sintaxis: 1 minuto. Cuesta menos porque el
#     error es inmediato — pero cuesta, porque en un incidente real cada
#     intento fallido es tiempo perdido.
#   · Pedir una pista: 3 minutos. Es consultar a alguien más.
#   · Aislar un host: 5 minutos. Encontrarlo, confirmar, esperar al EDR.
#   · Deshabilitar una cuenta: 4 minutos. Hay que pedirlo a identity.
#   · Escribir el informe: 15 minutos.

COSTS = {
    "query": 2,
    "query_error": 1,
    "hint": 3,
    "contain_host": 5,
    "disable_account": 4,
    "block_ioc": 3,
    "report": 15,
}


@dataclass
class RealtimeState:
    """Estado de una partida en modo realtime."""

    scenario: str
    adversary: str
    # Reloj del escenario. Arranca en el momento de la alerta.
    started_at: str = ""
    clock_minutes: int = 0
    # Lo que el adversario ya ejecutó, por índice del timeline.
    adversary_step: int = 0
    # Lo que el analista contuvo, con el minuto en que lo hizo.
    contained: dict = field(default_factory=dict)
    # Bitácora: cada acción con su costo. Es el material del post-mortem.
    log: list = field(default_factory=list)
    finished: bool = False

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        known = {f: data[f] for f in cls.__dataclass_fields__ if f in data}
        return cls(**known)

    @property
    def clock(self):
        """El reloj del escenario como hora legible."""
        if not self.started_at:
            return f"T+{self.clock_minutes:>3} min"
        base = datetime.fromisoformat(self.started_at.replace("Z", "+00:00"))
        return (base + timedelta(minutes=self.clock_minutes)).strftime(
            "%H:%M UTC")


def load_timeline(adversary_spec):
    """
    Plan por turnos → timeline con minutos.

    El adversario de §6 está definido por turnos (`plan`), que es lo que
    necesita `campaign`. Para `realtime` hace falta CUÁNDO pasa cada cosa.

    Si el adversario declara `realtime_timeline`, se usa. Si no, se deriva
    del plan con un ritmo por defecto: el atacante no espera a que
    termines, pero tampoco ejecuta cinco fases en diez minutos.
    """
    if "realtime_timeline" in adversary_spec:
        return adversary_spec["realtime_timeline"]

    # Derivado: cada fase del plan arranca a un múltiplo del ritmo base.
    # 25 minutos entre fases modela un operador humano trabajando, no un
    # script automatizado.
    pace = adversary_spec.get("realtime_pace_minutes", 25)
    timeline = []
    for i, step in enumerate(adversary_spec.get("plan", [])):
        timeline.append({
            "at_minute": i * pace,
            "turn": step.get("turn", i + 1),
            "phase": step.get("phase", "?"),
            "goal": step.get("goal", ""),
            "actions": step.get("actions", []),
            "gives": step.get("gives", {}),
            "requires": step.get("requires", {}),
        })
    return timeline


def blocked_by_containment(step, state, gained=None):
    """
    ¿Este paso NO puede ejecutarse? Devuelve el motivo, o None.

    Dos razones distintas, y las dos importan:

    1. **Contención a tiempo.** El paso requiere un activo que el analista
       contuvo ANTES del minuto en que el paso iba a correr. Ese "antes"
       es todo el punto del modo: llegar tarde no sirve.

    2. **Cadena cortada.** El paso requiere un activo que el adversario
       nunca consiguió, porque el paso que lo entregaba fue bloqueado.

    La razón 2 faltaba en la primera versión, y producía un adversario
    imposible: contener WS-FIN-07 bloqueaba `credential_access` (que daba
    `svc_backup`), pero `lateral_movement` corría igual — usando una
    cuenta que el adversario nunca había robado. Es el mismo bug que
    `has_access()` en Fase 4: el estado del adversario tiene que ser
    consistente con lo que efectivamente logró.
    """
    requires = step.get("requires") or {}
    for kind, value in requires.items():
        if not value:
            continue
        key = str(value)

        when = state.contained.get(key)
        if when is not None and when <= step["at_minute"]:
            return key

        # ¿Lo tiene? El activo inicial de la cadena no lo entrega nadie:
        # es el punto de entrada. Si `gained` es None no se chequea
        # (compatibilidad con llamadas de solo-contención).
        if gained is not None and key not in gained:
            return f"cadena cortada: nunca obtuvo {key}"
    return None


def _collect_gained(timeline, upto_index, state):
    """
    Activos que el adversario tiene efectivamente en la mano.

    Se recalcula recorriendo el timeline desde el principio: un paso
    entrega sus `gives` solo si no fue bloqueado, y para saber si fue
    bloqueado hace falta lo que tenía hasta ese momento. De ahí que sea
    iterativo y no un simple filtro.
    """
    gained = set()
    # El primer paso no requiere nada: es el acceso inicial.
    for i, step in enumerate(timeline[:upto_index]):
        if blocked_by_containment(step, state, gained):
            continue
        for value in (step.get("gives") or {}).values():
            if value:
                gained.add(str(value))
    return gained


def advance(state, adversary_spec, to_minute=None):
    """
    Corre el reloj hasta `to_minute` y ejecuta lo que el adversario
    alcance a hacer en ese lapso.

    Devuelve la lista de pasos que se ejecutaron (para mostrárselos como
    alertas nuevas) y los que quedaron bloqueados por contención.
    """
    target = to_minute if to_minute is not None else state.clock_minutes
    timeline = load_timeline(adversary_spec)
    executed, blocked = [], []

    # Lo que el adversario ya tiene, recalculado desde el principio.
    gained = _collect_gained(timeline, state.adversary_step, state)

    for i, step in enumerate(timeline):
        if i < state.adversary_step:
            continue
        if step["at_minute"] > target:
            break

        reason = blocked_by_containment(step, state, gained)
        if reason:
            blocked.append({**step, "blocked_by": reason})
            state.adversary_step = i + 1
            continue

        executed.append(step)
        for value in (step.get("gives") or {}).values():
            if value:
                gained.add(str(value))
        state.adversary_step = i + 1

    state.clock_minutes = max(state.clock_minutes, target)
    return executed, blocked


def spend(state, action, detail="", minutes=None):
    """
    Consume tiempo del escenario por una acción del analista.

    Devuelve los minutos gastados. Toda acción queda en la bitácora: el
    post-mortem de §5.3 necesita poder decir "gastaste 34 de tus 60
    minutos en queries que no devolvieron nada".
    """
    cost = minutes if minutes is not None else COSTS.get(action, 1)
    before = state.clock_minutes
    state.clock_minutes += cost
    state.log.append({
        "at": before,
        "action": action,
        "detail": detail[:160],
        "cost": cost,
    })
    return cost


def contain(state, asset, kind="host"):
    """
    Registra una contención con el minuto en que ocurrió.

    El minuto importa: contener WS-FIN-07 en el minuto 20 detiene el paso
    que iba a correr en el 25; contenerlo en el 40 no detiene nada.
    """
    action = "contain_host" if kind == "host" else "disable_account"
    spend(state, action, asset)
    # El activo queda contenido DESPUÉS de pagar el costo: aislar lleva
    # tiempo, y el adversario puede actuar mientras.
    state.contained[str(asset)] = state.clock_minutes
    return state.clock_minutes


def pending_steps(state, adversary_spec):
    """Pasos del timeline que todavía no pasaron."""
    timeline = load_timeline(adversary_spec)
    return timeline[state.adversary_step:]


def outcome(state, adversary_spec):
    """
    Post-mortem: a dónde llegó el adversario y en qué se fue tu tiempo.

    No hay "ganaste/perdiste". §5.3 dice que el modo existe para dar
    presión realista; lo que enseña es la distribución del tiempo, que es
    la decisión que un L2 toma todo el día.
    """
    timeline = load_timeline(adversary_spec)
    executed = timeline[:state.adversary_step]

    # Se reconstruye paso a paso, igual que en advance(): un paso alcanzado
    # entrega sus activos, uno bloqueado corta la cadena.
    reached, stopped, gained = [], [], set()
    for step in executed:
        reason = blocked_by_containment(step, state, gained)
        if reason:
            stopped.append({**step, "blocked_by": reason})
            continue
        reached.append(step)
        for value in (step.get("gives") or {}).values():
            if value:
                gained.add(str(value))

    by_action = {}
    for entry in state.log:
        by_action[entry["action"]] = (by_action.get(entry["action"], 0)
                                      + entry["cost"])

    gained_by_kind = {}
    for step in reached:
        for kind, value in (step.get("gives") or {}).items():
            if value:
                gained_by_kind.setdefault(kind, []).append(value)

    # `objective` en adversaries/*.yaml es un dict con id/description/
    # reached_when, no un string. Se normaliza acá para que quien lo
    # muestre no tenga que saber la forma.
    raw_objective = adversary_spec.get("objective", "?")
    objective = (raw_objective.get("description")
                 or raw_objective.get("id", "?")
                 if isinstance(raw_objective, dict) else str(raw_objective))
    final_phase = reached[-1]["phase"] if reached else None
    completed = len(reached) >= len(timeline)

    return {
        "clock_minutes": state.clock_minutes,
        "clock": state.clock,
        "phases_reached": [s["phase"] for s in reached],
        "phases_stopped": [{"phase": s["phase"],
                            "blocked_by": s["blocked_by"]}
                           for s in stopped],
        "pending": [s["phase"] for s in pending_steps(state, adversary_spec)],
        "gained": gained_by_kind,
        "objective": objective,
        "objective_reached": completed,
        "final_phase": final_phase,
        "time_by_action": by_action,
        "contained": dict(state.contained),
        "log": list(state.log),
    }


def time_analysis(state):
    """
    En qué se fue el tiempo, y qué de eso fue desperdicio.

    Esta es la devolución que el modo produce y que ningún otro modo
    puede: en `cases` nadie te dice que gastaste 12 minutos en queries
    con error de sintaxis.
    """
    by_action = {}
    for entry in state.log:
        by_action[entry["action"]] = (by_action.get(entry["action"], 0)
                                      + entry["cost"])

    total = sum(by_action.values()) or 1
    wasted = by_action.get("query_error", 0)
    notes = []

    if wasted:
        pct = round(wasted / total * 100)
        notes.append(
            f"{wasted} min ({pct}%) se fueron en queries con error de "
            f"sintaxis. En un incidente real ese tiempo es ventaja para el "
            f"adversario — `python bridge.py --stuck` te dice qué practicar."
        )

    queries = by_action.get("query", 0)
    containment = (by_action.get("contain_host", 0)
                   + by_action.get("disable_account", 0))
    if containment == 0 and total > 20:
        notes.append(
            f"No contuviste nada en {total} minutos. Investigar sin contener "
            f"deja al adversario trabajando mientras vos mirás."
        )
    elif queries and containment and containment > queries:
        notes.append(
            f"Gastaste más tiempo conteniendo ({containment} min) que "
            f"investigando ({queries} min). Contener de más también tiene "
            f"costo: cada host aislado es alguien que no puede trabajar."
        )

    return {"by_action": by_action, "total": total, "wasted": wasted,
            "notes": notes}
