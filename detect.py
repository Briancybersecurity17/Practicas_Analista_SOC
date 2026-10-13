"""
Ciclo de ingeniería de detección (SPEC §10).

    python detect.py                      # el briefing
    python detect.py --new office-rundll  # crear una regla para editar
    python detect.py --test <archivo>     # ejecución doble: TP y FP
    python detect.py --compiled <archivo> # ver el KQL/SPL que produce
    python detect.py --hint
    python detect.py --rules              # tus reglas

El ciclo: escribir → probar → endurecer → re-medir.

La EJECUCIÓN DOBLE es el núcleo: tu regla corre contra el ataque (TP) y
contra 7 días de actividad normal (FP). Una regla probada solo contra el
ataque siempre parece perfecta.
"""

import argparse
import json
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine" / "sigma"))
sys.path.insert(0, str(ROOT / "engine" / "query"))

import yaml  # noqa: E402

from compiler import SigmaError  # noqa: E402
from engine import QueryEngine  # noqa: E402
from measure import compile_to_query_text, measure  # noqa: E402

SCENARIO_DIR = ROOT / "scenarios" / "SC-001-macro-to-c2"
BENIGN_DIR = ROOT / "benign-corpus" / "acme-7d"
EXERCISE = ROOT / "detection" / "exercises" / "SC-001.yaml"
USER_RULES = ROOT / "detection" / "user-rules" / "brian"
PROGRESS = ROOT / "progress" / "brian" / "detection-SC-001.json"

TEMPLATE = """title: <un título descriptivo>
status: experimental
description: >
  <qué detecta y por qué>
logsource:
  category: process_creation      # o network_connection, dns_query,
  product: windows                #    file_create, registry_set
detection:
  selection:
    # Campos de Sigma (convención Sysmon):
    #   ParentImage · Image · CommandLine · IntegrityLevel · SHA256
    #   DestinationIp · DestinationPort · DestinationHostname
    #   QueryName · TargetFilename · TargetObject · Details
    #
    # Modificadores: |contains |startswith |endswith |all |re
    ParentImage|endswith: '\\\\EJEMPLO.EXE'
  condition: selection
falsepositives:
  - <qué actividad legítima podría disparar esto>
level: medium
tags:
  - attack.execution
"""


def wrap(text, indent=4, width=70):
    pad = " " * indent
    return "\n".join(
        textwrap.fill(p.strip(), width=width, initial_indent=pad,
                      subsequent_indent=pad)
        for p in text.strip().split("\n\n") if p.strip()
    )


def load_config():
    return yaml.safe_load((ROOT / "lab.config.yaml").read_text(encoding="utf-8"))


def load_exercise():
    return yaml.safe_load(EXERCISE.read_text(encoding="utf-8"))


def load_progress():
    if PROGRESS.exists():
        return json.loads(PROGRESS.read_text(encoding="utf-8"))
    return {"attempts": [], "hints_used": 0}


def save_progress(data):
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                        encoding="utf-8")


def show_briefing(stack):
    ex = load_exercise()
    print(f"\n{'=' * 72}")
    print(f"  INGENIERÍA DE DETECCIÓN — {ex['scenario']}")
    print(f"  {ex['title']}  ·  stack {stack.upper()}")
    print(f"{'=' * 72}\n")
    print(wrap(ex["briefing"]))

    print(f"\n  {'─' * 68}")
    print("  EL CICLO")
    print(f"  {'─' * 68}\n")
    print("    1. ESCRIBIR   tu regla Sigma")
    print("    2. PROBAR     ejecución doble: ataque (TP) + benigno (FP)")
    print("    3. ENDURECER  allowlist, parent+cmdline, path, contexto")
    print("    4. RE-MEDIR   ¿bajaron los FP sin perder la detección?")

    print(f"\n  {'─' * 68}")
    print("  CÓMO EMPEZAR")
    print(f"  {'─' * 68}\n")
    print("    python detect.py --new mi-regla")
    print("    (editás el archivo)")
    print("    python detect.py --test detection/user-rules/brian/mi-regla.yml\n")
    return 0


def new_rule(name):
    USER_RULES.mkdir(parents=True, exist_ok=True)
    path = USER_RULES / f"{name}.yml"
    if path.exists():
        print(f"\n  Ya existe: {path.relative_to(ROOT)}\n")
        return 1
    path.write_text(TEMPLATE, encoding="utf-8")
    print(f"\n  Creada: {path.relative_to(ROOT)}\n")
    print("  Editala y después:\n")
    print(f"    python detect.py --test {path.relative_to(ROOT)}\n")
    return 0


