"""
Drill de matriz de acción (SPEC §11).

    python drill.py                 # empezar / continuar
    python drill.py --matrix        # ver la matriz de referencia
    python drill.py --status        # tu progreso
    python drill.py --reset

Tres pasos por señal:
  1. Te doy la señal CRUDA + contexto del entorno. Nada más.
  2. VOS estimás confidence y precisión, con justificación.   ← 60% del peso
  3. Elegís la acción y decís el costo del error en las dos direcciones
     (si actuás y era legítimo; y si no actuás y era un ataque real).

AISLAMIENTO: las claves de `action-drills.yaml` nunca se imprimen antes de
que respondas. La guía de la rúbrica te dice qué significa cada extremo
(igual que la pantalla); no te dice cuál estimó la clave: si lo hiciera,
la acción sería deducible de la tabla sin saber seguridad (§11.2).
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
_ENGINE = ROOT / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
import i18n_msg  # noqa: E402  (tr() del feedback, según el idioma del usuario)
import yaml  # noqa: E402
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

DRILLS = ROOT / "training" / "action-drills.yaml"
RUBRIC = ROOT / "rubrics" / "action-matrix.yaml"
ANSWERS = ROOT / "progress" / "brian" / "drill-answers.json"

LEVELS = ["baja", "media", "media-alta", "alta"]


def wrap(text, indent=4, width=70):
    """Los bloques YAML vienen en un párrafo largo; hay que cortarlos."""
    import textwrap
    pad = " " * indent
    return "\n".join(
        textwrap.fill(para.strip(), width=width,
                      initial_indent=pad, subsequent_indent=pad)
        for para in text.strip().split("\n\n") if para.strip()
    )
ACTIONS = [
    "BLOCK + HUNT",
    "CONTAIN + ESCALATE",
    "DETECT + HUNT",
    "MONITOR / ENRICH",
]


def load_drills():
    return yaml.safe_load(DRILLS.read_text(encoding="utf-8"))


def load_rubric():
    return load_content_yaml(RUBRIC)


def load_answers():
    if ANSWERS.exists():
        return json.loads(ANSWERS.read_text(encoding="utf-8"))
    return {}


def save_answers(data):
    ANSWERS.parent.mkdir(parents=True, exist_ok=True)
    ANSWERS.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def ask_choice(prompt, options):
    print(f"\n  {prompt}\n")
    for i, opt in enumerate(options, 1):
        print(f"    {i}) {opt}")
    while True:
        try:
            raw = input("\n  > ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print(f"  Elegí un número entre 1 y {len(options)}.")


def ask_text(prompt, min_len=20):
    print(f"\n  {prompt}")
    while True:
        try:
            raw = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if len(raw) >= min_len:
            return raw
        print(f"  Justificá en al menos {min_len} caracteres — "
              f"la justificación es lo que se evalúa.")


def show_matrix():
    rubric = load_rubric()
    print(f"\n{'=' * 72}")
    print("  MATRIZ DE ACCIÓN")
    print(f"{'=' * 72}\n")
    print("  Dos ejes:\n")
    print(f"    CONFIDENCE  — {rubric['model']['confidence']['asks']}")
    print(f"    PRECISIÓN   — {rubric['model']['precision']['asks']}\n")
    print("""              PRECISIÓN ALTA              PRECISIÓN BAJA
            ┌──────────────────────┬──────────────────────┐
  CONF      │                      │                      │
  ALTA      │   BLOCK + HUNT       │  CONTAIN + ESCALATE  │
            │   (actuá, es seguro) │  (real pero sucio)   │
            ├──────────────────────┼──────────────────────┤
  CONF      │                      │                      │
  BAJA      │   DETECT + HUNT      │  MONITOR / ENRICH    │
            │   (alertá y cazá)    │  (juntá contexto)    │
            └──────────────────────┴──────────────────────┘""")
    print(f"\n  REGLA QUE GOBIERNA TODO:\n")
    print(wrap(rubric["governing_rule"], indent=4))
    print()
    return 0


def grade(answer, key, rubric):
    """Califica una respuesta. Coherencia > coincidencia (§11.3)."""
    score = 0
    notes = []

    def level(value):
        return i18n_msg.tr("srv.drill.level." + value.replace("-", "."))

    def distance(a, b):
        return abs(LEVELS.index(a) - LEVELS.index(b))

    # Confidence — 30
    d = distance(answer["confidence"], key["confidence"])
    pts = {0: 30, 1: 21, 2: 10}.get(d, 3)
    score += pts
    if d == 0:
        notes.append(("confidence", "ok",
                      i18n_msg.tr("srv.drill.confidence.ok",
                                  level=level(answer["confidence"]))))
    else:
        notes.append(("confidence", "off",
                      i18n_msg.tr("srv.drill.confidence.off",
                                  given=level(answer["confidence"]),
                                  expected=level(key["confidence"]))))

    # Precisión — 30
    d = distance(answer["precision"], key["precision"])
    pts = {0: 30, 1: 21, 2: 10}.get(d, 3)
    score += pts
    if d == 0:
        notes.append(("precision", "ok",
                      i18n_msg.tr("srv.drill.precision.ok",
                                  level=level(answer["precision"]))))
    else:
        notes.append(("precision", "off",
                      i18n_msg.tr("srv.drill.precision.off",
                                  given=level(answer["precision"]),
                                  expected=level(key["precision"]))))

    # Acción — 20, contra TUS estimaciones (coherence_over_correctness).
    # Un modificador (adversario activo, fuera de autoridad, credenciales
    # comprometidas) hace que ESCALATE también sea coherente: la matriz dice
    # cuán fuerte podés actuar, el modificador dice quién decide.
    coherent = rubric["matrix"][answer["confidence"]][answer["precision"]]
    valid = {coherent}
    if key.get("modifier"):
        valid.add(key["action"])

    if answer["action"] in valid:
        score += 20
        if answer["action"] == key["action"]:
            notes.append(("action", "ok",
                          i18n_msg.tr("srv.drill.action.ok",
                                      action=answer["action"])))
        else:
            notes.append(("action", "coherent",
                          i18n_msg.tr("srv.drill.action.coherent",
                                      action=answer["action"],
                                      confidence=level(answer["confidence"]),
                                      precision=level(answer["precision"]),
                                      expected=key["action"])))
    else:
        score += 5
        notes.append(("action", "incoherent",
                      i18n_msg.tr("srv.drill.action.incoherent",
                                  confidence=level(answer["confidence"]),
                                  precision=level(answer["precision"]),
                                  coherent=coherent,
                                  action=answer["action"])))

    # Penalización desproporcionada: BLOCK con confidence baja
    blocked_low = (answer["action"].startswith("BLOCK")
                   and answer["confidence"] in ("baja", "media"))
    if blocked_low:
        score -= 25
        notes.append(("penalty", "severe",
                      i18n_msg.tr("srv.drill.penalty.block",
                                  level=level(answer["confidence"]))))

    # Costo del error — 20
    cost = answer.get("error_cost", "")
    if len(cost) >= 60:
        score += 20
        notes.append(("cost", "ok", i18n_msg.tr("srv.drill.cost.ok")))
    elif len(cost) >= 20:
        score += 12
        notes.append(("cost", "thin", i18n_msg.tr("srv.drill.cost.thin")))
    else:
        notes.append(("cost", "missing",
                      i18n_msg.tr("srv.drill.cost.missing")))

    return max(0, min(100, score)), notes


def run_signal(drill, rubric, index, total):
    print(f"\n{'=' * 72}")
    print(f"  SEÑAL {drill['id']}   ({index}/{total})")
    print(f"{'=' * 72}")

    print(f"\n  --- La señal ---\n")
    for line in drill["signal"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  --- Contexto del entorno ---\n")
    for line in drill["context"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  {'─' * 68}")
    print("  PASO 1 y 2 — estimá los dos ejes. Esto pesa el 60%.")
    print(f"  {'─' * 68}")

    confidence = ask_choice("CONFIDENCE — ¿qué tan seguro estás de que esto "
                            "es malicioso?", LEVELS)
    if confidence is None:
        return None
    conf_why = ask_text("¿Por qué? Citá qué evidencia la sostiene.")
    if conf_why is None:
        return None

    _prec = rubric["model"]["precision"]
    _scale = _prec.get("scale") or {}
    print(f"\n  PRECISIÓN — {str(_prec['asks']).strip()}")
    for _lvl in ("alta", "baja"):
        if _scale.get(_lvl):
            print(f"    {_lvl.upper()}: {' '.join(str(_scale[_lvl]).split())}")
    precision = ask_choice("¿Qué tan exacta es esta señal? Elegí el nivel.",
                           LEVELS)
    if precision is None:
        return None
    prec_why = ask_text("¿Por qué? ¿Qué cosas legítimas caerían con esto?")
    if prec_why is None:
        return None

    print(f"\n  {'─' * 68}")
    print("  PASO 3 — ahora sí, la acción.")
    print(f"  {'─' * 68}")

    action = ask_choice("¿Qué hacés?", ACTIONS)
    if action is None:
        return None
    cost = ask_text("Costo del error, en DOS direcciones: ¿qué se rompe si "
                    "actuás y era legítimo? ¿Y qué pasa si no actuás y era "
                    "un ataque real? Sé concreto.", min_len=30)
    if cost is None:
        return None

    answer = {
        "confidence": confidence, "confidence_why": conf_why,
        "precision": precision, "precision_why": prec_why,
        "action": action, "error_cost": cost,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

    score, notes = grade(answer, drill["key"], rubric)
    answer["score"] = score

    print(f"\n  {'═' * 68}")
    print(f"  {score}/100")
    print(f"  {'═' * 68}\n")

    import textwrap
    for _, status, text in notes:
        mark = {"ok": "✓", "coherent": "✓", "off": "·",
                "thin": "·", "missing": "✗", "incoherent": "✗",
                "severe": "✗✗"}.get(status, "·")
        print(textwrap.fill(text, width=70, initial_indent=f"  {mark} ",
                            subsequent_indent="     "))

    print(f"\n  --- Razonamiento de referencia ---\n")
    print(wrap(drill["key"]["reasoning"]))
    print(f"\n  --- Costo del error ---\n")
    print(wrap(drill["key"]["error_cost"]))
    if drill["key"].get("teaches"):
        print(f"\n  --- La lección ---\n")
        print(wrap(drill["key"]["teaches"]))
    print()
    return answer


def show_status():
    data = load_drills()
    answers = load_answers()
    done = [a for a in answers.values() if "score" in a]

    print(f"\n  Drill de matriz de acción — {len(done)}/{len(data['signals'])} señales\n")
    if not done:
        print("    Todavía no empezaste.  python drill.py\n")
        return 0

    for signal in data["signals"]:
        a = answers.get(signal["id"])
        if not a:
            continue
        k = signal["key"]
        conf = "✓" if a["confidence"] == k["confidence"] else "·"
        prec = "✓" if a["precision"] == k["precision"] else "·"
        print(f"    {signal['id']}  {a['score']:>3}/100   "
              f"conf {conf}  prec {prec}   {a['action']}")

    avg = sum(a["score"] for a in done) / len(done)
    print(f"\n    Promedio: {avg:.0f}/100")

    conf_ok = sum(1 for s in data["signals"]
                  if (a := answers.get(s["id"])) and a["confidence"] == s["key"]["confidence"])
    prec_ok = sum(1 for s in data["signals"]
                  if (a := answers.get(s["id"])) and a["precision"] == s["key"]["precision"])
    print(f"    Confidence acertada: {conf_ok}/{len(done)}")
    print(f"    Precisión acertada : {prec_ok}/{len(done)}")

    if prec_ok < conf_ok:
        print(f"\n    Patrón: estimás mejor 'es real' que 'cuánto arrastro'.")
        print(f"    Es lo normal — la precisión es lo que más se subestima.")
    print()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.matrix:
        return show_matrix()
    if args.status:
        return show_status()
    if args.reset:
        if ANSWERS.exists():
            ANSWERS.unlink()
        print("\n  Drill reiniciado.\n")
        return 0

    data = load_drills()
    rubric = load_rubric()
    answers = load_answers()

    pending = [s for s in data["signals"] if s["id"] not in answers]
    if not pending:
        print("\n  Ya completaste las 10 señales.\n")
        return show_status()

    print(f"\n{'=' * 72}")
    print("  DRILL — MATRIZ DE ACCIÓN")
    print(f"{'=' * 72}\n")
    print("  Te doy una señal cruda y el contexto del entorno.")
    print("  VOS estimás confidence y precisión, con justificación, y recién")
    print("  después elegís la acción.\n")
    print("  Por qué en ese orden: si te diera los niveles ya estimados, la")
    print("  acción sale de leer una tabla. Lo difícil — y lo que se evalúa —")
    print("  es estimar los ejes vos mismo (§11.2).\n")
    print(f"  Pendientes: {len(pending)} de {len(data['signals'])}")
    print("  Ctrl+C para cortar; se guarda lo respondido.\n")

    total = len(data["signals"])
    for signal in pending:
        index = [s["id"] for s in data["signals"]].index(signal["id"]) + 1
        answer = run_signal(signal, rubric, index, total)
        if answer is None:
            print("\n  Cortado. Progreso guardado.\n")
            break
        answers[signal["id"]] = answer
        save_answers(answers)

    return show_status()


if __name__ == "__main__":
    sys.exit(main())
