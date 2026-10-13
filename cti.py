"""
De CTI a control medible (SPEC §10.6).

    python cti.py                    # el briefing y los TTPs
    python cti.py --work             # decidir control para cada TTP
    python cti.py --review           # tus decisiones vs. la referencia
    python cti.py --errors           # los errores de criterio típicos

El techo de la pista de detección. No hay escenario ni dataset: la entrada
es un **reporte de amenaza real** y la salida son controles.

Para cada TTP decidís DETECTION / BLOCK / HUNT / MONITOR, lo justificás, y
escribís la Sigma de lo que elegiste detectar.

Se evalúa el CRITERIO, no la coincidencia. Podés elegir DETECTION donde la
referencia dice BLOCK y tener razón, si tu justificación contempla tu
entorno. Lo que no podés es elegir BLOCK sin presupuestar qué rompe.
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

import yaml  # noqa: E402

EXERCISE = ROOT / "detection" / "cti-exercises" / "CTI-001-lunar-spider.yaml"
PROFILE = "brian"
ANSWERS = ROOT / "progress" / PROFILE / "cti-CTI-001.json"

CONTROLS = ["DETECTION", "BLOCK", "HUNT", "MONITOR"]


def load_exercise():
    return yaml.safe_load(EXERCISE.read_text(encoding="utf-8"))


def load_answers():
    if ANSWERS.exists():
        return json.loads(ANSWERS.read_text(encoding="utf-8"))
    return {"exercise": "CTI-001", "decisions": {}}


def save_answers(data):
    ANSWERS.parent.mkdir(parents=True, exist_ok=True)
    ANSWERS.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                       encoding="utf-8")


def wrap(text, indent=4, width=74):
    pad = " " * indent
    out = []
    for para in text.strip().split("\n\n"):
        joined = " ".join(line.strip() for line in para.splitlines())
        out.append(textwrap.fill(joined, width=width,
                                 initial_indent=pad, subsequent_indent=pad))
    return "\n\n".join(out)


def show_briefing():
    ex = load_exercise()
    src = ex["source"]

    print(f"\n{'=' * 76}")
    print(f"  {ex['id']} — {ex['title']}")
    print(f"{'=' * 76}\n")
    print(f"  Nivel {ex['level']}  ·  ~{ex['estimated_minutes']} min")
    print(f"\n  FUENTE REAL, verificada el {src['verified']}:\n")
    print(f"    {src['title']}")
    print(f"    {src['publisher']} · {src['published']}")
    print(f"    {src['url']}\n")
    print(f"  {'-' * 72}\n")
    print(wrap(ex["briefing"]))
    print(f"\n  --- Tu entorno ---\n")
    print(wrap(ex["environment_assumptions"]))

    print(f"\n  --- Los {len(ex['ttps'])} TTPs del reporte ---\n")
    for t in ex["ttps"]:
        print(f"    {t['id']:12} {t['name']}")

    print(f"\n  --- Qué se evalúa ---\n")
    for w in ex["evaluation"]["what_counts"]:
        print(f"    {w['weight']:>3}%  {w['id']}")
        print(wrap(w["asks"], indent=10))
        print()

    print(f"    python cti.py --work      decidir los controles")
    print(f"    python cti.py --errors    los errores típicos de criterio\n")
    return 0


def show_errors():
    ex = load_exercise()
    print(f"\n{'=' * 76}")
    print(f"  ERRORES DE CRITERIO QUE ESTE EJERCICIO BUSCA PROVOCAR")
    print(f"{'=' * 76}\n")
    print("  Leelos ANTES de trabajar. No es trampa: en un SOC real nadie te")
    print("  esconde los errores conocidos — te los enseñan el primer día.\n")
    for e in ex["evaluation"]["common_errors"]:
        print(f"  ✗ {e['error']}")
        print(wrap(e["why_wrong"], indent=6))
        print()
    return 0


def ask_control(ttp):
    print(f"\n{'=' * 76}")
    print(f"  {ttp['id']} — {ttp['name']}")
    print(f"{'=' * 76}\n")
    print("  Observable en el reporte:\n")
    print(wrap(ttp["observable"], indent=6))
    print()

    for i, c in enumerate(CONTROLS, 1):
        print(f"    {i}. {c}")
    print()

    while True:
        try:
            raw = input("  ¿Qué control aplicás? [1-4] ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if raw.isdigit() and 1 <= int(raw) <= 4:
            control = CONTROLS[int(raw) - 1]
            break
        print("     Elegí 1, 2, 3 o 4.")

    print(f"\n  ¿Por qué {control}? Y si es BLOCK o DETECTION: ¿qué se rompe")
    print(f"  o qué FP esperás? (mínimo una oración)\n")
    while True:
        try:
            why = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if len(why) >= 40:
            break
        print(f"     Muy corto ({len(why)} caracteres). El razonamiento es "
              f"lo que se evalúa.")

    return {"control": control, "why": why,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def cmd_work():
    ex = load_exercise()
    data = load_answers()

    pending = [t for t in ex["ttps"] if t["id"] not in data["decisions"]]
    if not pending:
        print(f"\n  Ya decidiste los {len(ex['ttps'])} TTPs.\n")
        print(f"    python cti.py --review\n")
        return 0

    print(f"\n  {len(pending)} TTPs pendientes de "
          f"{len(ex['ttps'])}. Ctrl+C para cortar y seguir después.\n")

    for ttp in pending:
        answer = ask_control(ttp)
        if answer is None:
            print("\n\n  Cortado. Lo decidido queda guardado.\n")
            save_answers(data)
            return 1
        data["decisions"][ttp["id"]] = answer
        save_answers(data)

    print(f"\n  Listo, {len(ex['ttps'])} TTPs decididos.\n")
    print(f"    python cti.py --review\n")
    return 0


def cmd_review():
    ex = load_exercise()
    data = load_answers()
    decisions = data["decisions"]

    if not decisions:
        print("\n  Todavía no decidiste nada. `python cti.py --work`\n")
        return 1

    print(f"\n{'=' * 76}")
    print(f"  TUS DECISIONES vs. LA REFERENCIA")
    print(f"{'=' * 76}\n")
    print(wrap(ex["evaluation"]["principle"]))
    print()

    same, diff = 0, 0
    mine = {}
    for ttp in ex["ttps"]:
        got = decisions.get(ttp["id"])
        if not got:
            continue
        key = ttp["key"]
        agree = got["control"] == key["control"]
        same += agree
        diff += not agree
        mine[got["control"]] = mine.get(got["control"], 0) + 1

        mark = "=" if agree else "≠"
        print(f"  {mark} {ttp['id']:12} vos: {got['control']:10} "
              f"referencia: {key['control']}")
        print(f"      {ttp['name']}")
        print(f"\n      Tu razón:")
        print(wrap(got["why"], indent=8))
        print(f"\n      La referencia:")
        print(wrap(key["why"], indent=8))
        print()

    print(f"  {'-' * 72}\n")
    print(f"  Coincidís en {same} de {same + diff}.\n")

    # Lo que importa no es cuántas coinciden: es si hay un sesgo sistemático.
    ref = ex["evaluation"]["key_distribution"]
    print(f"  Tu distribución vs. la de la referencia:\n")
    for c in CONTROLS:
        print(f"    {c:10} vos {mine.get(c, 0):>2}   referencia {ref.get(c, 0):>2}")
    print()

    blocks = mine.get("BLOCK", 0)
    total = sum(mine.values()) or 1
    if blocks / total > 0.4:
        print(f"  ⚠ {round(blocks / total * 100)}% en BLOCK. Revisá si")
        print(f"    presupuestaste lo que rompe cada bloqueo — es el error")
        print(f"    más caro de §11.\n")
    if not mine.get("HUNT"):
        print(f"  ⚠ Ningún HUNT. Hay cosas en este reporte que ya pueden")
        print(f"    existir en tu entorno (unattend.xml con credenciales):")
        print(f"    eso no se detecta, se busca y se remedia.\n")

    sigma = [t for t in ex["ttps"] if t.get("sigma_worthy")]
    print(f"  --- Siguiente paso ---\n")
    print(f"  {len(sigma)} de estos TTPs merecen una regla Sigma propia:\n")
    for t in sigma:
        print(f"    {t['id']:12} {t['name']}")
    print(f"\n  Escribilas y medilas: python detect.py")
    print(f"  Una regla sin medición es una opinión.\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", action="store_true")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--errors", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        if ANSWERS.exists():
            ANSWERS.unlink()
        print("\n  Decisiones borradas.\n")
        return 0
    if args.work:
        return cmd_work()
    if args.review:
        return cmd_review()
    if args.errors:
        return show_errors()
    return show_briefing()


if __name__ == "__main__":
    sys.exit(main())
