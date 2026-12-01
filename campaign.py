"""
Modo campaña (SPEC §5.2) — el modo central.

    python campaign.py --start         # empezar
    python campaign.py                 # estado del turno
    python campaign.py -q "query"      # investigar
    python campaign.py --close "aislé WS-FIN-07, deshabilité j.morales"
    python campaign.py --timeline      # qué pasó turno a turno
    python campaign.py --reset

El adversario tiene un objetivo y AVANZA cada vez que cerrás un turno.
Reacciona a lo que contuviste: si aislás el host pero no rotás las
credenciales, vuelve por ahí.

La lección: contener un host no es contener un incidente.
"""

import argparse
import sys
import textwrap
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine" / "query"))
sys.path.insert(0, str(ROOT / "engine" / "campaign"))

import yaml  # noqa: E402
import yaml_load  # noqa: E402

from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402
from state import (  # noqa: E402
    CampaignState, apply_turn_result, load_adversary, next_turn,
)

ADVERSARY = ROOT / "adversaries" / "acme-intruder-01.yaml"
SCENARIO_DIR = ROOT / "scenarios" / "SC-001-macro-to-c2"
STATE_FILE = ROOT / "progress" / "brian" / "campaign-001.json"


def wrap(text, indent=4, width=70):
    pad = " " * indent
    return "\n".join(
        textwrap.fill(p.strip(), width=width, initial_indent=pad,
                      subsequent_indent=pad)
        for p in text.strip().split("\n\n") if p.strip()
    )


def load_config():
    return yaml.safe_load((ROOT / "lab.config.yaml").read_text(encoding="utf-8"))


def build_engine(stack):
    events = []
    for name in ("events.yaml", "noise.yaml"):
        # libyaml: el ruido del escenario parsea 7x más rápido, mismo árbol.
        events.extend(yaml_load.load_path(SCENARIO_DIR / name) or [])
    return QueryEngine(events, stack=stack)


def start():
    adv = load_adversary(ADVERSARY)
    state = CampaignState.new("campaign-001", adv["id"], "commodity_malware")

    # El turno 1 ya ocurrió: eso es lo que te llega como alerta
    step = adv["plan"][0]
    state.hosts_held = [step["gives"]["host"]]
    state.accounts_held = [step["gives"]["account"]]
    state.persistence = ["WS-FIN-07: HKCU Run key 'Update' → wsupdate.dll"]
    state.c2_channels = ["cdn.inv-acme.net (185.220.101.44)"]
    state.history.append({
        "turn": 1, "phase": step["phase"], "goal": step["goal"],
        "detected": None, "contained": None,
    })
    state.save(STATE_FILE)

    print(f"\n{'=' * 72}")
    print(f"  CAMPAÑA INICIADA — {adv['id']}")
    print(f"{'=' * 72}\n")
    print(wrap(adv["alias"]))
    print(f"\n  El adversario tiene un OBJETIVO y avanza cada vez que cerrás")
    print(f"  un turno. Reacciona a lo que contuviste.\n")
    print(f"  Modelado sobre informes reales:")
    for r in adv["modeled_on"]:
        print(f"    · {r['report']}")
    print(f"\n  {'─' * 68}")
    print(f"  TURNO 1 — {adv['plan'][0]['goal']}")
    print(f"  {'─' * 68}\n")
    print("    ALERTA A-1041 [Alta] · 2026-03-14 09:25")
    print("    WINWORD.EXE lanzó rundll32.exe en WS-FIN-07")
    print("    Usuario: ACME\\j.morales (Finanzas, sin privilegios de admin)\n")
    print("  Investigá y cerrá el turno diciendo qué contuviste:\n")
    print('    python campaign.py -q "DeviceProcessEvents | where ..."')
    print('    python campaign.py --close "aislé WS-FIN-07, deshabilité j.morales"\n')
    return 0


