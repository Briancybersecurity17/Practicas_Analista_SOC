"""
Reglas determinísticas de las 8 dimensiones de `rubrics/L2.yaml` (SPEC
§8.1, plan `docs/superpowers/plans/2026-11-05-evaluador-l2-automatico.md`,
Task 1).

QUÉ PROBLEMA RESUELVE
──────────────────────
Hasta acá, la única forma de calificar un informe contra `answer-key.yaml`
era un subagente de Claude Code (`agents/evaluator.md`), que exige Claude
Pro/Max. Este módulo calcula la MISMA rúbrica con reglas de código, sin
ningún LLM — así el evaluador puede correr también sobre un proveedor
gratuito (Task 2) o en CI. `narrative.py` (Task 3) redacta prosa ENCIMA de
estos números; nunca al revés, y nunca el número depende de la prosa.

FRONTERA DE AISLAMIENTO (SPEC §4.2)
────────────────────────────────────
Este módulo SÍ lee `answer_key` — por eso lo ejecuta un subagente con la
clave real, nunca el orquestador. El módulo en sí es agnóstico al
escenario: no tiene ningún literal de SC-001 ni de ningún otro escenario.
Acepta el `answer_key` normalizado de dos formas, porque las dos existen
en el repo:

  - La forma real de `scenarios/*/answer-key.yaml` (`agents/evaluator.md`):
    `scope.hosts_compromised`/`accounts_compromised`, `attck_coverage`
    como lista de `{id, evidence}`, `attck_not_evidenced` como lista de
    `{id, why}`, `decoys` como lista de `{what, count, why_benign, lesson}` (opcionales: `report_terms`, `events`),
    `expected_decisions.escalation.should_escalate`.
  - Una forma simplificada (`scope.hosts`/`accounts`, listas de strings)
    que usan los tests con fixtures inventadas — la interfaz tiene que
    funcionar igual para cualquiera de las dos, nunca asumir una sola.

Las 8 dimensiones devueltas usan los IDs de `engine/progress/tracker.py:
DIMENSIONS` — mismo vocabulario en todo el proyecto.
"""

import copy
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "engine", ROOT / "engine" / "progress"):
    _sp = str(_p)
    if _sp not in sys.path:
        sys.path.insert(0, _sp)

import ticket    # noqa: E402  (engine/ticket.py)
import tracker   # noqa: E402  (engine/progress/tracker.py)

DIMENSION_IDS = (
    "chain_completeness", "real_scope", "investigation_quality",
    "decision_escalation", "false_negatives", "documentation",
    "epistemic_rigor", "process_fidelity",
)

EVT_RE = re.compile(r"evt-[\w*]+", re.IGNORECASE)
TECH_RE = re.compile(r"T\d{4}(?:\.\d{3})?")

# Fracciones con nombre (Minor del code review de Task 1 -- los literales
# 0.6/0.7/0.3/0.2 eran ilegibles sin seguir el flujo hasta el comentario).
ESCALATION_DECISION_WEIGHT_FRACTION = 0.6  # el resto es el proxy de contención
UNAIDED_PIVOT_SCORE_FLOOR_FRACTION = 0.7   # piso si usó join/bin/dcount sin ayuda
DECOY_FALSE_POSITIVE_MAX_PENALTY_FRACTION = 0.3  # señuelo marcado malicioso
EPISTEMIC_LIMITATION_NOTE_BONUS_FRACTION = 0.2   # reconocer el gap, no ocultarlo


# El informe puede venir en castellano o en inglés: cada lista de frases
# cubre los dos idiomas, para que el mismo informe puntúe igual.
ESCALATION_RE = (
    r"(?:escal\w*\s+a\s+ir|escalat\w*\s+(?:this\s+|it\s+)?to\s+(?:the\s+)?"
    r"(?:ir(?:\s+team)?|incident\s+response(?:\s+team)?))"
    r"\??[\s*:-]{0,10}(s[ií]|yes|no)\b")
CLOSED_AS_FP_RE = (
    r"falso positivo|cerrad[oa]\s+como\s+fp\b|verdict\W{0,5}fp\b|"
    r"false[\s-]positive\b|closed\s+(?:(?:it|this|the\s+case)\s+)?as\s+"
    r"(?:an?\s+)?fp\b")
