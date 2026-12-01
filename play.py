"""
Jugar un escenario (SPEC §5.1, modo `cases`).

    python play.py                          # ver la alerta de SC-001
    python play.py -q "DeviceProcessEvents | where ..."
    python play.py --spl -q "index=endpoint ..."
    python play.py --hint                   # siguiente pista
    python play.py --history                # tus queries de esta sesión
    python play.py --report                 # plantilla de informe
    python play.py --close                  # cerrar y evaluar

FRONTERA DE AISLAMIENTO (SPEC §4.2): este script carga `events.yaml` y
`noise.yaml` directamente en el motor. Nadie los imprime, nadie los lee en un
prompt. Lo único que sale a pantalla son las filas que tu query devuelve, ya
filtradas de los campos de clave.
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
sys.path.insert(0, str(ROOT / "engine" / "bridge"))

import yaml  # noqa: E402
import yaml_load  # noqa: E402

from bridge import diagnose  # noqa: E402
from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402

SCENARIO_DIR = ROOT / "scenarios" / "SC-001-macro-to-c2"
SESSION_FILE = ROOT / "progress" / "brian" / "session-SC-001.json"


def load_config():
    with open(ROOT / "lab.config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_scenario():
    """Solo el metadato público. Nunca events/noise/answer-key."""
    with open(SCENARIO_DIR / "scenario.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_engine(stack):
    """Los eventos van directo al motor: nunca pasan por un prompt."""
    events = []
    for name in ("events.yaml", "noise.yaml"):
        # libyaml: el ruido del escenario parsea 7x más rápido, mismo árbol.
        events.extend(yaml_load.load_path(SCENARIO_DIR / name) or [])
    return QueryEngine(events, stack=stack)


def load_session():
    if SESSION_FILE.exists():
        with open(SESSION_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"scenario": "SC-001", "started": None, "queries": [], "hints_used": 0}


def save_session(session):
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SESSION_FILE, "w", encoding="utf-8") as f:
        json.dump(session, f, indent=2, ensure_ascii=False)


def show_alert(scenario, config):
    alert = scenario["alert"]
    env = scenario["environment"]
    stack = config["stack"]

    print(f"\n{'=' * 72}")
    print(f"  {scenario['id']} — {scenario['title']}")
    print(f"  stack: {stack.upper()}  ·  nivel: {scenario['level']}  "
          f"·  ~{scenario['estimated_minutes']} min")
    print(f"{'=' * 72}\n")

    print(f"  ALERTA {alert['id']}  [{alert['severity']}]  ·  {alert['ts']}")
    print(f"  Origen: {alert['source']}\n")
    print(f"  {alert['title']}\n")
    for line in alert["description"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  --- Entorno ---\n")
    print(f"    {env['org']} · {env['sector']} · {env['endpoints']} endpoints")
    for line in env["description"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  --- Datos disponibles ({stack.upper()}) ---\n")
    for source in scenario["available_data"][stack]:
        print(f"    {source}")
    tr = scenario["available_data"]["time_range"]
    print(f"\n    Ventana: {tr['start']}  ..  {tr['end']}")

    print(f"\n  --- Tu trabajo ---\n")
    for objective in scenario["objectives"]:
        print(f"    · {objective}")

    print(f"\n  --- Comandos ---\n")
    print(f"    python play.py -q \"tu query\"      investigar")
    print(f"    python play.py --hint              pedir una pista")
    print(f"    python play.py --history           tus queries")
    print(f"    python play.py --report            plantilla de informe")
    print(f"    python play.py --close             cerrar el caso\n")


def run_query(engine, session, query_text):
    print()
    try:
        result = engine.run(query_text)
    except QueryError as e:
        print("  " + str(e).replace("\n", "\n  ") + "\n")
        session["queries"].append({
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "query": query_text, "error": str(e).splitlines()[0], "rows": None,
        })
        save_session(session)

        # Puente escenario → herramienta (§9.4): si el error revela un
        # operador que no tenés, se ofrece el ejercicio puntual. Se ofrece,
        # no se impone: interrumpir un incidente tiene un costo.
        d = diagnose(str(e))
        if d:
            print(f"  ── Puente a la pista de herramientas ──\n")
            print(f"  {d['why']}")
            print(f"\n      python training/practice.py "
                  f"{d['exercises'][0]['id']}      ({d['exercises'][0]['id']}"
                  f", dataset de juguete)")
            print(f"      python bridge.py --stuck"
                  f"                 (todo en lo que te trabaste)\n")
        return 1

    print("  " + result.format_table(max_rows=25).replace("\n", "\n  ") + "\n")
    session["queries"].append({
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "query": query_text, "rows": result.count,
    })
    save_session(session)
    return 0


def show_hint(scenario, session):
    hints = scenario.get("hints", [])
    used = session.get("hints_used", 0)

    if used >= len(hints):
        print("\n  No quedan más pistas. Las tres ya están dadas.\n")
        return 0

    hint = hints[used]
    session["hints_used"] = used + 1
    save_session(session)

    print(f"\n  --- Pista {hint['level']} de {len(hints)} ---\n")
    for line in hint["text"].strip().splitlines():
        print(f"    {line}")
    print("\n  (Pedir pistas queda registrado pero NO baja la nota — SPEC §9.3)\n")
    return 0


def show_history(session):
    queries = session.get("queries", [])
    if not queries:
        print("\n  Todavía no corriste ninguna query.\n")
        return 0

    print(f"\n  --- Tus {len(queries)} queries ---\n")
    for i, entry in enumerate(queries, 1):
        outcome = (f"ERROR: {entry['error']}" if entry.get("error")
                   else f"{entry['rows']} filas")
        first = " ".join(entry["query"].split())[:58]
        print(f"  {i:>3}. [{outcome:>22}]  {first}")

    errors = sum(1 for q in queries if q.get("error"))
    print(f"\n  {len(queries)} queries · {errors} con error de sintaxis")
    print(f"  Pistas usadas: {session.get('hints_used', 0)}\n")
    return 0


def show_report_template():
    template = ROOT / "templates" / "soc-report.md"
    if not template.exists():
        print("\n  Falta templates/soc-report.md\n")
        return 1
    print()
    print(template.read_text(encoding="utf-8"))
    out = ROOT / "progress" / "brian" / "informe-SC-001.md"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"\n  Copia para completar: {out.relative_to(ROOT)}\n")
    else:
        print(f"\n  Tu informe en progreso: {out.relative_to(ROOT)}\n")
    return 0


def close_case(session):
    checklist = ROOT / "rubrics" / "closing-checklist.yaml"
    with open(checklist, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    print(f"\n{'=' * 72}")
    print("  CIERRE DEL CASO — checklist L2 (SPEC §13)")
    print(f"{'=' * 72}\n")
    print("  Antes de cerrar, ¿podés responder esto? Marcá honestamente:")
    print("  la brecha entre tu auto-evaluación y la real es el dato más")
    print("  valioso del ejercicio.\n")

    for item in data["items"]:
        print(f"    [ ] {item['n']}. {item['question']}")

    report = ROOT / "progress" / "brian" / "informe-SC-001.md"
    print(f"\n  Informe: {report.relative_to(ROOT)}")
    print(f"  Queries corridas: {len(session.get('queries', []))}")
    print(f"  Pistas usadas: {session.get('hints_used', 0)}")

    print(f"\n  Para evaluar, pedíselo a Claude:")
    print(f"      \"cerrá SC-001 y evaluame\"\n")
    print("  El Evaluador corre como subagente con contexto limpio: recibe tu")
    print("  informe, la clave y la rúbrica. Claude nunca ve la clave (§4.2.5).\n")
    return 0


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("-q", "--query")
    ap.add_argument("--kql", action="store_true")
    ap.add_argument("--spl", action="store_true")
    ap.add_argument("--hint", action="store_true")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--close", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    config = load_config()
    stack = "spl" if args.spl else ("kql" if args.kql else config["stack"])
    scenario = load_scenario()
    session = load_session()

    if args.reset:
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()
        print("\n  Sesión reiniciada.\n")
        return 0

    if session["started"] is None:
        session["started"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        save_session(session)

    if args.history:
        return show_history(session)
    if args.hint:
        return show_hint(scenario, session)
    if args.report:
        return show_report_template()
    if args.close:
        return close_case(session)
    if args.query:
        return run_query(build_engine(stack), session, args.query)

    show_alert(scenario, config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