def show_state(state, adv):
    print(f"\n{'=' * 72}")
    print(f"  CAMPAÑA — turno {state.turn}  ·  {state.status}")
    print(f"{'=' * 72}\n")

    if state.status != "active":
        return show_postmortem(state, adv)

    print(f"  Lo que SABÉS que el adversario tiene:\n")
    known_hosts = [h for h in state.detected_hosts if h not in state.hosts_contained]
    known_accts = [a for a in state.detected_accounts
                   if a not in state.accounts_contained]
    print(f"    Hosts activos  : {', '.join(known_hosts) or '—'}")
    print(f"    Cuentas activas: {', '.join(known_accts) or '—'}")

    print(f"\n  Lo que contuviste:\n")
    print(f"    Hosts       : {', '.join(state.hosts_contained) or '—'}")
    print(f"    Cuentas     : {', '.join(state.accounts_contained) or '—'}")
    print(f"    Persistencia: {len(state.persistence_removed)} eliminada(s)")
    print(f"    C2          : {', '.join(state.c2_blocked) or '—'}")

    last = state.history[-1] if state.history else {}
    if last.get("adversary_action"):
        print(f"\n  {'─' * 68}")
        print(f"  LO QUE PASÓ DESPUÉS DE TU CIERRE")
        print(f"  {'─' * 68}\n")
        print(wrap(last["adversary_action"]))
        if last.get("teaches"):
            print(f"\n  Lección:")
            print(wrap(last["teaches"], indent=6))

    print(f"\n  Seguí investigando o cerrá el turno:\n")
    print('    python campaign.py -q "..."')
    print('    python campaign.py --close "qué contuviste"\n')
    return 0


def close_turn(state, adv, report):
    if state.status != "active":
        print("\n  La campaña ya terminó.  python campaign.py --timeline\n")
        return 1

    contained, detected = apply_turn_result(state, report, adv)

    print(f"\n{'=' * 72}")
    print(f"  CIERRE DEL TURNO {state.turn}")
    print(f"{'=' * 72}\n")

    print("  Interpreté que contuviste:\n")
    print(f"    Hosts       : {', '.join(contained['hosts']) or '— nada'}")
    print(f"    Cuentas     : {', '.join(contained['accounts']) or '— nada'}")
    print(f"    Persistencia: {', '.join(contained['persistence']) or '— nada'}")
    print(f"    C2          : {', '.join(contained['c2']) or '— nada'}")

    missed_h = state.missed_hosts()
    missed_a = state.missed_accounts()
    if missed_h or missed_a:
        print(f"\n  ⚠ No mencionaste:\n")
        for h in missed_h:
            print(f"    · host {h}")
        for a in missed_a:
            print(f"    · cuenta {a}")

    result, reaction, step = next_turn(state, adv, contained)

    state.history.append({
        "turn": state.turn - 1 if result == "advance" else state.turn,
        "report": report,
        "contained": contained,
        "adversary_action": reaction["adversary_does"],
        "teaches": reaction.get("teaches"),
        "result": result,
    })

    print(f"\n  {'─' * 68}")
    print(f"  EL ADVERSARIO REACCIONA")
    print(f"  {'─' * 68}\n")
    print(wrap(reaction["adversary_does"]))
    if reaction.get("teaches"):
        print(f"\n  Lección:\n")
        print(wrap(reaction["teaches"], indent=6))

    if result == "blocked":
        state.status = "won"
        state.save(STATE_FILE)
        print(f"\n  {'═' * 68}")
        print(f"  CAMPAÑA DETENIDA — lo contuviste")
        print(f"  {'═' * 68}\n")
        return show_postmortem(state, adv)

    if result == "objective_reached":
        state.save(STATE_FILE)
        print(f"\n  {'═' * 68}")
        print(f"  OBJETIVO ALCANZADO — el adversario ganó")
        print(f"  {'═' * 68}\n")
        return show_postmortem(state, adv)

    # Avanza
    gives = step.get("gives", {})
    print(f"\n  {'─' * 68}")
    print(f"  TURNO {state.turn} — {step['goal']}")
    print(f"  {'─' * 68}\n")
    if "host" in gives:
        print(f"    Nuevo host comprometido: {gives['host']}")
    if "account" in gives:
        print(f"    Nueva cuenta comprometida: {gives['account']}")
    print(f"\n    Fase: {step['phase']}")
    print(f"\n  (Lo de arriba es lo que PASÓ. Tenés que encontrarlo vos.)\n")

    state.save(STATE_FILE)
    return 0