DECLARED_BENIGN_RE = (
    r"benign|descart|no es malicios|falso positivo|"
    r"dismiss|discard|rul(?:ed|ing)\s+(?:it\s+)?out|not\s+malicious|"
    r"false[\s-]positive")
FLAGGED_MALICIOUS_RE = (
    r"malicios|sospechos|confirmad|comprometid|"
    r"malicious|suspicious|confirmed|compromised")
_GAPS = (
    r"\bgaps?\b|\blimitacion|\bno se (investig|confirm|pudo)|\bpendient|"
    r"\blimitation|\bpending\b|"
    r"\bno\s+(?:est[aá]n?|fue(?:ron)?|qued[oó]|ha\s+sido)\s+"
    r"(?:investigad|confirmad|determinad)|"
    r"\bno\s+(?:pude|pudimos|logr\w+|fue\s+posible)\s+"
    r"(?:determinar|confirmar|investigar|verificar)|"
    r"\b(?:could\s*not|couldn['’]t|cannot|can['’]t|unable\s+to)\s+(?:be\s+)?"
    r"(?:determine|confirm|investigate|verif)|"
    r"\b(?:not|didn['’]t)\s+(?:be\s+)?(?:investigat|confirm|determine)")
# Para los datos de un señuelo (`report_terms`, `events`): acusación
# explícita en la misma oración, y nada que la desmienta.
ACCUSED_RE = (
    r"malicios|sospechos|comprometid|malicious|suspicious|compromised")
CLEARED_RE = (
    DECLARED_BENIGN_RE +
    r"|\b(?:leg[ií]tim|legitimate|authori[sz]ed|autorizad)|"
    r"\bclean\b|\blimpi|unrelated|sin relaci|unaffected|"
    r"(?:\bno\b|\bnot\b|n['’]t\b)[^,]{0,25}(?:" + ACCUSED_RE + r")")
# "no autorizado" no exonera: se quita antes de buscar CLEARED_RE, porque su
# "no ... malicioso" tomaría esa negación como un desmentido.
NEGATED_CLEARED_RE = (
    r"(?:\bno\b|\bnot\b|\bnunca\b|\bnever\b|n['’]t\b)"
    r"(?:\s+(?:es|est[aá]|era|estaba|fue|ha|sido|is|was|are|been|be|an?|una?)\b)*"
    r"\s+(?:leg[ií]tim|legitimate|authori[sz]ed|autorizad)\w*")
TIMELINE_RE = r"\btimeline\b|\|\s*(?:hora|time|hour)\s*\|"
HEDGE_RE = (
    r"hip[oó]tesis|no evidenciad|sin respaldo|sin confirmar|"
    r"sin\s+(?:ning[uú]n[ao]?\s+)?(?:evento|evidencia)|"
    r"no\s+(?:hay|existen?)\s+(?:ning[uú]n[ao]?\s+)?(?:evento|evidencia)|"
    r"ning[uú]n[ao]?\s+(?:evento|evidencia)|"
    r"no\s+(?:(?:est[aá]|fue|ha\s+sido)\s+)?confirmad|"
    r"hypothes[ie]s|no\s+(?:supporting\s+)?(?:event|evidence)|not\s+evidenced|"
    r"without\s+(?:(?:an?|any)\s+)?(?:supporting\s+)?(?:event|evidence|support)|"
    r"unsupported|unconfirmed|not\s+confirmed")
LIMITATION_RE = _GAPS + r"|\binferencia\b|\binference\b"


# ── Utilidades genéricas de texto ───────────────────────────────────────

def _cited_events(text):
    """Set de `evt-id` citados en el texto, en minúscula."""
    return {m.group(0).lower() for m in EVT_RE.finditer(text or "")}


def _cited_techniques(text):
    """Set de técnicas MITRE (`T####` o `T####.###`) citadas en el texto."""
    return set(TECH_RE.findall(text or ""))


def _word_in(needle, text):
    """
    Coincidencia de palabra completa, insensible a mayúsculas. Si `needle`
    trae dominio (`ACME\\j.morales`), compara solo contra la parte después
    de la barra — el informe suele nombrar la cuenta sin el dominio.
    Mismo criterio que `training/test_block0_no_sc001.py:word_in`.
    """
    bare = str(needle).split("\\")[-1].strip()
    if not bare:
        return False
    pattern = r"(?<![\w.-])" + re.escape(bare) + r"(?![\w.-])"
    return re.search(pattern, text or "", re.IGNORECASE) is not None


