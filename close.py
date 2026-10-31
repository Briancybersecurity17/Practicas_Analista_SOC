"""
Cerrar un caso y preparar la evaluación (SPEC §13.3, §4.2.5).

    python close.py                  # auto-evaluación interactiva
    python close.py --package        # paquete para el subagente evaluador
    python close.py --publish        # emitir los artefactos de portfolio
    python close.py --status         # estado del cierre

FRONTERA DE AISLAMIENTO: este script NUNCA imprime answer-key.yaml.
Solo confirma que existe y arma la lista de archivos que el subagente
evaluador debe leer. El orquestador ve esa lista, no su contenido.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "engine" / "portfolio"))

import yaml  # noqa: E402

import ticket  # noqa: E402

from publish import publish_case  # noqa: E402

SCENARIO = "SC-001"
SCENARIO_DIR = ROOT / "scenarios" / "SC-001-macro-to-c2"
PROFILE = "brian"
# SOC_PROGRESS_ROOT: para que un test pueda sandboxear el progreso real
# (trampa #4) en vez de leer/escribir contra progress/<perfil> de verdad.
# Sin la env var, el comportamiento es idéntico al de siempre.
PROGRESS_ROOT = (Path(os.environ["SOC_PROGRESS_ROOT"])
                 if os.environ.get("SOC_PROGRESS_ROOT") else ROOT / "progress")
PROGRESS = PROGRESS_ROOT / PROFILE


def _rel(path):
    """Ruta relativa al repo para mostrar; absoluta si está fuera (sandbox
    de SOC_PROGRESS_ROOT en un tempdir — relative_to(ROOT) levantaría
    ValueError)."""
    try:
        return path.relative_to(ROOT)
    except ValueError:
        return path


def load_checklist():
    with open(ROOT / "rubrics" / "closing-checklist.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_session():
    path = PROGRESS / f"session-{SCENARIO}.json"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"queries": [], "hints_used": 0}


def save_selfcheck(answers):
    path = PROGRESS / f"selfcheck-{SCENARIO}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({
            "scenario": SCENARIO,
            "completed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "answers": answers,
        }, f, indent=2, ensure_ascii=False)
    return path


def load_selfcheck():
    path = PROGRESS / f"selfcheck-{SCENARIO}.json"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def run_selfcheck():
    data = load_checklist()
    report = PROGRESS / f"informe-{SCENARIO}.md"

    print(f"\n{'=' * 72}")
    print(f"  CIERRE — {SCENARIO}")
    print(f"{'=' * 72}\n")

    if not report.exists():
        print("  ⚠ No escribiste el informe todavía.\n")
        print("    python play.py --report\n")
        return 1

    content = report.read_text(encoding="utf-8")
    if "<!-- Borrá estas notas" in content or len(content.strip()) < 600:
        print("  ⚠ El informe parece estar sin completar.")
        print(f"    {_rel(report)}\n")
        print("    Completalo antes de cerrar. Se evalúa lo que escribiste.\n")
        return 1

    # El ticket (recursos externos del 2026-10-12: LetsDefend, TryHackMe SOC
    # Simulator) vive en la misma sesión que ya usa la consola. Esto es un
    # AVISO, no un bloqueo: la CLI es un camino distinto al de la consola, y
    # alguien que trabaja por terminal sin pasar por /api/alert/verdict no
    # tiene por qué quedar trabado. Pero si el informe existe y el ticket
    # nunca se cerró como TP, es una inconsistencia real que vale señalar —
    # probablemente alguien escribió el informe sin declarar el veredicto.
    session = load_session()
    t = ticket.ensure_ticket(session)
    if not (t["status"] == "closed" and t["verdict"] == "TP"):
        print("  ⚠ El ticket de esta sesión no está cerrado como Verdadero")
        print("    Positivo. Si jugaste por la consola, declará el veredicto")
        print("    ahí antes de cerrar — es la señal que separa un caso real")
        print("    de un falso positivo, y el evaluador la va a buscar.\n")

    print(f"  {data['principle'].strip()}\n")
    print("  Antes de evaluarte, auto-evaluate. La BRECHA entre lo que creés")
    print("  que hiciste y lo que realmente hiciste es el dato más valioso:")
    print("  marcar 'sí' en algo que no hiciste es sobre-confianza, y eso es")
    print("  peor que no haberlo hecho — porque no vas a volver a revisarlo.\n")
    print("  Respondé s/n. Sé honesto: nadie más ve esto.\n")

    answers = {}
    for item in data["items"]:
        while True:
            try:
                raw = input(f"  {item['n']}. {item['question']}  [s/n] ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\n\n  Cancelado.\n")
                return 1
            if raw in ("s", "si", "sí", "y", "yes"):
                answers[item["id"]] = True
                break
            if raw in ("n", "no"):
                answers[item["id"]] = False
                break
            print("     Respondé 's' o 'n'.")

    path = save_selfcheck(answers)
    yes = sum(1 for v in answers.values() if v)

    print(f"\n  Auto-evaluación guardada: {yes}/8 ítems marcados.")
    print(f"  {_rel(path)}\n")

    # Si el informe escala, el handoff es parte del entregable (§12.4)
    if "¿Escala a IR?** Sí" in content or "¿Escala a IR?** [Sí]" in content:
        handoff = PROGRESS / f"handoff-{SCENARIO}.md"
        if not handoff.exists():
            print("  ⚠ Tu informe dice que escala, pero falta el handoff.\n")
            print("    python escalate.py --handoff\n")
            print("    IR tiene que poder arrancar sin preguntarte nada.\n")
        else:
            print(f"  Handoff: {_rel(handoff)}\n")

    # Segunda salida del cierre (§14bis.1): el artefacto público sale solo,
    # sin que el analista tenga que acordarse de pedirlo.
    paths, missing = publish_case(
        load_scenario_meta(), content, load_session(), profile=PROFILE)
    print("  --- Portfolio ---\n")
    for p in paths:
        print(f"    {p.relative_to(ROOT)}")
    if missing:
        print(f"\n    ⚠ borrador: faltan {', '.join(missing)}")
    print()

    print("  Ahora pedile a Claude:\n")
    print('      "cerrá SC-001 y evaluame"\n')
    print("  El Evaluador corre como subagente con contexto limpio. Claude")
    print("  nunca ve la clave de corrección (SPEC §4.2.5).\n")
    return 0


def load_scenario_meta():
    """Solo el metadato público. Nunca events/noise/answer-key."""
    with open(SCENARIO_DIR / "scenario.yaml", encoding="utf-8") as f:
        sc = yaml.safe_load(f)
    config_path = ROOT / "lab.config.yaml"
    stack = "kql"
    if config_path.exists():
        with open(config_path, encoding="utf-8") as f:
            stack = yaml.safe_load(f).get("stack", "kql")
    return {
        "id": sc["id"],
        "title": sc["title"],
        "level": sc["level"],
        "sources": sc.get("sources", []),
        "environment": sc.get("environment", {}),
        "available_data": sc["available_data"].get(stack, []),
    }


def run_publish():
    """
    Emitir los artefactos publicables (§14bis.1).

    La segunda de las "dos salidas por cierre": la privada es la evaluación,
    esta es el trabajo del analista sin las notas del ejercicio.
    """
    report = PROGRESS / f"informe-{SCENARIO}.md"
    if not report.exists():
        print("\n  No hay informe para publicar.\n")
        print("    python play.py --report\n")
        return 1

    paths, missing = publish_case(
        load_scenario_meta(),
        report.read_text(encoding="utf-8"),
        load_session(),
        profile=PROFILE,
    )

    print(f"\n{'=' * 72}")
    print(f"  PORTFOLIO — {SCENARIO}")
    print(f"{'=' * 72}\n")
    for p in paths:
        print(f"    {p.relative_to(ROOT)}")

    if missing:
        print(f"\n  ⚠ Marcado como BORRADOR. Secciones vacías:\n")
        for name in missing:
            print(f"      · {name}")
        print("\n  Una sección vacía en un writeup público sugiere que no la")
        print("  trabajaste. Completalas y volvé a correr --publish.\n")
        return 1

    print(f"\n  ✓ Listo para publicar.\n")
    print("  El writeup lleva el entorno declarado como ficticio y las")
    print("  fuentes reales citadas: sin eso parece un caso inventado.\n")
    return 0


def build_package():
    """
    Lista de archivos para el subagente evaluador.

    Imprime RUTAS, nunca contenido de la clave. El orquestador puede leer
    esta salida sin contaminarse.
    """
    session = load_session()
    selfcheck = load_selfcheck()
    report = PROGRESS / f"informe-{SCENARIO}.md"
    key = SCENARIO_DIR / "answer-key.yaml"

    print(f"\n{'=' * 72}")
    print(f"  PAQUETE DE EVALUACIÓN — {SCENARIO}")
    print(f"{'=' * 72}\n")

    print("  Archivos que el SUBAGENTE EVALUADOR debe leer:\n")
    print(f"    1. {key.relative_to(ROOT)}")
    print(f"       🔒 Solo el subagente. El orquestador NO puede abrirlo.")
    print(f"    2. rubrics/L2.yaml")
    print(f"    3. rubrics/closing-checklist.yaml")
    print(f"    4. {_rel(report)}")
    print(f"    5. progress/{PROFILE}/session-{SCENARIO}.json")
    if selfcheck:
        print(f"    6. progress/{PROFILE}/selfcheck-{SCENARIO}.json")

    print(f"\n  --- Estado (sin revelar nada de la clave) ---\n")
    print(f"    Informe escrito       : {'sí' if report.exists() else 'NO'}", end="")
    if report.exists():
        words = len(report.read_text(encoding="utf-8").split())
        print(f"  ({words} palabras)")
    else:
        print()
    print(f"    Auto-evaluación       : ", end="")
    if selfcheck:
        yes = sum(1 for v in selfcheck["answers"].values() if v)
        print(f"sí  ({yes}/8 marcados)")
    else:
        print("NO — correr `python close.py` primero")
    print(f"    Queries corridas      : {len(session.get('queries', []))}")
    errors = sum(1 for q in session.get("queries", []) if q.get("error"))
    print(f"    Con error de sintaxis : {errors}")
    print(f"    Pistas usadas         : {session.get('hints_used', 0)}"
          f"  (no afecta la nota — §9.3)")
    print(f"    Clave disponible      : {'sí' if key.exists() else 'NO'}")

    print(f"\n  --- Instrucción para el subagente ---\n")
    print(f"    Definición: agents/evaluator.md")
    print(f"    Tarea: evaluar el cierre de {SCENARIO} contra rubrics/L2.yaml,")
    print(f"    comparando el informe y las queries contra la clave, y")
    print(f"    reportando la brecha de auto-evaluación.\n")

    ready = report.exists() and key.exists() and selfcheck is not None
    print(f"  {'✓ Listo para evaluar.' if ready else '⚠ Falta completar pasos.'}\n")
    return 0 if ready else 1


def show_status():
    session = load_session()
    selfcheck = load_selfcheck()
    report = PROGRESS / f"informe-{SCENARIO}.md"

    print(f"\n  {SCENARIO} — estado\n")
    print(f"    Queries        : {len(session.get('queries', []))}")
    print(f"    Pistas         : {session.get('hints_used', 0)}")
    print(f"    Informe        : {'escrito' if report.exists() else 'pendiente'}")
    print(f"    Auto-evaluación: {'hecha' if selfcheck else 'pendiente'}\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    if args.publish:
        return run_publish()
    if args.package:
        return build_package()
    if args.status:
        return show_status()
    return run_selfcheck()


if __name__ == "__main__":
    sys.exit(main())
