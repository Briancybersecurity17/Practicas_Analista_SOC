"""
Entrenamiento de escalado a IR (SPEC §12.4).

    python escalate.py                 # drill de decisión
    python escalate.py --criteria      # los criterios de referencia
    python escalate.py --handoff       # plantilla de handoff
    python escalate.py --status
    python escalate.py --reset

Dos habilidades separadas:
  A. DECIDIR si escala — contra criterios, no por corazonada
  B. ARMAR el handoff — para que IR arranque sin preguntarte nada

El umbral importa en las dos direcciones. Escalar de más quema al equipo de
IR; escalar de menos deja un incidente corriendo.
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
_ENGINE = ROOT / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
import i18n_msg  # noqa: E402  (tr() del feedback, según el idioma del usuario)
import yaml  # noqa: E402
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

CASES = ROOT / "training" / "escalation-cases.yaml"
CRITERIA = ROOT / "rubrics" / "escalation.yaml"
ANSWERS = ROOT / "progress" / "brian" / "escalation-answers.json"


def wrap(text, indent=4, width=70):
    pad = " " * indent
    return "\n".join(
        textwrap.fill(p.strip(), width=width, initial_indent=pad,
                      subsequent_indent=pad)
        for p in text.strip().split("\n\n") if p.strip()
    )


def load_cases():
    return yaml.safe_load(CASES.read_text(encoding="utf-8"))


def load_criteria():
    return load_content_yaml(CRITERIA)


def load_answers():
    return json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}


def save_answers(data):
    ANSWERS.parent.mkdir(parents=True, exist_ok=True)
    ANSWERS.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                       encoding="utf-8")


def show_criteria():
    c = load_criteria()
    print(f"\n{'=' * 72}")
    print("  CRITERIOS DE ESCALADO A IR")
    print(f"{'=' * 72}\n")
    print("  Dispara escalado:\n")
    for t in c["triggers"]:
        print(f"    · {t['text']}")
        print(wrap(t["why"], indent=6))
        print()
    print("  NO justifica escalar por sí solo:\n")
    for n in c["not_sufficient"]:
        print(f"    · {n['text']}")
        print(wrap(f"→ {n['instead']}", indent=6))
        print()
    return 0


def show_handoff_template():
    tpl = ROOT / "templates" / "ir-handoff.md"
    print()
    print(tpl.read_text(encoding="utf-8"))
    out = ROOT / "progress" / "brian" / "handoff-SC-001.md"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(tpl.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"\n  Copia para completar: {out.relative_to(ROOT)}\n")
    else:
        print(f"\n  Tu handoff: {out.relative_to(ROOT)}\n")
    return 0


def grade(answer, key, criteria):
    """40% decisión (15 el sí/no, 25 la justificación), por ahora."""
    score = 0
    notes = []

    def call(value):
        return i18n_msg.tr("srv.escalate.call." + ("yes" if value else "no"))

    correct = answer["escalate"] == key["escalate"]
    if correct:
        score += 15
        notes.append(("call", "ok",
                      i18n_msg.tr("srv.escalate.call.ok",
                                  call=call(key["escalate"]))))
    else:
        given = i18n_msg.tr("srv.escalate.decided."
                            + ("yes" if answer["escalate"] else "no"))
        notes.append(("call", "wrong",
                      i18n_msg.tr("srv.escalate.call.wrong", given=given,
                                  expected=call(key["escalate"]))))

    # Justificación: pesa más que el sí/no
    chosen = set(answer.get("triggers", []))
    expected = set(key.get("triggers", []))

    if key["escalate"]:
        hits = chosen & expected
        extra = chosen - expected
        if hits:
            ratio = len(hits) / len(expected)
            pts = int(25 * ratio) - (4 * len(extra))
            score += max(0, pts)
            if hits == expected and not extra:
                notes.append(("why", "ok",
                              i18n_msg.tr("srv.escalate.why.ok",
                                          hits=', '.join(sorted(hits)))))
            else:
                missing = expected - chosen
                msg = i18n_msg.tr("srv.escalate.why.identified",
                                  hits=', '.join(sorted(hits)))
                if missing:
                    msg += " " + i18n_msg.tr("srv.escalate.why.missing",
                                             items=', '.join(sorted(missing)))
                if extra:
                    msg += " " + i18n_msg.tr("srv.escalate.why.extra",
                                             items=', '.join(sorted(extra)))
                notes.append(("why", "partial", msg))
        else:
            notes.append(("why", "wrong",
                          i18n_msg.tr("srv.escalate.why.none",
                                      items=', '.join(sorted(expected)))))
    else:
        if not chosen:
            score += 25
            notes.append(("why", "ok",
                          i18n_msg.tr("srv.escalate.why.ok.none")))
        else:
            notes.append(("why", "wrong",
                          i18n_msg.tr("srv.escalate.why.wrong",
                                      items=', '.join(sorted(chosen)))))

    # Penalización desproporcionada: no escalar habiendo triggers
    if key["escalate"] and not answer["escalate"]:
        score -= 20
        notes.append(("penalty", "severe",
                      i18n_msg.tr("srv.escalate.penalty.under")))

    # Escalar sin trigger: quema credibilidad
    if not key["escalate"] and answer["escalate"]:
        score -= 10
        notes.append(("penalty", "alta",
                      i18n_msg.tr("srv.escalate.penalty.over")))

    return max(0, min(40, score)), notes


def run_case(case, criteria, index, total):
    print(f"\n{'=' * 72}")
    print(f"  CASO {case['id']}   ({index}/{total})")
    print(f"{'=' * 72}\n")
    for line in case["case"].strip().splitlines():
        print(f"    {line}")

    print(f"\n  {'─' * 68}")
    try:
        raw = input("  ¿Escalás a IR?  [s/n] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return None
    if raw not in ("s", "si", "sí", "y", "n", "no"):
        print("  Respondé s o n.")
        return run_case(case, criteria, index, total)
    escalate = raw[0] in ("s", "y")

    triggers = []
    if escalate:
        print("\n  ¿Qué triggers se cumplen? (números separados por coma)\n")
        for i, t in enumerate(criteria["triggers"], 1):
            print(f"    {i}) {t['text']}")
        try:
            picks = input("\n  > ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        for p in picks.replace(" ", "").split(","):
            if p.isdigit() and 1 <= int(p) <= len(criteria["triggers"]):
                triggers.append(criteria["triggers"][int(p) - 1]["id"])

    answer = {"escalate": escalate, "triggers": triggers,
              "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    score, notes = grade(answer, case["key"], criteria)
    answer["score"] = score

    print(f"\n  {'═' * 68}")
    print(f"  {score}/40")
    print(f"  {'═' * 68}\n")
    for _, status, text in notes:
        mark = {"ok": "✓", "partial": "·", "wrong": "✗",
                "severe": "✗✗", "alta": "✗"}.get(status, "·")
        print(textwrap.fill(text, width=70, initial_indent=f"  {mark} ",
                            subsequent_indent="     "))

    print(f"\n  --- Razonamiento ---\n")
    print(wrap(case["key"]["reasoning"]))
    if case["key"].get("teaches"):
        print(f"\n  --- La lección ---\n")
        print(wrap(case["key"]["teaches"]))
    print()
    return answer


def show_status():
    data = load_cases()
    answers = load_answers()
    done = [a for a in answers.values() if "score" in a]

    print(f"\n  Escalado a IR — {len(done)}/{len(data['cases'])} casos\n")
    if not done:
        print("    Todavía no empezaste.  python escalate.py\n")
        return 0

    for case in data["cases"]:
        a = answers.get(case["id"])
        if not a:
            continue
        want = case["key"]["escalate"]
        mark = "✓" if a["escalate"] == want else "✗"
        label = "escaló" if a["escalate"] else "no escaló"
        print(f"    {case['id']}  {a['score']:>2}/40  {mark}  {label}")

    avg = sum(a["score"] for a in done) / len(done)
    print(f"\n    Promedio: {avg:.0f}/40")

    # El patrón importa más que la nota
    over = sum(1 for c in data["cases"]
               if (a := answers.get(c["id"])) and a["escalate"] and not c["key"]["escalate"])
    under = sum(1 for c in data["cases"]
                if (a := answers.get(c["id"])) and not a["escalate"] and c["key"]["escalate"])

    if over or under:
        print()
        if over > under:
            print(f"    Patrón: escalás de más ({over} casos).")
            print(f"    Cuesta credibilidad. Al tercer falso escalado, IR deja")
            print(f"    de atenderte rápido — y eso te cuesta el que sí importa.")
        elif under > over:
            print(f"    Patrón: escalás de menos ({under} casos).")
            print(f"    Es el error más caro: deja incidentes corriendo mientras")
            print(f"    investigás con herramientas que no alcanzan.")
        else:
            print(f"    {over} de más, {under} de menos. Revisá los criterios.")
    print()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--criteria", action="store_true")
    ap.add_argument("--handoff", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.criteria:
        return show_criteria()
    if args.handoff:
        return show_handoff_template()
    if args.status:
        return show_status()
    if args.reset:
        if ANSWERS.exists():
            ANSWERS.unlink()
        print("\n  Reiniciado.\n")
        return 0

    data = load_cases()
    criteria = load_criteria()
    answers = load_answers()

    pending = [c for c in data["cases"] if c["id"] not in answers]
    if not pending:
        print(f"\n  Ya completaste los {len(data['cases'])} casos.\n")
        return show_status()

    _no = sum(1 for c in data["cases"] if not c["key"].get("escalate"))
    print(f"\n{'=' * 72}")
    print("  DECISIÓN DE ESCALADO A IR")
    print(f"{'=' * 72}\n")
    print("  Para cada caso: ¿escalás? Y si sí, ¿contra qué criterio?\n")
    print("  La justificación pesa más que el sí/no (25 vs 15). Acertar sin")
    print("  justificar fue suerte — la próxima acertás por la razón")
    print("  equivocada.\n")
    print(f"  Ojo: {_no} de estos {len(data['cases'])} NO escalan. "
          "Escalar de más tiene costo.\n")
    print(f"  Pendientes: {len(pending)} de {len(data['cases'])}\n")

    total = len(data["cases"])
    for case in pending:
        index = [c["id"] for c in data["cases"]].index(case["id"]) + 1
        answer = run_case(case, criteria, index, total)
        if answer is None:
            print("\n  Cortado. Progreso guardado.\n")
            break
        answers[case["id"]] = answer
        save_answers(answers)

    return show_status()


if __name__ == "__main__":
    sys.exit(main())