def _as_list(x):
    if x is None:
        return []
    if isinstance(x, list):
        return x
    return [x]


# ── Normalización de `answer_key` (soporta la forma real y la fixture) ──

def _coverage_ids(answer_key):
    out = set()
    for item in _as_list(answer_key.get("attck_coverage")):
        if isinstance(item, dict):
            # Solo `id` -- el esquema real de `attck_coverage` nunca usa
            # una clave `attck` (fix del code review de Task 1: el
            # fallback `item.get("attck")` era código muerto Y violaba
            # ANSWER_KEY_FIELDS en texto plano, mismo espíritu que las
            # trampas #22/#23 de CLAUDE.md).
            tid = item.get("id")
            if tid:
                out.add(tid)
        elif isinstance(item, str):
            out.add(item)
    return out


def _not_evidenced_ids(answer_key):
    out = set()
    for item in _as_list(answer_key.get("attck_not_evidenced")):
        if isinstance(item, dict):
            tid = item.get("id")
            if tid:
                out.add(tid)
        elif isinstance(item, str):
            out.add(item)
    return out


def _scope(answer_key):
    return answer_key.get("scope") or {}


def _scope_hosts(answer_key):
    scope = _scope(answer_key)
    vals = scope.get("hosts_compromised")
    if vals is None:
        vals = scope.get("hosts")
    return [str(h) for h in _as_list(vals)]


def _scope_accounts(answer_key):
    scope = _scope(answer_key)
    vals = scope.get("accounts_compromised")
    if vals is None:
        vals = scope.get("accounts")
    return [str(a) for a in _as_list(vals)]


def _chain(answer_key):
    return _as_list(answer_key.get("chain"))


def _decoys(answer_key):
    return _as_list(answer_key.get("decoys"))


def _expected_escalation(answer_key):
    decisions = answer_key.get("expected_decisions") or {}
    esc = decisions.get("escalation")
    if isinstance(esc, dict):
        return bool(esc.get("should_escalate"))
    return bool(esc)


def _verdict_is_true_positive(answer_key):
    v = answer_key.get("verdict")
    if v is None:
        return True  # sin veredicto explícito -> conservador: tratar como TP
    if isinstance(v, str):
        return "true" in v.lower() or v.strip().upper() == "TP"
    return bool(v)


# ── Dimensión 1: completitud de la cadena ───────────────────────────────

def _score_chain_completeness(answer_key, weight, cited_events):
    chain = _chain(answer_key)
    if not chain:
        # Sin cadena en la clave (fixture mínima): no hay con qué medir
        # pasos -- fallback conservador, nunca una excepción.
        return (weight if cited_events else 0), {
            "total_steps": 0, "hit_steps": 0, "missing_steps": [],
        }

    hit, missing = [], []
    for step in chain:
        evidence = {str(e).lower() for e in _as_list(step.get("evidence"))}
        matched = bool(evidence & cited_events)
        if not matched:
            pattern = step.get("evidence_pattern")
            if pattern:
                prefix = str(pattern).lower().rstrip("*")
                matched = any(c.startswith(prefix) for c in cited_events)
        (hit if matched else missing).append(step.get("step"))

    frac = len(hit) / len(chain)
    score = round(weight * frac)
    return score, {
        "total_steps": len(chain), "hit_steps": len(hit),
        "missing_steps": missing,
    }


# ── Dimensión 2: alcance real ────────────────────────────────────────────

def _score_real_scope(answer_key, weight, report_text):
    hosts = _scope_hosts(answer_key)
    accounts = _scope_accounts(answer_key)
    total = len(hosts) + len(accounts)
    if total == 0:
        return weight, {
            "hosts_total": 0, "hosts_found": 0,
            "accounts_total": 0, "accounts_found": 0,
        }

    hosts_found = sum(1 for h in hosts if _word_in(h, report_text))
    accounts_found = sum(1 for a in accounts if _word_in(a, report_text))
    frac = (hosts_found + accounts_found) / total
    score = round(weight * frac)
    return score, {
        "hosts_total": len(hosts), "hosts_found": hosts_found,
        "accounts_total": len(accounts), "accounts_found": accounts_found,
    }


# ── Dimensión 3: calidad de la investigación (reusa tracker.query_fluency) ──

