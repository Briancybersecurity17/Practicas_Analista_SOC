"""
Simulacro de entrevista técnica (SPEC §14bis.3).

    python interview.py                 # una pregunta al azar
    python interview.py --full          # ronda de 5 preguntas
    python interview.py --id Q-05       # una pregunta puntual
    python interview.py --review        # tus respuestas vs. las modelo
    python interview.py --rubric        # qué se evalúa

Esto entrena una habilidad **distinta** de todo el resto del simulador.
El spec te evalúa por lo que escribís con tiempo; una entrevista te pone
una alerta en pantalla y pregunta "¿qué hacés primero?" — hablando,
ordenado, sin trabarte.

DOS REGLAS que hacen al ejercicio:

  1. Se responde de una sola vez. No hay editar ni volver atrás. Si
     pudieras editar, esto sería redacción — la habilidad que ya entrenan
     §12 y §13.

  2. La respuesta modelo aparece DESPUÉS de que respondiste. Verla antes
     convierte el ejercicio en lectura.

El feedback es sobre **cómo comunicaste**, no sobre si acertaste. Una
respuesta técnicamente correcta puede fallar la entrevista por desordenada,
y una con un hueco admitido puede pasarla.
"""

import argparse
import json
import random
import sys
import textwrap
import time
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent

import yaml  # noqa: E402

if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

BANK = ROOT / "training" / "interview-bank.yaml"
PROFILE = "brian"
ANSWERS = ROOT / "progress" / PROFILE / "interview.json"


def load_bank():
    return load_content_yaml(BANK)


# `path` es opcional para que la consola web (console/server.py) use el
# mismo archivo resuelto desde SU `PROGRESS` — así un test HTTP lo puede
# sandboxear igual que la sesión. Sin argumento, el comportamiento del CLI
# no cambia. CLI y web comparten el mismo historial a propósito.
def load_answers(path=None):
    path = Path(path) if path else ANSWERS
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"rounds": []}


def save_answers(data, path=None):
    path = Path(path) if path else ANSWERS
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8")


# ── Lógica pura, compartida entre el CLI y la consola web ─────────────

# Lo que revela la respuesta. Nunca sale antes de que el alumno respondió.
REVEAL_FIELDS = ("expected_points", "strong_answer", "weak_answer",
                 "tell", "spec_ref")

KINDS = ("concepto", "situacional", "trampa")


def now_iso():
    # Milisegundos: `started` identifica la ronda, y dos rondas que
    # arrancan en el mismo segundo (web: doble click) no se deben pisar.
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def public_question(q):
    """La pregunta tal como se le muestra al alumno ANTES de responder."""
    return {k: v for k, v in q.items() if k not in REVEAL_FIELDS}


def pool_for(questions, kind=None):
    return [q for q in questions if q["kind"] == kind] if kind else list(questions)


def pick_single(questions, kind=None, rng=random):
    pool = pool_for(questions, kind)
    return [rng.choice(pool)] if pool else []


def previous_round_ids(data):
    """Ids respondidos en la ronda más reciente del historial.

    Es lo que `pick_round(avoid=...)` trata de no repetir: dos rondas
    seguidas no se pisan mientras el banco alcance (banco chico,
    auditoría 2026-12-08 #8c)."""
    rounds = data.get("rounds") or []
    if not rounds:
        return ()
    return tuple(a["id"] for a in (rounds[-1].get("answers") or []))


def pick_round(questions, kind=None, rng=random, avoid=()):
    """Hasta 2 por tipo, al azar, barajadas, máximo 5 (`--full`).

    Las de `avoid` (la ronda anterior) se usan de último: primero se
    llenan los cupos por tipo con preguntas frescas, y sólo se repite
    si con lo fresco no llega la ronda completa — el cupo de un tipo
    no justifica repetir una pregunta recién respondida."""
    # Una ronda realista mezcla tipos: las entrevistas no agrupan.
    avoid = set(avoid)
    by_kind = {}
    for q in pool_for(questions, kind):
        by_kind.setdefault(q["kind"], []).append(q)
    picked = []
    for k in KINDS:
        pool = by_kind.get(k, [])
        take = min(2, len(pool))
        fresh = [q for q in pool if q["id"] not in avoid]
        picked += rng.sample(fresh, min(take, len(fresh)))
    # Banco chico: si con frescas no llega a 5, recién ahí se repite —
    # y sólo lo necesario para completar la ronda, respetando el cupo
    # de 2 por tipo (la ronda completa gana: "repetir 2 es aritmética").
    if len(picked) < 5:
        vistos = {q["id"] for q in picked}
        for k in KINDS:
            if len(picked) >= 5:
                break
            pool = by_kind.get(k, [])
            take = min(2, len(pool))
            ya = sum(1 for q in picked if q["kind"] == k)
            seen = [q for q in pool if q["id"] in avoid
                    and q["id"] not in vistos]
            faltan = min(take - ya, 5 - len(picked), len(seen))
            if faltan > 0:
                elegidas = rng.sample(seen, faltan)
                picked += elegidas
                vistos.update(q["id"] for q in elegidas)
    rng.shuffle(picked)
    return picked[:5]


