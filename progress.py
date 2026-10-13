"""
Tu progreso (SPEC §14).

    python progress.py                # el panel completo
    python progress.py --gaps         # solo los huecos
    python progress.py --next         # qué escenario conviene ahora
    python progress.py --scaffold     # qué andamiaje te corresponde

No hay un puntaje acumulado a propósito. Lo que importa de §14 son las
**señales**: en qué dimensión fallás sostenidamente, si te sobre-evaluás, y
si pivoteás sin que nadie te lo pida. Un número grande esconde todo eso.
"""

import argparse
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine" / "progress"))

import yaml  # noqa: E402

from tracker import (  # noqa: E402
    DIMENSIONS, bias_next_scenario, gaps, load_history, recurring_notes,
    scaffold_now, summary,
)

PROFILE = "brian"


def load_config():
    return yaml.safe_load((ROOT / "lab.config.yaml").read_text(encoding="utf-8"))


def bar(fraction, width=18):
    filled = int(round(fraction * width))
    return "█" * filled + "·" * (width - filled)


def show_panel():
    history = load_history(PROFILE)
    cases = history["cases"]
    config = load_config()

    print(f"\n{'=' * 70}")
    print(f"  PROGRESO — {PROFILE}")
    print(f"{'=' * 70}\n")

    if not cases:
        print("  Todavía no cerraste ningún caso.\n")
        print("    python console/server.py    (jugar en la consola)")
        print("    python play.py              (jugar en terminal)\n")
        return 0

    print(f"  Casos cerrados: {len(cases)}")
    totals = [c["evaluation"].get("total") for c in cases
              if c["evaluation"].get("total") is not None]
    if totals:
        trend = " → ".join(str(t) for t in totals)
        print(f"  Notas: {trend}")
        if len(totals) >= 2:
            delta = totals[-1] - totals[-2]
            print(f"  Último cambio: {delta:+d}")
    print()

    # ── Rúbrica por dimensión ──────────────────────────────────────────
    g = gaps(history)
    print("  --- Por dimensión (último caso) ---\n")
    last = cases[-1]["evaluation"].get("scores", {})
    weak_ids = {x["dimension"] for x in g["weak"]}
    for dim_id, name, weight in DIMENSIONS.values():
        got = last.get(dim_id)
        if not got:
            continue
        score, w = got
        frac = score / w if w else 0
        # "hueco" se reserva para lo sostenido en varios casos; con un solo
        # caso es "bajo", que es un dato distinto y hay que decirlo distinto.
        if dim_id in weak_ids:
            flag = "  ← hueco sostenido"
        elif frac < 0.6:
            flag = "  ← bajo"
        else:
            flag = ""
        print(f"    {name:28} {bar(frac)}  {score:>2}/{w:<2} "
              f"({weight}%){flag}")
    if not g["enough_data"]:
        print(f"\n    Con {len(cases)} caso no hay patrón todavía: lo marcado")
        print(f"    como 'bajo' se confirma —o se descarta— en el próximo.")
    print()

    # ── Cobertura MITRE evidenciada ────────────────────────────────────
    s = summary(history)
    cov = s["coverage"]
    print("  --- Cobertura MITRE evidenciada (§14, riesgo #13) ---\n")
    if cov["evidenced"]:
        print(f"    Con evidencia ({len(cov['evidenced'])}): "
              f"{', '.join(cov['evidenced'])}")
    if cov["unsupported"]:
        print(f"    SIN respaldo  ({len(cov['unsupported'])}): "
              f"{', '.join(cov['unsupported'])}  ← resta")
        print(f"\n    Etiquetar una técnica sin un evento que la sostenga no")
        print(f"    suma cobertura: la descuenta. Es el riesgo #13.")
    print()

    # ── Soltura con queries ────────────────────────────────────────────
    fl = cases[-1]["fluency"]
    print("  --- Soltura con queries ---\n")
    print(f"    Queries: {fl['queries']}  ·  con error: {fl['errors']}")
    print(f"    Usados:     {', '.join(fl['operators_used']) or '—'}")
    print(f"    Sin usar:   {', '.join(fl['operators_unused']) or '—'}")
    print(f"    Pivoteo sin ayuda: "
          f"{'sí (' + ', '.join(fl['t2_operators']) + ')' if fl['pivots_unaided'] else 'NO'}")
    if not fl["pivots_unaided"]:
        print(f"\n    El umbral de L2 es correlacionar fuentes. Sin `join` ni")
        print(f"    `bin`, el alcance real se te va a escapar siempre.")
    print()

    # ── Brecha de auto-evaluación ──────────────────────────────────────
    gapinfo = cases[-1].get("selfcheck_gap")
    if gapinfo and gapinfo.get("overconfidence") is not None:
        over = gapinfo["overconfidence"]
        print("  --- Brecha de auto-evaluación ---\n")
        print(f"    Te marcaste {gapinfo['claimed']}/{gapinfo['of']} "
              f"({gapinfo['claimed_pct']}%)  ·  real {gapinfo['actual']}/100")
        label = ("sobre-confianza" if over > 15
                 else "calibrado" if abs(over) <= 15 else "sub-estimación")
        print(f"    Brecha: {over:+d} puntos  →  {label}")
        if over > 15:
            print(f"\n    Marcar 'sí' en lo que no hiciste es peor que no")
            print(f"    haberlo hecho: no vas a volver a revisarlo.")
        print()

    # ── Huecos y qué sigue ─────────────────────────────────────────────
    if s["notes"]:
        print("  --- Huecos recurrentes ---\n")
        for note in s["notes"]:
            print(f"    · {note}\n")

    if not g["enough_data"]:
        print("  (Hacen falta 2 casos cerrados para separar patrón de ruido.)\n")

    bias = s["bias"]
    print("  --- Qué conviene ahora ---\n")
    for line in bias["reason"].splitlines():
        print(f"    {line}")
    print()

    scaffold, why = scaffold_now(history, config.get("query_scaffold", "auto"),
                                 config.get("tool_track", "T1"))
    print(f"    Andamiaje: {scaffold}")
    print(f"    ({why})\n")
    return 0