def _score_investigation_quality(weight, session):
    fluency = tracker.query_fluency(session or {})
    if fluency["queries"] == 0:
        return 0, dict(fluency, note="sin queries registradas en la sesión")

    # Progresión de complejidad: cuántos de los 8 operadores reconocidos
    # usó por su cuenta. join/bin/dcount (T2) son el umbral real de L2
    # (mismo criterio que scaffold_now en tracker.py) -- si pivoteó, el
    # piso es 70% del peso aunque no haya usado el resto del vocabulario.
    base_frac = len(fluency["operators_used"]) / 8
    score = weight * min(1.0, base_frac)
    if fluency["pivots_unaided"]:
        score = max(score, weight * UNAIDED_PIVOT_SCORE_FLOOR_FRACTION)
    score = round(min(weight, score))
    return score, fluency


# ── Dimensión 4: decisión y escalado ─────────────────────────────────────

def _detect_escalation_decision(report_text):
    """
    True/False si el informe declara explícitamente si escaló a IR; None
    si no se pudo determinar la decisión del texto (nunca se asume).
    """
    # FRÁGIL A PROPÓSITO, sin resolver todavía (Important #3 del code
    # review de Task 1): la regex depende del formato EXACTO que usa hoy
    # el informe real -- la frase "escal[a/ó/...] a IR" seguida (con hasta
    # 10 caracteres de separador: espacios, "?", ":", "-") de "sí"/"si"/
    # "no" como palabra completa. Si un informe redacta la decisión
    # distinto -- otro verbo, otro orden ("No corresponde escalar"), una
    # tabla en vez de prosa, sin el literal "a IR" -- esto no matchea
    # nada y `detected` cae a `None` (fallback conservador: mitad del
    # peso de escalación en `_score_decision_escalation`), nunca a un
    # error. Si Task 2/3 cambia el formato del informe, correr la
    # calibración contra SC-001 en `test_scoring.py` para confirmar que
    # sigue detectando la decisión real.
    text = report_text or ""
    m = re.search(ESCALATION_RE, text, re.IGNORECASE)
    if m:
        return m.group(1).lower() != "no"
    return None


def _score_decision_escalation(answer_key, weight, report_text):
    expected = _expected_escalation(answer_key)
    detected = _detect_escalation_decision(report_text)

    esc_weight = round(weight * ESCALATION_DECISION_WEIGHT_FRACTION)
    cont_weight = weight - esc_weight

    if detected is None:
        esc_score = esc_weight * 0.5  # no se pudo determinar -> conservador
        match = None
    elif detected == expected:
        esc_score = esc_weight
        match = True
    else:
        esc_score = 0
        match = False

    # Proxy de contención: ¿los hosts del alcance real aparecen mencionados
    # en el informe? (La cobertura fina de "contuvo lo correcto" es prosa;
    # esto es el piso determinístico, narrative.py matiza el resto.)
    hosts = _scope_hosts(answer_key)
    contained = sum(1 for h in hosts if _word_in(h, report_text))
    cont_frac = (contained / len(hosts)) if hosts else 1.0
    cont_score = cont_weight * cont_frac

    score = round(min(weight, esc_score + cont_score))
    return score, {
        "expected_escalation": expected,
        "detected_escalation": detected,
        "escalation_match": match,
        "hosts_total": len(hosts),
        "hosts_mentioned_in_report": contained,
    }


def _decoy_terms_flagged(decoy, text):
    """
    True si el informe acusa un dato propio del señuelo (`report_terms` o
    `events` de la clave): no dependen del idioma, a diferencia de `what`.
    Un término terminado en `*` es un prefijo.
    """
    terms = _as_list(decoy.get("report_terms")) + _as_list(decoy.get("events"))
    if not terms:
        return False
    alternatives = "|".join(
        re.escape(t[:-1]) if t.endswith("*")
        else re.escape(t) + r"(?![\w-]|\.\w)"
        for t in (str(term).lower() for term in terms))
    term_re = r"(?<![\w.-])(?:" + alternatives + r")"
    return any(
        re.search(term_re, part) and re.search(ACCUSED_RE, part)
        and not re.search(CLEARED_RE, re.sub(NEGATED_CLEARED_RE, "", part))
        for part in re.split(r"\n|(?<=[.;!?])\s+", text))