def test_rule(path, stack):
    rule_path = Path(path)
    if not rule_path.is_absolute():
        rule_path = ROOT / path
    if not rule_path.exists():
        print(f"\n  No existe: {path}\n")
        return 1

    text = rule_path.read_text(encoding="utf-8")
    print(f"\n{'=' * 72}")
    print(f"  EJECUCIÓN DOBLE — {rule_path.name}  ·  {stack.upper()}")
    print(f"{'=' * 72}\n")

    try:
        m = measure(text, stack, SCENARIO_DIR, BENIGN_DIR)
    except SigmaError as e:
        print("  ❌ La regla no compila:\n")
        print("  " + str(e).replace("\n", "\n  "))
        print()
        return 1

    print(m.report())

    ex = load_exercise()
    progress = load_progress()
    progress["attempts"].append({
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rule": rule_path.name, "stack": stack,
        "tp": m.tp, "fp": m.fp, "deployable": m.deployable,
    })
    save_progress(progress)

    # Guía de hardening según lo que falló
    print(f"\n  {'─' * 68}")
    if m.tp == 0:
        print("  SIGUIENTE PASO: que detecte")
        print(f"  {'─' * 68}\n")
        print(wrap("Revisá qué proceso lanzó la cadena realmente. Si tu regla "
                   "busca un proceso que no está en el ataque, no hay "
                   "hardening que la salve."))
        print(f"\n    python detect.py --hint")
    elif m.fp > 5:
        print("  SIGUIENTE PASO: endurecer")
        print(f"  {'─' * 68}\n")
        print(wrap("Mirá las fuentes de FP de arriba: eso es lo que tu regla "
                   "está arrastrando. Tres caminos, de mejor a peor:"))
        print()
        print("    1. Exigir INTENCIÓN — qué tiene el ataque que lo benigno no")
        print("       (una ruta escribible, un flag, un export específico)")
        print("    2. Agregar contexto — path, signer, usuario")
        print("    3. Allowlist de lo conocido — el último recurso: hay que")
        print("       mantenerla, y un atacante que la conozca la usa")
    else:
        print("  ✅ Regla desplegable")
        print(f"  {'─' * 68}\n")
        print(wrap("Ahora revisá DURABILIDAD: ¿tu regla sobrevive a que el "
                   "atacante recompile o renombre? Un hash o un nombre de "
                   "archivo muere mañana; un comportamiento dura meses."))
        print(f"\n    python detect.py --compiled {path}")

    print()
    return 0 if m.deployable else 1


def show_compiled(path, stack):
    rule_path = Path(path) if Path(path).is_absolute() else ROOT / path
    if not rule_path.exists():
        print(f"\n  No existe: {path}\n")
        return 1

    engine = QueryEngine([], stack=stack)
    try:
        query = compile_to_query_text(
            rule_path.read_text(encoding="utf-8"), stack, engine.mapping)
    except SigmaError as e:
        print("\n  " + str(e).replace("\n", "\n  ") + "\n")
        return 1

    print(f"\n  Tu regla compilada a {stack.upper()}:\n")
    for line in query.splitlines():
        print(f"    {line}")
    print()
    print(wrap("Esto es lo que el SIEM ejecuta. Si no lo entendés, la regla "
               "no es tuya todavía."))
    print()
    return 0


def show_hint():
    ex = load_exercise()
    progress = load_progress()
    used = progress.get("hints_used", 0)
    hints = ex.get("hints", [])

    if used >= len(hints):
        print("\n  No quedan más pistas.\n")
        return 0

    hint = hints[used]
    progress["hints_used"] = used + 1
    save_progress(progress)

    print(f"\n  --- Pista {hint['level']} de {len(hints)} ---\n")
    print(wrap(hint["text"]))
    print("\n  (No afecta la nota — SPEC §9.3)\n")
    return 0


def list_rules(stack):
    if not USER_RULES.exists() or not any(USER_RULES.glob("*.yml")):
        print("\n  Todavía no escribiste ninguna regla.\n")
        print("    python detect.py --new mi-regla\n")
        return 0

    progress = load_progress()
    best = {}
    for a in progress.get("attempts", []):
        key = a["rule"]
        if key not in best or (a["tp"], -a["fp"]) > (best[key]["tp"], -best[key]["fp"]):
            best[key] = a

    print(f"\n  Tus reglas:\n")
    for path in sorted(USER_RULES.glob("*.yml")):
        a = best.get(path.name)
        if a:
            status = "✅" if a["deployable"] else "❌"
            print(f"    {status} {path.name:<34} {a['tp']} TP · {a['fp']} FP")
        else:
            print(f"    ·  {path.name:<34} sin medir")

    attempts = len(progress.get("attempts", []))
    print(f"\n  {attempts} medición(es) · {progress.get('hints_used', 0)} pista(s)\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", metavar="NOMBRE")
    ap.add_argument("--test", metavar="ARCHIVO")
    ap.add_argument("--compiled", metavar="ARCHIVO")
    ap.add_argument("--hint", action="store_true")
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--kql", action="store_true")
    ap.add_argument("--spl", action="store_true")
    args = ap.parse_args()

    stack = "spl" if args.spl else ("kql" if args.kql else load_config()["stack"])

    if args.new:
        return new_rule(args.new)
    if args.test:
        return test_rule(args.test, stack)
    if args.compiled:
        return show_compiled(args.compiled, stack)
    if args.hint:
        return show_hint()
    if args.rules:
        return list_rules(stack)
    return show_briefing(stack)


if __name__ == "__main__":
    sys.exit(main())