def show_gaps():
    history = load_history(PROFILE)
    g = gaps(history)
    print()
    if not g["weak"]:
        print(f"  Sin huecos sostenidos. "
              f"{'' if g['enough_data'] else '(Hacen falta 2 casos.)'}\n")
        return 0
    print("  Huecos sostenidos, de mayor a menor peso:\n")
    for w in g["weak"]:
        print(f"    {w['name']:28} {bar(w['avg'])}  "
              f"{int(w['avg'] * 100)}%  (peso {w['weight']}%)")
    print()
    for note in recurring_notes(history):
        print(f"    · {note}\n")
    return 0


def show_next():
    bias = bias_next_scenario(load_history(PROFILE))
    print()
    if bias["focus"]:
        print(f"  Foco sugerido: **{bias['focus']}**\n")
    for line in bias["reason"].splitlines():
        print(f"  {line}")
    print()
    if bias["focus"]:
        print(f"  Para fijarlo en el lab:\n")
        print(f"      focus: {bias['focus']}      # en lab.config.yaml\n")
    return 0


def show_scaffold():
    config = load_config()
    scaffold, why = scaffold_now(
        load_history(PROFILE), config.get("query_scaffold", "auto"),
        config.get("tool_track", "T1"))
    print(f"\n  Andamiaje: {scaffold}")
    print(f"  {why}\n")
    print("  S3 query completa · S2 plantilla con huecos · "
          "S1 solo la intención · S0 nada\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gaps", action="store_true")
    ap.add_argument("--next", action="store_true")
    ap.add_argument("--scaffold", action="store_true")
    args = ap.parse_args()

    if args.gaps:
        return show_gaps()
    if args.next:
        return show_next()
    if args.scaffold:
        return show_scaffold()
    return show_panel()


if __name__ == "__main__":
    sys.exit(main())