def show_postmortem(state, adv):
    print(f"  {'─' * 68}")
    print(f"  POST-MORTEM")
    print(f"  {'─' * 68}\n")

    print(f"  Turnos jugados: {len(state.history)}")
    print(f"  Resultado: ", end="")
    if state.status == "won":
        print("contuviste la campaña\n")
    elif state.status == "lost":
        print("el adversario alcanzó su objetivo\n")
    else:
        print("en curso\n")

    print(f"  Alcance real vs. lo que viste:\n")
    print(f"    Hosts comprometidos : {', '.join(state.hosts_held)}")
    print(f"    ...que detectaste   : {', '.join(state.detected_hosts) or '—'}")
    missed = state.missed_hosts()
    if missed:
        print(f"    ...que NO viste     : {', '.join(missed)}  ⚠")

    print(f"\n    Cuentas comprometidas: {', '.join(state.accounts_held)}")
    print(f"    ...que detectaste    : {', '.join(state.detected_accounts) or '—'}")
    missed = state.missed_accounts()
    if missed:
        print(f"    ...que NO viste      : {', '.join(missed)}  ⚠")

    if state.active_persistence():
        print(f"\n  ⚠ Persistencia que quedó viva:")
        for p in state.active_persistence():
            print(f"      · {p}")

    print(f"\n  Turno a turno:\n")
    for h in state.history:
        if not h.get("adversary_action"):
            continue
        print(f"    Turno {h['turn']}:")
        if h.get("contained"):
            c = h["contained"]
            done = (c["hosts"] + c["accounts"] + c["persistence"] + c["c2"])
            print(f"      Contuviste: {', '.join(done) if done else 'nada'}")
        print(wrap(f"→ {h['adversary_action']}", indent=6))
        print()

    if state.status == "lost":
        print(f"  {'─' * 68}")
        print(f"  DÓNDE SE PERDIÓ\n")
        for h in state.history:
            if h.get("teaches"):
                print(wrap(h["teaches"], indent=4))
                print()
                break
    print()
    return 0


def show_timeline(state):
    print(f"\n  Campaña {state.campaign_id} — {len(state.history)} turnos\n")
    for h in state.history:
        print(f"    Turno {h['turn']}")
        if h.get("report"):
            print(f"      Tu cierre: {h['report'][:60]}")
        if h.get("adversary_action"):
            print(wrap(f"→ {h['adversary_action']}", indent=6))
        print()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", action="store_true")
    ap.add_argument("-q", "--query")
    ap.add_argument("--close", metavar="TEXTO")
    ap.add_argument("--timeline", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
        print("\n  Campaña reiniciada.\n")
        return 0

    if args.start:
        if STATE_FILE.exists():
            print("\n  Ya hay una campaña en curso. --reset para empezar de nuevo.\n")
            return 1
        return start()

    if not STATE_FILE.exists():
        print("\n  No hay campaña activa.  python campaign.py --start\n")
        return 1

    state = CampaignState.load(STATE_FILE)
    adv = load_adversary(ADVERSARY)

    if args.timeline:
        return show_timeline(state)

    if args.query:
        engine = build_engine(load_config()["stack"])
        print()
        try:
            result = engine.run(args.query)
        except QueryError as e:
            print("  " + str(e).replace("\n", "\n  ") + "\n")
            return 1
        print("  " + result.format_table(max_rows=25).replace("\n", "\n  ") + "\n")
        return 0

    if args.close:
        return close_turn(state, adv, args.close)

    return show_state(state, adv)


if __name__ == "__main__":
    sys.exit(main())