def upsert_round(data, round_entry):
    """Guarda la ronda reemplazando la versión previa con el mismo `started`.
    Se guarda incremental: cortar a mitad no pierde lo respondido."""
    data["rounds"] = [r for r in data["rounds"]
                      if r.get("started") != round_entry["started"]]
    data["rounds"].append(round_entry)
    return data


def round_tally(round_entry, rubric):
    """Tasa de auto-chequeo por criterio + los débiles (< 60%)."""
    tally = {}
    for a in round_entry["answers"]:
        for k, v in (a.get("self_check") or {}).items():
            tally.setdefault(k, []).append(v)
    by_id = {r["id"]: r for r in rubric}
    rows, weak = [], []
    for k, values in tally.items():
        if k not in by_id:
            continue
        rate = sum(values) / len(values)
        rows.append({"id": k, "asks": by_id[k]["asks"],
                     "rate": int(rate * 100), "n": len(values)})
        if rate < 0.6:
            weak.append(by_id[k])
    answers = round_entry["answers"]
    total_time = sum(a["seconds"] for a in answers)
    return {"rows": rows, "weak": weak, "total_seconds": total_time,
            "avg_seconds": round(total_time / len(answers)) if answers else 0,
            "count": len(answers)}


def progression(rounds):
    """Por ronda: % de auto-chequeo y segundos promedio (`--review`)."""
    out = []
    for r in rounds:
        if not r.get("answers"):
            continue
        marks = [v for a in r["answers"]
                 for v in (a.get("self_check") or {}).values()]
        rate = round(sum(marks) / len(marks) * 100) if marks else 0
        avg = round(sum(a["seconds"] for a in r["answers"]) / len(r["answers"]))
        out.append({"started": r["started"], "rate": rate, "avg_seconds": avg})
    return out


def wrap(text, indent=4, width=74):
    pad = " " * indent
    out = []
    for para in text.strip().split("\n\n"):
        joined = " ".join(line.strip() for line in para.splitlines())
        out.append(textwrap.fill(joined, width=width,
                                 initial_indent=pad, subsequent_indent=pad))
    return "\n\n".join(out)


def show_rubric():
    bank = load_bank()
    print(f"\n{'=' * 76}")
    print(f"  QUÉ SE EVALÚA EN UNA ENTREVISTA TÉCNICA")
    print(f"{'=' * 76}\n")
    print("  No es si acertaste: es cómo comunicaste. Una respuesta correcta")
    print("  pero desordenada falla la entrevista.\n")
    for r in bank["rubric"]:
        print(f"  {r['weight']:>3}%  {r['asks']}\n")
        print(f"       Bien:")
        print(wrap(r["good"], indent=9))
        print(f"\n       Mal:")
        print(wrap(r["bad"], indent=9))
        print()
    return 0


