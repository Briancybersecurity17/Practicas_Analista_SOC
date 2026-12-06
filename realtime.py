"""
Modo tiempo real simulado (SPEC §5.3).

    python realtime.py --start              # arrancar el reloj
    python realtime.py -q "query"           # investigar (cuesta 2 min)
    python realtime.py --contain FIN-PC-07  # aislar (cuesta 5 min)
    python realtime.py --disable svc_backup # deshabilitar cuenta (4 min)
    python realtime.py --status             # el reloj y lo que pasó
    python realtime.py --finish             # cerrar y ver el post-mortem

La diferencia con `campaign`: ahí el recurso son los turnos y el adversario
espera a que cierres. Acá el recurso es el TIEMPO. Cada query consume
minutos del escenario, y el adversario avanza con el reloj.

El reloj es SIMULADO: pensar no cuesta, actuar sí. Si fuera reloj de pared
el ejercicio premiaría escribir rápido en vez de elegir bien la query.

§5.3 advierte que este modo no se recomienda antes de tener soltura en
`campaign`: frustra sin enseñar. El script lo chequea y avisa.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine" / "query"))
sys.path.insert(0, str(ROOT / "engine" / "realtime"))
sys.path.insert(0, str(ROOT / "engine" / "bridge"))

import yaml  # noqa: E402
import yaml_load  # noqa: E402

from bridge import diagnose  # noqa: E402
from clock import (  # noqa: E402
    COSTS, RealtimeState, advance, contain, load_timeline, outcome,
    pending_steps, spend, time_analysis,
)
from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402

SCENARIO_DIR = ROOT / "scenarios" / "SC-001-macro-to-c2"
ADVERSARY = ROOT / "adversaries" / "acme-intruder-01.yaml"
PROFILE = "brian"
STATE_FILE = ROOT / "progress" / PROFILE / "realtime-SC-001.json"


def load_config():
    return yaml.safe_load((ROOT / "lab.config.yaml").read_text(encoding="utf-8"))


def load_adversary():
    return yaml.safe_load(ADVERSARY.read_text(encoding="utf-8"))


def load_state():
    if STATE_FILE.exists():
        return RealtimeState.from_dict(
            json.loads(STATE_FILE.read_text(encoding="utf-8")))
    return None


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps(state.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8")


def build_engine(stack):
    events = []
    for name in ("events.yaml", "noise.yaml"):
        # libyaml: el ruido del escenario parsea 7x más rápido, mismo árbol.
        events.extend(yaml_load.load_path(SCENARIO_DIR / name) or [])
    return QueryEngine(events, stack=stack)


def campaign_experience():
    """
    ¿Jugó campaign antes? (§5.3)

    No se bloquea: se avisa. Bloquear un modo porque "todavía no estás
    listo" contradice §9.3 — el analista decide. Pero decirlo es honesto.
    """
    return (ROOT / "progress" / PROFILE / "campaign-SC-001.json").exists()


def show_adversary_moves(executed, blocked):
    for step in executed:
        print(f"\n  ⚠ T+{step['at_minute']} — el adversario ejecutó: "
              f"{step['phase']}")
        if step.get("goal"):
            print(f"     {step['goal']}")
        gives = step.get("gives") or {}
        if gives:
            got = ", ".join(f"{k}={v}" for k, v in gives.items() if v)
            if got:
                print(f"     Ganó: {got}")
    for step in blocked:
        print(f"\n  ✓ T+{step['at_minute']} — {step['phase']} NO pudo "
              f"ejecutarse")
        print(f"     Motivo: {step['blocked_by']}")


def cmd_start(force=False):
    if STATE_FILE.exists() and not force:
        print("\n  Ya hay una partida en curso.\n")
        print("    python realtime.py --status      ver el reloj")
        print("    python realtime.py --start --force   empezar de nuevo\n")
        return 1

    spec = load_adversary()
    scenario = yaml.safe_load(
        (SCENARIO_DIR / "scenario.yaml").read_text(encoding="utf-8"))
    config = load_config()
    alert = scenario["alert"]
    ts = alert["ts"]
    if not isinstance(ts, str):
        ts = ts.isoformat().replace("+00:00", "Z")

    state = RealtimeState(scenario="SC-001", adversary=spec["id"],
                          started_at=ts)
    save_state(state)

    print(f"\n{'=' * 72}")
    print(f"  TIEMPO REAL SIMULADO — SC-001")
    print(f"{'=' * 72}\n")

    if not campaign_experience():
        print("  ⚠ Nunca jugaste el modo campaña.\n")
        print("    §5.3 dice que este modo no se recomienda antes de tener")
        print("    soltura en `campaign`: la presión de tiempo frustra sin")
        print("    enseñar si todavía estás aprendiendo a investigar.\n")
        print("    Si querés empezar por ahí: python campaign.py --start\n")
        print(f"  {'-' * 68}\n")

    print(f"  Reloj: {state.clock}  (T+0)\n")
    print(f"  ALERTA {alert['id']}  [{alert['severity']}]")
    print(f"  {alert['title']}\n")
    for line in alert["description"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  --- El costo de cada acción ---\n")
    for action, label in [
        ("query", "una query"),
        ("query_error", "una query con error de sintaxis"),
        ("hint", "pedir una pista"),
        ("contain_host", "aislar un host"),
        ("disable_account", "deshabilitar una cuenta"),
        ("block_ioc", "bloquear un IOC"),
        ("report", "escribir el informe"),
    ]:
        print(f"    {COSTS[action]:>2} min   {label}")

    print(f"\n    Pensar no cuesta. Actuar sí — como en un SOC real.\n")
    print(f"  El adversario avanza con el reloj, no con tus turnos.")
    print(f"  Contener a tiempo corta su cadena; contener tarde no sirve.\n")
    print(f"    python realtime.py -q \"tu query\"\n")
    return 0


def cmd_query(text):
    state = load_state()
    if state is None:
        print("\n  No hay partida. `python realtime.py --start`\n")
        return 1
    if state.finished:
        print("\n  La partida terminó. `python realtime.py --finish`\n")
        return 1

    spec = load_adversary()
    config = load_config()
    engine = build_engine(config["stack"])

    print()
    try:
        result = engine.run(text)
    except QueryError as e:
        cost = spend(state, "query_error", text)
        print("  " + str(e).replace("\n", "\n  "))
        print(f"\n  ⏱ −{cost} min (query con error)  ·  reloj {state.clock}")
        d = diagnose(str(e))
        if d:
            print(f"\n  {d['why']}")
            print(f"      python training/practice.py "
                  f"{d['exercises'][0]['id']}")
        ex, bl = advance(state, spec)
        show_adversary_moves(ex, bl)
        save_state(state)
        return 1

    cost = spend(state, "query", text)
    print("  " + result.format_table(max_rows=25).replace("\n", "\n  "))
    print(f"\n  ⏱ −{cost} min  ·  reloj {state.clock} "
          f"(T+{state.clock_minutes})")

    ex, bl = advance(state, spec)
    show_adversary_moves(ex, bl)
    save_state(state)
    return 0


def cmd_contain(asset, kind):
    state = load_state()
    if state is None:
        print("\n  No hay partida. `python realtime.py --start`\n")
        return 1

    spec = load_adversary()
    # El adversario actúa con lo que había ANTES de que termine la
    # contención: aislar lleva tiempo y él sigue trabajando.
    before = state.clock_minutes
    at = contain(state, asset, kind)
    verb = "aislado" if kind == "host" else "deshabilitada"
    print(f"\n  {asset} {verb}.")
    print(f"  ⏱ −{at - before} min  ·  completado a T+{at} "
          f"({state.clock})")

    ex, bl = advance(state, spec)
    show_adversary_moves(ex, bl)

    pending = pending_steps(state, spec)
    if pending:
        nxt = pending[0]
        print(f"\n  Siguiente movimiento del adversario: {nxt['phase']} "
              f"a T+{nxt['at_minute']}")
        req = nxt.get("requires") or {}
        if req:
            need = ", ".join(f"{v}" for v in req.values() if v)
            print(f"  Requiere: {need}")
            print(f"  Te quedan {nxt['at_minute'] - state.clock_minutes} "
                  f"minutos de escenario para cortarlo.")

    save_state(state)
    return 0


def cmd_status():
    state = load_state()
    if state is None:
        print("\n  No hay partida. `python realtime.py --start`\n")
        return 1

    spec = load_adversary()
    o = outcome(state, spec)
    ta = time_analysis(state)

    print(f"\n{'=' * 72}")
    print(f"  RELOJ: {state.clock}   (T+{state.clock_minutes} min)")
    print(f"{'=' * 72}\n")

    print(f"  Adversario alcanzó: "
          f"{', '.join(o['phases_reached']) or '(nada todavía)'}")
    if o["phases_stopped"]:
        print(f"  Detenido en: "
              f"{', '.join(p['phase'] for p in o['phases_stopped'])}")
    if o["pending"]:
        print(f"  Pendiente: {', '.join(o['pending'])}")
    if state.contained:
        print(f"\n  Contenido:")
        for asset, when in state.contained.items():
            print(f"    {asset:24} a T+{when}")

    print(f"\n  --- Tu tiempo ---\n")
    for action, minutes in sorted(ta["by_action"].items(),
                                  key=lambda kv: -kv[1]):
        pct = round(minutes / ta["total"] * 100)
        print(f"    {action:18} {minutes:>3} min  ({pct}%)")
    print()
    for note in ta["notes"]:
        print(f"    · {note}\n")
    return 0


def cmd_finish():
    state = load_state()
    if state is None:
        print("\n  No hay partida.\n")
        return 1

    spec = load_adversary()
    spend(state, "report", "informe")
    # Al cerrar, el reloj corre hasta el final del timeline: lo que no
    # cortaste, pasa.
    timeline = load_timeline(spec)
    end = timeline[-1]["at_minute"] if timeline else state.clock_minutes
    advance(state, spec, to_minute=max(state.clock_minutes, end))
    state.finished = True
    save_state(state)

    o = outcome(state, spec)
    ta = time_analysis(state)

    print(f"\n{'=' * 72}")
    print(f"  POST-MORTEM — SC-001 en tiempo real")
    print(f"{'=' * 72}\n")
    print(f"  Reloj final: {state.clock}  (T+{state.clock_minutes} min)\n")

    print(f"  --- A dónde llegó el adversario ---\n")
    for phase in o["phases_reached"]:
        print(f"    ✗ {phase}")
    for stopped in o["phases_stopped"]:
        print(f"    ✓ {stopped['phase']}  — detenido: "
              f"{stopped['blocked_by']}")
    print()

    if o["objective_reached"]:
        print(f"  El adversario completó su objetivo:")
        print(f"  {o['objective']}\n")
        for kind, values in o["gained"].items():
            print(f"    {kind}: {', '.join(str(v) for v in values)}")
        print()
    elif o["phases_reached"]:
        print(f"  Lo paraste en {o['final_phase']}.")
        print(f"  Objetivo NO alcanzado: {o['objective']}\n")
    else:
        print(f"  No alcanzó ninguna fase.\n")

    print(f"  --- En qué se fue tu tiempo ---\n")
    for action, minutes in sorted(ta["by_action"].items(),
                                  key=lambda kv: -kv[1]):
        pct = round(minutes / ta["total"] * 100)
        bar = "█" * max(1, round(pct / 4))
        print(f"    {action:18} {minutes:>3} min  {bar} {pct}%")
    print()
    for note in ta["notes"]:
        print(f"    · {note}\n")

    print(f"  Esto es lo que ningún otro modo te dice: la distribución de")
    print(f"  tu tiempo. Un L2 decide todo el día entre seguir investigando")
    print(f"  y actuar con lo que tiene. Acá se ve el resultado de esa")
    print(f"  decisión.\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("-q", "--query")
    ap.add_argument("--contain", metavar="HOST")
    ap.add_argument("--disable", metavar="CUENTA")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--finish", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
        print("\n  Partida borrada.\n")
        return 0
    if args.start:
        return cmd_start(args.force)
    if args.query:
        return cmd_query(args.query)
    if args.contain:
        return cmd_contain(args.contain, "host")
    if args.disable:
        return cmd_contain(args.disable, "account")
    if args.finish:
        return cmd_finish()
    return cmd_status()


if __name__ == "__main__":
    sys.exit(main())
