"""
Pista de aprendizaje de KQL/SPL (SPEC §9).

    python training/practice.py              # listar ejercicios
    python training/practice.py T1-5         # ver un ejercicio
    python training/practice.py T1-5 --s3    # con la query completa explicada
    python training/practice.py T1-5 -q '...'   # verificar tu query
    python training/practice.py --solve      # correr todas las soluciones S3

El verificador **ejecuta tu query** y compara el resultado, no el texto. Si
llegás al resultado correcto por otro camino, vale igual: no hay una única
query buena.

La lógica de cargar, verificar y juzgar vive en `track.py`, compartida con la
consola web: si estuviera duplicada, el día que cambie un criterio la CLI y
la web calificarían distinto.
"""

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine" / "query"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from errors import QueryError  # noqa: E402,F401
from track import (LEVEL_TITLES, LEVELS, QueryEngine, check_expectation,  # noqa: E402
                   dataset_path, find, load_dataset, load_exercises)

HERE = Path(__file__).resolve().parent


def show_exercise(level, item, stack, scaffold):
    print(f"\n{'=' * 70}")
    print(f"  {item['id']}  ·  nivel {level}  ·  stack {stack.upper()}")
    print(f"{'=' * 70}\n")

    if level == "T0":
        print(f"  {item['question']}\n")
        for i, option in enumerate(item["options"][stack]):
            print(f"    {chr(97 + i)}) {option}")
        print()
        return

    for line in item["task"].strip().splitlines():
        print(f"  {line}")
    print(f"\n  Enseña: {item['teaches']}")

    scaffolds = item.get("scaffold", {})
    level_key = scaffold.upper()

    if level_key == "S3":
        block = scaffolds.get("S3", {})
        print(f"\n  --- Query completa ({stack.upper()}) ---\n")
        for line in block.get(stack, "").strip().splitlines():
            print(f"    {line}")
        print(f"\n  --- Por qué ---\n")
        for line in block.get("explain", "").strip().splitlines():
            print(f"    {line}")
    elif level_key == "S2":
        block = scaffolds.get("S2", {})
        print(f"\n  --- Completá los huecos ({stack.upper()}) ---\n")
        for line in block.get(stack, "").strip().splitlines():
            print(f"    {line}")
    elif level_key == "S1":
        print(f"\n  Pista: {scaffolds.get('S1', '')}")
    else:
        print("\n  (sin andamiaje — escribí la query vos)")

    print(f"\n  Verificá con:")
    print(f"    python training/practice.py {item['id']} --{stack} -q \"tu query\"")
    print(f"\n  O sin copiar nada, en la consola:")
    print(f"    python console/server.py   →  Entrenamiento  →  {item['id']}\n")


def verify(engine, item, query_text):
    print(f"\n  Tu query:\n")
    for line in query_text.strip().splitlines():
        print(f"    {line}")
    print()

    try:
        result = engine.run(query_text)
    except QueryError as e:
        print("  ✗ El motor rechazó la query:\n")
        print("    " + str(e).replace("\n", "\n    "))
        print()
        return False

    print("  " + result.format_table(max_rows=12).replace("\n", "\n  "))

    problems = check_expectation(result, item.get("expect", {}))
    print()
    if problems:
        print("  ✗ No es lo que buscábamos:")
        for p in problems:
            print(f"      · {p}")
        print(f"\n    Probá con --s2 para ver la estructura, o --s3 para la respuesta.\n")
        return False

    print("  ✓ Correcto.\n")
    return True


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("exercise", nargs="?", help="ID del ejercicio (ej. T1-5)")
    ap.add_argument("-q", "--query", help="tu query, para verificar")
    ap.add_argument("--kql", action="store_true")
    ap.add_argument("--spl", action="store_true")
    ap.add_argument("--s3", action="store_true", help="query completa + explicación")
    ap.add_argument("--s2", action="store_true", help="plantilla con huecos")
    ap.add_argument("--s1", action="store_true", help="solo la intención")
    ap.add_argument("--s0", action="store_true", help="sin ayuda")
    ap.add_argument("--solve", action="store_true", help="correr todas las soluciones")
    args = ap.parse_args()

    data = load_exercises()
    stack = "spl" if args.spl else "kql"
    scaffold = next((s for s in ("s3", "s2", "s1", "s0") if getattr(args, s)), "s2")

    if args.solve:
        return run_all_solutions(data)

    if not args.exercise:
        print("\n  Ejercicios disponibles (SPEC §9.2)\n")
        for level in LEVELS:
            print(f"  {level} · {LEVEL_TITLES[level]}")
            for item in data.get(level, []):
                text = item.get("task") or item.get("question", "")
                first = " ".join(text.strip().split())[:62]
                print(f"      {item['id']:<7} {first}")
            print()
        print("  python training/practice.py T1-1 --s3\n")
        return 0

    level, item = find(data, args.exercise)
    if not item:
        print(f"\n  No existe el ejercicio '{args.exercise}'.")
        print("  Corré sin argumentos para ver la lista.\n")
        return 1

    events = load_dataset(data, item=item)
    engine = QueryEngine(events, stack=stack)

    if args.query:
        if level == "T0":
            print("\n  Los ejercicios T0 se responden eligiendo una opción, no con una query.\n")
            return 1
        return 0 if verify(engine, item, args.query) else 1

    show_exercise(level, item, stack, scaffold)
    return 0


def run_all_solutions(data):
    """Verifica que cada solución S3 produzca el resultado que el ejercicio declara."""
    print("\n  Verificando las soluciones de referencia...\n")
    ok = fail = 0

    # Varios ejercicios pueden declarar su propio `dataset:` (Task 4 del
    # plan de contenido de SC-002 — telemetría Linux, dataset separado del
    # default). Se carga una vez por ruta, no por ejercicio.
    datasets = {}

    def events_for(item):
        path = dataset_path(data, item)
        if path not in datasets:
            datasets[path] = load_dataset(data, item=item)
        return datasets[path]

    for level in ("T1", "T2"):
        for item in data.get(level, []):
            events = events_for(item)
            for stack in ("kql", "spl"):
                engine = QueryEngine(events, stack=stack)
                query = item.get("scaffold", {}).get("S3", {}).get(stack)
                if not query:
                    continue
                label = f"{item['id']} [{stack}]"
                try:
                    result = engine.run(query)
                except QueryError as e:
                    print(f"  [FAIL] {label}: {str(e).splitlines()[0]}")
                    fail += 1
                    continue

                problems = check_expectation(result, item.get("expect", {}))
                if problems:
                    print(f"  [FAIL] {label}: {problems[0]}")
                    fail += 1
                else:
                    print(f"  [PASS] {label}  →  {result.count} filas")
                    ok += 1

    print(f"\n  {ok}/{ok + fail} soluciones correctas\n")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
