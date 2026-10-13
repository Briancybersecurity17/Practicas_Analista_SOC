"""
Puente escenario ↔ herramienta (SPEC §9.4).

    python bridge.py --stuck              # ¿en qué me trabé esta sesión?
    python bridge.py --error "<texto>"    # qué practicar para este error
    python bridge.py --operator join      # el ejercicio de un operador
    python bridge.py --gate L2            # ¿puedo abrir un escenario L2?

El Instructor es un **subagente ciego** (§4.2.4): "solo el concepto que
preguntaste + datasets de juguete", nunca nada del escenario activo. Este
script respeta esa frontera — trabaja con el texto del error y con
exercises.yaml, que solo habla del dataset de juguete.
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine" / "bridge"))

import yaml  # noqa: E402

from bridge import (  # noqa: E402
    build_index, diagnose, exercise_for_operator, gate_for_level,
    repeated_errors, track_progress,
)

PROFILE = "brian"
PROGRESS = ROOT / "progress" / PROFILE


def load_training_progress():
    path = PROGRESS / "training.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"solved": []}


def load_session(scenario="SC-001"):
    path = PROGRESS / f"session-{scenario}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"queries": []}


# `_orientacion` es la clave interna del índice; al analista se le muestra
# el nombre de la habilidad, no el identificador.
OPERATOR_LABELS = {
    "_orientacion": "orientación (dónde vive cada dato)",
    "_orden_pipeline": "el orden del pipeline",
    "_sin_ejercicio": "uso del andamiaje",
}


def label_for(operator):
    return OPERATOR_LABELS.get(operator, f"`{operator}`")


def show_exercise(ex, prefix="    "):
    print(f"{prefix}{ex['id']}  ({ex['track']})")
    for line in ex["task"].splitlines():
        print(f"{prefix}  {line}")
    if ex.get("teaches"):
        print()
        for line in ex["teaches"].splitlines()[:4]:
            print(f"{prefix}  │ {line}")


def cmd_error(text):
    d = diagnose(text)
    print()
    if not d:
        print("  Ese error no sugiere un ejercicio puntual.")
        print("  Suele ser una limitación del lab, no una habilidad a "
              "practicar.\n")
        return 0

    label = ("Te falta una capacidad" if d["kind"] == "capacidad"
             else "Es un error de escritura")
    print(f"  {label}: **{d['operator']}**\n")
    print(f"  {d['why']}\n")
    print("  Practicalo en el dataset de juguete y volvé al incidente:\n")
    for ex in d["exercises"]:
        show_exercise(ex)
        print()
    print(f"    python training/practice.py {d['exercises'][0]['id']}\n")
    return 0


def cmd_operator(name):
    ex = exercise_for_operator(name)
    print()
    if not ex:
        index = build_index()
        print(f"  No hay ejercicio para '{name}'.")
        print(f"  Disponibles: "
              f"{', '.join(sorted(k for k in index if not k.startswith('_')))}\n")
        return 1
    print(f"  Ejercicio para **{name}**:\n")
    show_exercise(ex)
    print(f"\n    python training/practice.py {ex['id']}\n")
    return 0


def cmd_stuck(scenario="SC-001"):
    session = load_session(scenario)
    queries = session.get("queries", [])
    errors = [q for q in queries if q.get("error")]

    print(f"\n{'=' * 68}")
    print(f"  DÓNDE TE TRABASTE — {scenario}")
    print(f"{'=' * 68}\n")

    if not queries:
        print("  Todavía no corriste queries en este caso.\n")
        return 0

    print(f"  {len(queries)} queries · {len(errors)} con error\n")

    if not errors:
        print("  Ningún error de sintaxis. No hay nada que practicar.\n")
        return 0

    stuck = repeated_errors(session, threshold=2)
    index = build_index()

    seen = set()
    for q in errors:
        d = diagnose(q["error"], index)
        if not d or d["operator"] in seen:
            continue
        seen.add(d["operator"])
        n = sum(1 for e in errors
                if (diagnose(e["error"], index) or {}).get("operator")
                == d["operator"])
        mark = "  ← repetido" if d["operator"] in stuck else ""
        print(f"  · {label_for(d['operator'])}  "
              f"({n} ve{'ces' if n > 1 else 'z'}){mark}")
        print(f"      {d['why']}")
        print(f"      → python training/practice.py "
              f"{d['exercises'][0]['id']}\n")

    if stuck:
        print("  Lo marcado como repetido es donde conviene parar el "
              "incidente")
        print("  y hacer el ejercicio: dos veces el mismo error no es "
              "distracción,")
        print("  es un operador que no tenés.\n")
    return 0


def cmd_gate(level):
    progress = load_training_progress()
    allowed, scaffold, reason = gate_for_level(level, progress)
    tracks = track_progress(progress)

    print(f"\n{'=' * 68}")
    print(f"  ¿PODÉS ABRIR UN ESCENARIO {level}?")
    print(f"{'=' * 68}\n")

    for name in ("T0", "T1", "T2"):
        t = tracks[name]
        bar = "█" * t["done"] + "·" * (t["total"] - t["done"])
        print(f"    {name}  {bar}  {t['done']}/{t['total']}")

    print(f"\n  {'✓ Sí' if allowed else '✗ Todavía no'} · "
          f"andamiaje sugerido: {scaffold}\n")
    for line in reason.splitlines():
        print(f"  {line}")
    print()
    return 0 if allowed else 1


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--error", metavar="TEXTO")
    ap.add_argument("--operator", metavar="NOMBRE")
    ap.add_argument("--stuck", action="store_true")
    ap.add_argument("--gate", metavar="NIVEL")
    args = ap.parse_args()

    if args.error:
        return cmd_error(args.error)
    if args.operator:
        return cmd_operator(args.operator)
    if args.gate:
        return cmd_gate(args.gate.upper())
    if args.stuck:
        return cmd_stuck()

    # Sin argumentos: lo más útil es el diagnóstico de la sesión activa.
    return cmd_stuck()


if __name__ == "__main__":
    sys.exit(main())