# ── Dimensión 5: falsos negativos (penalización desproporcionada) ───────

def _score_false_negatives(answer_key, weight, report_text):
    text = (report_text or "").lower()
    verdict_tp = _verdict_is_true_positive(answer_key)
    closed_as_fp = bool(re.search(CLOSED_AS_FP_RE, text))

    # Cerrar como FP un caso que en realidad es TP: todo el peso, por
    # diseño (rubrics/L2.yaml#false_negatives, penalty: disproportionate).
    if verdict_tp and closed_as_fp:
        return 0, {
            "closed_as_fp": True, "chain_declared_benign": [],
            "decoys_flagged_malicious": 0,
        }

    cited_events = _cited_events(report_text)
    declared_benign = []
    for step in _chain(answer_key):
        evidence = {str(e).lower() for e in _as_list(step.get("evidence"))}
        for evt in evidence & cited_events:
            idx = text.find(evt)
            if idx == -1:
                continue
            window = text[max(0, idx - 150):idx + 150]
            if re.search(DECLARED_BENIGN_RE, window):
                declared_benign.append(evt)

    flagged = 0
    decoys = _decoys(answer_key)
    for decoy in decoys:
        ident = decoy.get("what") if isinstance(decoy, dict) else str(decoy)
        needle = str(ident or "").lower()
        idx = text.find(needle) if needle else -1
        if idx != -1 and re.search(
                FLAGGED_MALICIOUS_RE, text[max(0, idx - 100):idx + 100]):
            flagged += 1
        elif isinstance(decoy, dict) and _decoy_terms_flagged(decoy, text):
            flagged += 1

    if declared_benign:
        # Falso negativo real: cualquier eslabón de la cadena declarado
        # benigno hunde la dimensión entera (es "el error que mata a un
        # SOC", rubrics/L2.yaml#false_negatives#why_it_matters).
        penalty_fraction = 1.0
    elif flagged and decoys:
        # Marcar un señuelo como malicioso es un falso positivo (menor):
        # resta proporcional, nunca todo el peso.
        penalty_fraction = min(
            DECOY_FALSE_POSITIVE_MAX_PENALTY_FRACTION,
            DECOY_FALSE_POSITIVE_MAX_PENALTY_FRACTION * flagged / len(decoys))
    else:
        penalty_fraction = 0.0

    score = round(weight * (1 - penalty_fraction))
    return score, {
        "closed_as_fp": False,
        "chain_declared_benign": declared_benign,
        "decoys_flagged_malicious": flagged,
    }


# ── Dimensión 6: documentación ───────────────────────────────────────────

def _score_documentation(report_text, weight):
    text = report_text or ""
    signals = {
        "has_timeline": bool(re.search(TIMELINE_RE, text, re.IGNORECASE)),
        "cites_events": bool(_cited_events(text)),
        "has_gaps_or_limitations": bool(re.search(_GAPS, text,
                                                  re.IGNORECASE)),
        "has_structure": len(re.findall(r"^#{1,3}\s", text,
                                         re.MULTILINE)) >= 2,
    }
    hit = sum(1 for v in signals.values() if v)
    score = round(weight * hit / len(signals))
    return score, signals


# ── Dimensión 7: rigor epistémico ────────────────────────────────────────

def _score_epistemic_rigor(answer_key, weight, report_text, cited_techs):
    text = report_text or ""
    coverage = _coverage_ids(answer_key)
    # Cualquier técnica citada que la clave NO sostiene (ni en
    # attck_coverage) es, por definición, inferencia disfrazada de dato si
    # se afirma sin matizar (rubrics/L2.yaml#evidenced_mitre_only).
    not_in_coverage = cited_techs - coverage if coverage else set()

    without_hedge = []
    for tech in not_in_coverage:
        idx = text.find(tech)
        window = text[max(0, idx - 80):idx + 80] if idx != -1 else ""
        if not re.search(HEDGE_RE, window, re.IGNORECASE):
            without_hedge.append(tech)

    has_limitation = bool(re.search(LIMITATION_RE, text, re.IGNORECASE))

    penalty = min(1.0, 0.5 * len(without_hedge))
    score = weight * (1 - penalty)
    if has_limitation:
        score = min(weight,
                     score + weight * EPISTEMIC_LIMITATION_NOTE_BONUS_FRACTION)
    score = round(max(0, min(weight, score)))

    facts = {
        "claimed_techniques": sorted(cited_techs),
        "not_in_coverage": sorted(not_in_coverage),
        "cited_as_fact_without_hedge": sorted(without_hedge),
        "has_limitation_note": has_limitation,
    }
    return score, facts