def ask(question, index=None, total=None):
    """
    Hace una pregunta y toma la respuesta de una sola vez.

    El cronómetro es informativo, no un límite: la presión del ejercicio
    viene de no poder editar, no de un reloj. Cortar a alguien a mitad de
    una idea enseña a apurarse, no a ordenarse.
    """
    header = f"  PREGUNTA {question['id']}"
    if index and total:
        header += f"   ({index} de {total})"
    print(f"\n{'=' * 76}")
    print(header)
    print(f"{'=' * 76}\n")
    print(f"  [{question['kind']} · {question['difficulty']}]\n")
    print(wrap(question["question"]))
    print(f"\n  {'-' * 72}")
    print(f"\n  Respondé en una sola pasada. Sin editar, sin volver atrás.")
    print(f"  Referencia de tiempo: ~{question['time_hint']}s "
          f"(informativa, no te corta).\n")
    print(f"  Terminá con una línea que diga solo: fin\n")

    started = time.monotonic()
    lines = []
    while True:
        try:
            line = input("  ")
        except (EOFError, KeyboardInterrupt):
            print("\n\n  Cortado.\n")
            return None
        if line.strip().lower() in ("fin", "/fin", "."):
            break
        lines.append(line)

    elapsed = round(time.monotonic() - started)
    answer = "\n".join(lines).strip()

    if len(answer) < 40:
        print(f"\n  Respuesta muy corta ({len(answer)} caracteres). En una")
        print(f"  entrevista real, un monosílabo es una respuesta perdida.\n")

    return {"id": question["id"], "answer": answer, "seconds": elapsed,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def show_model(question, given):
    """La respuesta modelo, recién después de responder."""
    print(f"\n  {'-' * 72}")
    print(f"\n  Respondiste en {given['seconds']}s "
          f"(referencia: {question['time_hint']}s), "
          f"{len(given['answer'].split())} palabras.\n")

    print(f"  --- Los puntos que una buena respuesta toca ---\n")
    for p in question["expected_points"]:
        print(wrap(f"· {p}", indent=4))
    print()

    print(f"  --- Una respuesta fuerte ---\n")
    print(wrap(question["strong_answer"], indent=6))

    if question.get("weak_answer"):
        print(f"\n  --- Y una respuesta débil, para no sonar así ---\n")
        print(wrap(question["weak_answer"], indent=6))

    print(f"\n  --- Qué mira el entrevistador ---\n")
    print(wrap(question["tell"], indent=6))

    print()

    # Auto-chequeo contra los 4 criterios. No lo califica el script: lo
    # califica el analista, porque la brecha entre lo que cree que
    # comunicó y lo que comunicó es el dato del ejercicio (§13.3).
    print(f"  --- Auto-chequeo ---\n")
    bank = load_bank()
    marks = {}
    for r in bank["rubric"]:
        while True:
            try:
                raw = input(f"  {r['asks']}  [s/n] ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                return marks
            if raw in ("s", "si", "sí", "y"):
                marks[r["id"]] = True
                break
            if raw in ("n", "no"):
                marks[r["id"]] = False
                break
            print("     s o n.")
    return marks


def run_round(questions):
    bank = load_bank()
    data = load_answers()
    round_entry = {"started": now_iso(), "answers": []}

    for i, q in enumerate(questions, 1):
        given = ask(q, i, len(questions))
        if given is None:
            break
        marks = show_model(q, given)
        given["self_check"] = marks
        round_entry["answers"].append(given)
        save_answers(upsert_round(load_answers(), round_entry))

    if not round_entry["answers"]:
        return 1

    print(f"\n{'=' * 76}")
    print(f"  RONDA TERMINADA — {len(round_entry['answers'])} preguntas")
    print(f"{'=' * 76}\n")

    # Lo útil no es un puntaje: es el patrón del auto-chequeo.
    summary = round_tally(round_entry, bank["rubric"])
    for row in summary["rows"]:
        print(f"    {row['rate']:>3}%  {row['asks']}")
    print()
    weak = summary["weak"]

    if weak:
        print(f"  Lo que conviene trabajar:\n")
        for r in weak:
            print(f"    · {r['asks']}")
            print(wrap(r["good"], indent=6))
            print()
    else:
        print(f"  Sin patrón débil en esta ronda.\n")

    total_time = sum(a["seconds"] for a in round_entry["answers"])
    print(f"  Tiempo total: {total_time}s "
          f"({round(total_time / len(round_entry['answers']))}s promedio)\n")
    print(f"    python interview.py --review    ver todas tus respuestas")
    print(f"    python interview.py --full      otra ronda\n")
    return 0


def cmd_review():
    bank = load_bank()
    data = load_answers()
    if not data["rounds"]:
        print("\n  Todavía no respondiste ninguna. `python interview.py`\n")
        return 1

    by_id = {q["id"]: q for q in bank["questions"]}

    print(f"\n{'=' * 76}")
    print(f"  TUS RESPUESTAS")
    print(f"{'=' * 76}\n")

    for r in data["rounds"]:
        print(f"  Ronda del {r['started'][:10]}\n")
        for a in r["answers"]:
            q = by_id.get(a["id"])
            if not q:
                continue
            print(f"  {a['id']} — {q['question'].strip().splitlines()[0]}")
            print(f"  ({a['seconds']}s, {len(a['answer'].split())} palabras)\n")
            print(wrap(a["answer"], indent=6))
            print()
            # Repaso con respuesta modelo (auditoría 2026-12-08, #6): el
            # modelo se veía una sola vez, al responder; sin compararlo,
            # repasar tus respuestas es releer tu propia redacción.
            print(f"  --- Los puntos que una buena respuesta toca ---\n")
            for p in q["expected_points"]:
                print(wrap(f"· {p}", indent=6))
            print(f"\n  --- Una respuesta fuerte ---\n")
            print(wrap(q["strong_answer"], indent=6))
            print()
        print(f"  {'-' * 72}\n")

    # Progresión: ¿las respuestas se van ordenando?
    prog = progression(data["rounds"])
    if len(prog) >= 2:
        print(f"  --- Progresión ---\n")
        for p in prog:
            print(f"    {p['started'][:10]}  auto-chequeo {p['rate']:>3}%  "
                  f"·  {p['avg_seconds']}s promedio")
        print()
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true",
                    help="ronda de 5 preguntas mezcladas")
    ap.add_argument("--id", metavar="Q-NN")
    ap.add_argument("--kind", choices=["concepto", "situacional", "trampa"])
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--rubric", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    bank = load_bank()
    questions = bank["questions"]

    if args.rubric:
        return show_rubric()
    if args.review:
        return cmd_review()
    if args.list:
        print()
        for q in questions:
            first = q["question"].strip().splitlines()[0]
            print(f"  {q['id']}  [{q['kind']:11} {q['difficulty']}]  {first}")
        print()
        return 0

    if args.id:
        found = [q for q in questions if q["id"].upper() == args.id.upper()]
        if not found:
            print(f"\n  No existe {args.id}. `python interview.py --list`\n")
            return 1
        return run_round(found)

    if args.full:
        # Evita lo respondido en la ronda anterior (misma regla que la
        # web): dos rondas seguidas no se pisan mientras alcance el banco.
        return run_round(pick_round(questions, args.kind,
                                    avoid=previous_round_ids(
                                        load_answers())))

    return run_round(pick_single(questions, args.kind))


if __name__ == "__main__":
    sys.exit(main())
