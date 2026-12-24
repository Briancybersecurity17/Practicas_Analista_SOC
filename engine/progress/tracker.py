"""
Tracking de progreso y sesgo por huecos (SPEC §14, Fase 8).

    from tracker import load_history, gaps, bias_next_scenario, scaffold_now

Las cinco métricas que pide §14:

    1. Cobertura MITRE **evidenciada** — solo las técnicas mapeadas con un
       evento que las sostenga. Etiquetar sin evidencia RESTA (riesgo #13).
    2. Brecha de auto-evaluación — checklist propio vs. evaluación real.
    3. Huecos recurrentes — "tres casos seguidos sin revisar procesos padre".
    4. Soltura con queries — progresión de complejidad.
    5. Historial de rúbrica — evolución por dimensión.

Y lo que §14 pide que se haga con eso: **sesgar los escenarios futuros.** "Si
fallás sistemáticamente en identity, te van a llover escenarios de identity.
Eso es lo que un curso lineal no puede hacer."

FRONTERA DE AISLAMIENTO (§4.2): este módulo lee la **evaluación ya hecha**
(que es pública: el analista la recibió) y la sesión de queries. Nunca abre
`answer-key.yaml`: el veredicto ya viene resuelto por el subagente evaluador.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[2]

import yaml  # noqa: E402

# Dimensiones de la rúbrica, por número. §8.1 es la fuente de verdad.
DIMENSIONS = {
    1: ("chain_completeness", "Completitud de la cadena", 20),
    2: ("real_scope", "Alcance real", 20),
    3: ("investigation_quality", "Calidad de la investigación", 15),
    4: ("decision_escalation", "Decisión y escalado", 15),
    5: ("false_negatives", "Falsos negativos", 15),
    6: ("documentation", "Documentación", 3),
    7: ("epistemic_rigor", "Rigor epistémico", 8),
    8: ("process_fidelity", "Fidelidad de proceso", 4),
}

# Dominio al que pertenece cada dimensión débil, para sesgar la generación.
# No es uno a uno: fallar en "alcance real" es un problema transversal, pero
# se manifiesta sobre todo en casos con movimiento lateral e identidad.
DIMENSION_TO_FOCUS = {
    "chain_completeness": ["endpoint"],
    "real_scope": ["identity", "network"],
    "investigation_quality": ["endpoint", "network"],
    "decision_escalation": ["identity"],
    "false_negatives": ["endpoint"],
    "documentation": [],
    "epistemic_rigor": [],
    "process_fidelity": [],
}


# ── Lectura de una evaluación ──────────────────────────────────────────

def parse_evaluation(text):
    """
    Evaluación en markdown → notas por dimensión.

    El evaluador es un subagente que escribe prosa; lo único estructurado
    es la tabla de resumen. Se parsea de ahí, que es el formato estable, y
    si existe un `.json` al lado se prefiere ese.

    Devuelve {"scores": {dim_id: (nota, peso)}, "total": n, "band": str}.
    """
    scores, total, band = {}, None, None

    # | 1. Completitud de la cadena | 20 | 11 |
    for m in re.finditer(
            r"^\|\s*(\d)\.\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|",
            text, re.MULTILINE):
        n, _, weight, score = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
        if n in DIMENSIONS:
            scores[DIMENSIONS[n][0]] = (score, weight)

    m = re.search(r"\|\s*\*\*Total\*\*\s*\|\s*\*\*\d+\*\*\s*\|\s*\*\*(\d+)\*\*",
                  text)
    if m:
        total = int(m.group(1))

    m = re.search(r"\*\*(?:Banda|Band):\s*([^*\n]+?)\*\*", text)
    if m:
        band = m.group(1).strip()

    # Técnicas MITRE que la evaluación marca como NO sostenidas por evidencia.
    # Riesgo #13: etiquetar sin evidencia resta. Se detectan por el patrón
    # que el evaluador usa al señalarlas.
    unsupported = set()
    for m in re.finditer(r"(T\d{4}(?:\.\d{3})?)", text):
        tech = m.group(1)
        window = text[max(0, m.start() - 220):m.end() + 220].lower()
        if any(k in window for k in ("sin evidencia", "ningún evento",
                                     "ningun evento", "no sostiene",
                                     "sin respaldo", "no está sostenida",
                                     "inferencia disfrazada",
                                     "without evidence",
                                     "without supporting evidence",
                                     "no event", "unsupported",
                                     "does not support",
                                     "inference disguised")):
            unsupported.add(tech)

    return {"scores": scores, "total": total, "band": band,
            "unsupported_techniques": sorted(unsupported)}


def evidenced_coverage(answer_key_techniques, report_text, evaluation):
    """
    Cobertura MITRE **evidenciada** (§14, riesgo #13).

    Cuenta una técnica solo si el analista la mapeó Y la evaluación no la
    marcó como sin respaldo. Las técnicas del escenario vienen del veredicto
    del evaluador, no de la clave: este módulo no la lee.
    """
    claimed = set(re.findall(r"T\d{4}(?:\.\d{3})?", report_text or ""))
    unsupported = set(evaluation.get("unsupported_techniques", []))
    evidenced = claimed - unsupported
    return {
        "claimed": sorted(claimed),
        "evidenced": sorted(evidenced),
        "unsupported": sorted(claimed & unsupported),
        # Etiquetar sin evidencia resta: el neto puede ser menor que lo
        # reclamado, y esa es la señal que §13.2 quiere producir.
        "net": len(evidenced) - len(claimed & unsupported),
    }


def selfcheck_gap(selfcheck, evaluation):
    """
    Brecha de auto-evaluación (§14, métrica 2).

    No es "cuántos marcó bien": es si marcó **de más**. Marcar 'sí' en algo
    que no hizo es sobre-confianza, y es peor que no haberlo hecho — porque
    no va a volver a revisarlo.
    """
    if not selfcheck:
        return None
    answers = selfcheck.get("answers", {})
    claimed = sum(1 for v in answers.values() if v)
    total = len(answers)
    score = evaluation.get("total")
    if score is None:
        return {"claimed": claimed, "of": total, "overconfidence": None}

    # Heurística declarada: el checklist y la nota miden lo mismo en escalas
    # distintas. Si marcó 8/8 y sacó 52/100, la brecha es de 48 puntos.
    claimed_pct = (claimed / total * 100) if total else 0
    return {
        "claimed": claimed,
        "of": total,
        "claimed_pct": round(claimed_pct),
        "actual": score,
        "overconfidence": round(claimed_pct - score),
    }


def query_fluency(session):
    """
    Soltura con queries (§14, métrica 4).

    Mide complejidad por los operadores que el analista usó **por su
    cuenta**, no por cantidad de queries: 40 `where` seguidos no son
    progreso. Los operadores de T2 (`join`, `bin`) son el indicador que
    importa.
    """
    queries = session.get("queries", [])
    ok = [q for q in queries if not q.get("error")]
    text = " ".join(q["query"].lower() for q in ok)

    used = {
        "where": bool(re.search(r"\|\s*where\b|\|\s*search\b", text)),
        "project": bool(re.search(r"\|\s*project\b|\|\s*table\b", text)),
        "summarize": bool(re.search(r"\|\s*summarize\b|\|\s*stats\b", text)),
        "order": bool(re.search(r"\|\s*(order|sort)\b", text)),
        "distinct": bool(re.search(r"\|\s*distinct\b|\|\s*dedup\b", text)),
        "join": bool(re.search(r"\|\s*join\b", text)),
        "bin": bool(re.search(r"\bbin\s*\(|\btimechart\b", text)),
        "dcount": bool(re.search(r"\bdcount\s*\(", text)),
    }
    t2_ops = [op for op in ("join", "bin", "dcount") if used[op]]

    return {
        "queries": len(queries),
        "errors": len(queries) - len(ok),
        "operators_used": sorted(op for op, v in used.items() if v),
        "operators_unused": sorted(op for op, v in used.items() if not v),
        "t2_operators": t2_ops,
        # El umbral de L2 es pivotear: usar join o bin sin que nadie te lo
        # pida es la señal de que el salto está hecho.
        "pivots_unaided": bool(t2_ops),
    }


# ── Historial ──────────────────────────────────────────────────────────

def load_history(profile="brian", root=None, base_dir=None, exclude=None):
    """
    Reconstruye el historial leyendo lo que hay en progress/<perfil>/.

    No hay un archivo de historial que mantener en sincronía: se deriva de
    los artefactos de cada cierre. Un archivo derivado que se puede
    recalcular no se corrompe.

    `base_dir`, si se pasa, se usa tal cual como carpeta de evaluaciones
    -- sin reconstruir "progress/<profile>". Para un llamador que ya
    tiene la carpeta resuelta (console/server.py:PROGRESS, que en tests
    puede ser un sandbox con otra forma) es más seguro que derivar
    profile/root y confiar en que coincidan.

    `exclude`, si se pasa, es un set de IDs de escenario que NO entran al
    historial -- para evaluaciones que ya existían ANTES de que este
    módulo se conectara a la consola (docs/superpowers/specs/
    2026-11-05-perfil-aprendizaje-design.md: "el perfil no se migra con
    datos retroactivos de nada").

    Los casos se ordenan por fecha de modificación del ARCHIVO, no por
    nombre de escenario -- jugar SC-004 antes que SC-002 no puede hacer
    que "el último caso cerrado" sea SC-004 solo porque el nombre
    ordena antes alfabéticamente (hallazgo de la revisión final).
    """
    base = Path(base_dir) if base_dir is not None else (root or ROOT) / "progress" / profile
    cases = []
    if not base.exists():
        return {"profile": profile, "cases": []}

    excluded = set(exclude or ())
    paths = sorted(base.glob("evaluacion-*.md"), key=lambda p: p.stat().st_mtime)
    for ev_path in paths:
        scenario = ev_path.stem.replace("evaluacion-", "")
        if scenario in excluded:
            continue
        text = ev_path.read_text(encoding="utf-8")

        # Si el evaluador dejó un JSON, se prefiere: es estructurado.
        json_path = base / f"evaluacion-{scenario}.json"
        if json_path.exists():
            evaluation = json.loads(json_path.read_text(encoding="utf-8"))
        else:
            evaluation = parse_evaluation(text)

        report_path = base / f"informe-{scenario}.md"
        report = (report_path.read_text(encoding="utf-8")
                  if report_path.exists() else "")

        sc_path = base / f"selfcheck-{scenario}.json"
        selfcheck = (json.loads(sc_path.read_text(encoding="utf-8"))
                     if sc_path.exists() else None)

        se_path = base / f"session-{scenario}.json"
        session = (json.loads(se_path.read_text(encoding="utf-8"))
                   if se_path.exists() else {"queries": []})

        cases.append({
            "scenario": scenario,
            "evaluation": evaluation,
            "coverage": evidenced_coverage(None, report, evaluation),
            "selfcheck_gap": selfcheck_gap(selfcheck, evaluation),
            "fluency": query_fluency(session),
            "hints_used": session.get("hints_used", 0),
        })

    return {"profile": profile, "cases": cases}


# ── Huecos ─────────────────────────────────────────────────────────────

def gaps(history, weak_threshold=0.6, streak=2):
    """
    Huecos recurrentes (§14, métrica 3).

    Una dimensión es hueco si quedó por debajo del umbral en los últimos
    `streak` casos. Dos casos seguidos, no uno: un mal caso es ruido, dos
    es un patrón.

    `weak_threshold` es fracción del peso: 0.6 significa "sacó menos del
    60% de los puntos posibles de esa dimensión".
    """
    cases = history.get("cases", [])
    if not cases:
        return {"weak": [], "streaks": {}, "enough_data": False}

    recent = cases[-streak:]
    streaks, weak = {}, []

    for dim_id, name, weight in DIMENSIONS.values():
        fractions = []
        for case in recent:
            got = case["evaluation"].get("scores", {}).get(dim_id)
            if got:
                score, w = got
                fractions.append(score / w if w else 0)
        if not fractions:
            continue
        streaks[dim_id] = {
            "name": name,
            "weight": weight,
            "fractions": [round(f, 2) for f in fractions],
            "avg": round(sum(fractions) / len(fractions), 2),
            "cases": len(fractions),
        }
        # Hueco: por debajo del umbral en TODOS los casos recientes, Y con
        # al menos `streak` casos. La primera versión usaba
        # `min(streak, len(cases))`, así que con un solo caso cerrado
        # marcaba cinco dimensiones como "hueco" y a la vez avisaba que
        # hacían falta dos casos — se contradecía en la misma pantalla.
        # Un mal caso es ruido; el spec habla de "huecos RECURRENTES".
        if len(fractions) >= streak and all(
                f < weak_threshold for f in fractions):
            weak.append({
                "dimension": dim_id,
                "name": name,
                "weight": weight,
                "avg": round(sum(fractions) / len(fractions), 2),
                "cases": len(fractions),
            })

    # El peso importa: fallar en "alcance real" (20%) duele más que en
    # "documentación" (5%).
    weak.sort(key=lambda d: (-d["weight"], d["avg"]))

    return {"weak": weak, "streaks": streaks,
            "enough_data": len(cases) >= streak}


def recurring_notes(history):
    """
    Huecos expresados como el spec los enuncia: "tres casos seguidos sin
    revisar procesos padre".

    Se derivan de patrones en la sesión, no de la rúbrica: son señales de
    comportamiento, no de nota.
    """
    cases = history.get("cases", [])
    notes = []

    # Nunca pivoteó por su cuenta
    no_pivot = [c for c in cases if not c["fluency"]["pivots_unaided"]]
    if len(no_pivot) >= 2 and len(no_pivot) == len(cases):
        notes.append(
            f"{len(no_pivot)} casos seguidos sin usar `join` ni `bin` por tu "
            f"cuenta. El alcance real de un L2 se descubre correlacionando; "
            f"sin pivotear, siempre vas a quedarte con el host de la alerta."
        )

    # Técnicas MITRE sin respaldo, repetidas
    unsupported = sum(len(c["coverage"]["unsupported"]) for c in cases)
    if unsupported >= 1:
        notes.append(
            f"{unsupported} técnica(s) MITRE etiquetadas sin evidencia que "
            f"las sostenga. Esto RESTA (§13.2): un T1003.001 sin el evento "
            f"de acceso a LSASS es una inferencia disfrazada de dato."
        )

    # Sobre-confianza sostenida
    over = [c["selfcheck_gap"]["overconfidence"] for c in cases
            if c.get("selfcheck_gap")
            and c["selfcheck_gap"].get("overconfidence") is not None]
    if over and all(o > 25 for o in over) and len(over) >= 1:
        notes.append(
            f"Brecha de auto-evaluación de {max(over)} puntos. Marcar 'sí' "
            f"en lo que no hiciste es peor que no haberlo hecho: no vas a "
            f"volver a revisarlo."
        )

    # Errores de sintaxis sostenidos
    err_rate = [c["fluency"]["errors"] / max(1, c["fluency"]["queries"])
                for c in cases]
    if err_rate and all(r > 0.2 for r in err_rate):
        notes.append(
            f"Más del 20% de tus queries tienen error de sintaxis. "
            f"`python bridge.py --stuck` te dice qué operador practicar."
        )

    return notes


# ── Sesgo de generación ────────────────────────────────────────────────

def bias_next_scenario(history):
    """
    Qué escenario conviene que venga después (§14).

    "Si fallás sistemáticamente en identity, te van a llover escenarios de
    identity." Esto devuelve la recomendación; el generador de escenarios la
    consume cuando exista (SC-002+).

    Deliberadamente NO sugiere un escenario más fácil. El spec no dice
    "bajale la dificultad": dice sesgar hacia el hueco. Bajar dificultad
    ante un hueco lo deja intacto.
    """
    g = gaps(history)
    if not g["weak"]:
        return {"focus": None, "reason": (
            "Sin huecos sostenidos todavía."
            if g["enough_data"]
            else "Hacen falta al menos 2 casos cerrados para detectar un "
                 "patrón. Un mal caso es ruido."),
            "dimensions": []}

    focus_votes = {}
    for weak in g["weak"]:
        for focus in DIMENSION_TO_FOCUS.get(weak["dimension"], []):
            focus_votes[focus] = focus_votes.get(focus, 0) + weak["weight"]

    top = max(focus_votes.items(), key=lambda kv: kv[1])[0] if focus_votes else None
    names = ", ".join(w["name"].lower() for w in g["weak"][:3])

    return {
        "focus": top,
        "dimensions": [w["dimension"] for w in g["weak"]],
        "reason": (
            f"Tus huecos sostenidos: {names}. "
            + (f"Los próximos escenarios se sesgan a **{top}**, que es donde "
               f"esas dimensiones se entrenan."
               if top else
               "Estas dimensiones no se arreglan con otro dominio: se "
               "arreglan escribiendo mejor el informe.")
        ),
    }


def scaffold_now(history, config_scaffold="auto", tool_track="T1"):
    """
    Descenso automático de andamiaje (§9.3 + Fase 8).

    La regla de §9.3: el andamiaje "baja automáticamente con el progreso, y
    se puede forzar a mano". El forzado gana siempre.

    El descenso no premia la nota total: premia la **soltura con la
    herramienta**. Alguien puede sacar 90 con andamiaje S3 y seguir sin
    saber escribir una query. Lo que baja el andamiaje es haber pivoteado
    sin ayuda.
    """
    if config_scaffold != "auto":
        return config_scaffold, f"forzado en lab.config.yaml ({config_scaffold})"

    base = {"T0": "S3", "T1": "S2", "T2": "S1"}.get(tool_track, "S3")
    cases = history.get("cases", [])
    if not cases:
        return base, f"derivado de tool_track {tool_track} (sin casos aún)"

    pivoted = [c for c in cases if c["fluency"]["pivots_unaided"]]
    clean = [c for c in cases
             if c["fluency"]["queries"] >= 5
             and c["fluency"]["errors"] / max(1, c["fluency"]["queries"]) <= 0.1]

    order = ["S3", "S2", "S1", "S0"]
    level = order.index(base)
    reasons = [f"base {base} por tool_track {tool_track}"]

    # Pivoteó sin ayuda en los últimos dos casos: bajá un nivel.
    #
    # Esto es la condición NECESARIA. Escribir 10 `where` sin un typo no es
    # soltura, es repetir lo que ya sabés: la limpieza sola no baja el
    # andamiaje, porque le quitaría la ayuda a alguien que nunca correlacionó
    # dos fuentes. El umbral de L2 es pivotear.
    pivot_streak = len(pivoted) >= 2 and all(c in pivoted for c in cases[-2:])
    if pivot_streak:
        level = min(level + 1, len(order) - 1)
        reasons.append("pivoteaste sin ayuda en los últimos 2 casos (−1)")

        # Y solo entonces la limpieza suma otro nivel.
        if len(clean) >= 2 and all(c in clean for c in cases[-2:]):
            level = min(level + 1, len(order) - 1)
            reasons.append("menos del 10% de errores de sintaxis en 2 casos (−1)")

    return order[level], "; ".join(reasons)


def dimension_snapshot(history):
    """
    Las 8 barras por dimensión para la sección "Progreso" de Opciones
    (docs/superpowers/specs/2026-11-05-perfil-aprendizaje-design.md §6).

    Por cada dimensión: el % del ÚLTIMO caso que la tenga puntuada, y la
    tendencia contra el PROMEDIO de los casos anteriores que la tengan
    puntuada (None si nunca se puntuó, o si no hay ningún caso previo --
    nunca se inventa un promedio con los datos que faltan). Comparar
    contra el promedio y no solo contra el caso inmediato anterior evita
    que un pico aislado (bueno o malo) se lea como tendencia (hallazgo
    Minor 5b de la revisión final del plan de perfil de aprendizaje).
    """
    cases = history.get("cases", [])
    bars = []
    for dim_id, name, weight in DIMENSIONS.values():
        scored = [c["evaluation"]["scores"][dim_id] for c in cases
                  if dim_id in c["evaluation"].get("scores", {})]
        if not scored:
            bars.append({"dimension": dim_id, "name": name, "weight": weight,
                         "pct": None, "trend": None})
            continue
        score, w = scored[-1]
        pct = round(score / w * 100) if w else 0
        trend = None
        if len(scored) >= 2:
            prev_pcts = [(s / pw * 100) if pw else 0 for s, pw in scored[:-1]]
            avg_prev_pct = sum(prev_pcts) / len(prev_pcts)
            trend = ("up" if pct > avg_prev_pct
                      else ("down" if pct < avg_prev_pct else "flat"))
        bars.append({"dimension": dim_id, "name": name, "weight": weight,
                     "pct": pct, "trend": trend})
    return bars


def summary(history):
    """Lo que se le muestra al analista: señales, no un puntaje."""
    cases = history.get("cases", [])
    g = gaps(history)
    return {
        "cases_closed": len(cases),
        "last_total": cases[-1]["evaluation"].get("total") if cases else None,
        "trend": [c["evaluation"].get("total") for c in cases],
        "weak": g["weak"],
        "notes": recurring_notes(history),
        "bias": bias_next_scenario(history),
        "coverage": {
            "evidenced": sorted({t for c in cases
                                 for t in c["coverage"]["evidenced"]}),
            "unsupported": sorted({t for c in cases
                                   for t in c["coverage"]["unsupported"]}),
        },
    }