# ── Dimensión 8: fidelidad de proceso (reusa ticket.py) ──────────────────

def _score_process_fidelity(weight, session):
    completed = ticket.playbook_completed_before_investigating(session or {})
    return (weight if completed else 0), {
        "playbook_completed_before_investigating": completed,
    }


# ── Banda ─────────────────────────────────────────────────────────────

def band_for_total(total, rubric):
    """Aplica `rubric['scoring_bands']` (umbrales de arriba, SPEC §8.1)."""
    bands = (rubric or {}).get("scoring_bands", {}) or {}
    ordered = sorted(bands.values(), key=lambda b: -b.get("min", 0))
    for band in ordered:
        if total >= band.get("min", 0):
            return band.get("label")
    return ordered[-1]["label"] if ordered else None


# ── Entrypoint ────────────────────────────────────────────────────────

def score_report(answer_key, rubric, report_text, session):
    """
    Calcula las 8 dimensiones de la rúbrica L2 contra `answer_key`, sin
    ningún LLM. Ver docstring del módulo para la forma esperada de
    `answer_key` y `rubric`.

    Devuelve:
        {"scores": {dim_id: [score, peso], ...},  # las 8
         "total": int, "band": str,
         "unsupported_techniques": [str, ...],
         "facts": {dim_id: {...}, ...}}

    No muta el `session` que recibe. `process_fidelity` llama a
    `ticket.playbook_completed_before_investigating()`, que internamente
    hace `ensure_ticket(session)` -- un `session.setdefault("ticket", {...})`
    real sobre el dict que le pasen. Si trabajáramos sobre el `session`
    original, quien nos llama (Task 4: el endpoint que carga el `session`
    real desde disco) vería ese `ticket` default escrito en SU dict antes
    de persistirlo -- un side-effect inesperado y no pedido. Por eso
    `score_report` trabaja sobre una copia profunda (Important #2 del
    code review de Task 1).
    """
    answer_key = answer_key or {}
    rubric = rubric or {}
    report_text = report_text or ""
    session = copy.deepcopy(session) if session else {}

    weights = {d.get("id"): d.get("weight", 0)
               for d in rubric.get("dimensions", []) if d.get("id")}
    for dim_id in DIMENSION_IDS:
        weights.setdefault(dim_id, 0)

    cited_events = _cited_events(report_text)
    cited_techs = _cited_techniques(report_text)

    scores, facts = {}, {}

    scores["chain_completeness"], facts["chain_completeness"] = \
        _score_chain_completeness(answer_key, weights["chain_completeness"],
                                   cited_events)

    scores["real_scope"], facts["real_scope"] = \
        _score_real_scope(answer_key, weights["real_scope"], report_text)

    scores["investigation_quality"], facts["investigation_quality"] = \
        _score_investigation_quality(weights["investigation_quality"],
                                      session)

    scores["decision_escalation"], facts["decision_escalation"] = \
        _score_decision_escalation(answer_key, weights["decision_escalation"],
                                    report_text)

    scores["false_negatives"], facts["false_negatives"] = \
        _score_false_negatives(answer_key, weights["false_negatives"],
                                report_text)

    scores["documentation"], facts["documentation"] = \
        _score_documentation(report_text, weights["documentation"])

    scores["epistemic_rigor"], facts["epistemic_rigor"] = \
        _score_epistemic_rigor(answer_key, weights["epistemic_rigor"],
                                report_text, cited_techs)

    scores["process_fidelity"], facts["process_fidelity"] = \
        _score_process_fidelity(weights["process_fidelity"], session)

    result_scores = {dim_id: [scores[dim_id], weights[dim_id]]
                      for dim_id in DIMENSION_IDS}
    total = max(0, min(100, sum(scores[dim_id] for dim_id in DIMENSION_IDS)))
    band = band_for_total(total, rubric)

    return {
        "scores": result_scores,
        "total": total,
        "band": band,
        "unsupported_techniques": facts["epistemic_rigor"]["not_in_coverage"],
        "facts": facts,
    }
