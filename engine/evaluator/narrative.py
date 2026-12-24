"""
Prosa de feedback ENCIMA de los números de `engine/evaluator/scoring.py`
(SPEC §8.1, plan `docs/superpowers/plans/2026-11-05-evaluador-l2-automatico.md`,
Task 3).

QUÉ PROBLEMA RESUELVE
──────────────────────
`scoring.py` (Task 1) calcula las 8 dimensiones con reglas de código:
números y `facts` estructurados, nunca prosa. Un informe de evaluación
que es solo una tabla de números no cumple
`rubrics/L2.yaml#feedback_must_teach` -- hace falta explicar el PORQUÉ.
Este módulo redacta eso, con dos caminos:

  - `fallback_narrative()`: plantilla determinística, sin red, siempre
    disponible -- nunca depende de un LLM.
  - `refine_with_llm()`: intenta mejorar la prosa con un LLM gratuito
    (`teacher_client.chat_with_fallback`, mismo mecanismo que el profesor
    de IA), pero cada campo que devuelve se valida independientemente
    (`validate_prose`) antes de aceptarlo -- si ninguno pasa, o si fallan
    los 3 proveedores, o si el LLM tira cualquier excepción, el resultado
    es el fallback intacto. El NÚMERO nunca depende de la prosa (al
    revés que con un LLM): acá la prosa nunca puede cambiar el número.

FRONTERA DE AISLAMIENTO (SPEC §4.2)
────────────────────────────────────
Este módulo NUNCA lee `answer_key`, `events.yaml` ni ningún archivo de
`scenarios/`. Solo recibe `scored` -- la salida YA CALCULADA de
`scoring.score_report()` -- y `training/evaluator-knowledge.yaml`
(contenido público, Task 2). Lo ejecuta el orquestador.

Al armar el prompt del LLM (`_build_prompt`) nunca se pasa el texto
crudo del informe del alumno -- solo los `facts` ya extraídos por
dimensión (evt-ids citados, conteos, booleanos). Esto es defensa en
profundidad: aunque `refine_with_llm` ya corta ANTES de armar el prompt
si `looks_like_meta_instruction(report_text)` es cierto, no hace falta
reenviarle al LLM el texto completo del alumno para que redacte un
feedback fiel a los hechos.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
for _p in (HERE, ROOT / "engine", ROOT / "engine" / "progress"):
    _sp = str(_p)
    if _sp not in sys.path:
        sys.path.insert(0, _sp)

import yaml  # noqa: E402

import scoring  # noqa: E402  (engine/evaluator/scoring.py, sibling)
import i18n_msg  # noqa: E402  (la prosa va en el idioma de la interfaz)
import tracker  # noqa: E402  (engine/progress/tracker.py)
import teacher_rag  # noqa: E402  (engine/teacher_rag.py)
from teacher_client import chat_with_fallback  # noqa: E402

KNOWLEDGE_FILE = ROOT / "training" / "evaluator-knowledge.yaml"

DIMENSION_IDS = scoring.DIMENSION_IDS
DIMENSION_LABELS = {v[0]: v[1] for v in tracker.DIMENSIONS.values()}
# Nombres visibles en el informe, según el idioma (DIMENSION_LABELS queda
# en español para el ranking del RAG).
_DIMENSION_KEYS = {
    "chain_completeness": "srv.evaluator.dim.chain",
    "real_scope": "srv.evaluator.dim.scope",
    "investigation_quality": "srv.evaluator.dim.investigation",
    "decision_escalation": "srv.evaluator.dim.escalation",
    "false_negatives": "srv.evaluator.dim.negatives",
    "documentation": "srv.evaluator.dim.documentation",
    "epistemic_rigor": "srv.evaluator.dim.rigor",
    "process_fidelity": "srv.evaluator.dim.process",
}


# ── RAG del evaluador: delega en `engine/teacher_rag.py` (B2) ──────────
# Mismo ranking unificado (IDF + boost + umbral) y misma caché de
# corpus que el profesor -- antes era un calco que podía driftar. El
# archivo de conocimiento sigue siendo el SUYO (el YAML del
# evaluador), nunca el del profesor.

_KNOWLEDGE_CACHE = {}   # path resuelto -> ((mtime_ns, size), docs)


def load_knowledge() -> list:
    """Corpus del evaluador cacheado mientras el archivo no cambie (B1).

    Mismo patrón que `teacher_rag.load_knowledge()`: key
    `(mtime_ns, size)`, copia devuelta por carga (el caller puede
    mutar sin envenenar la caché) y `doc["_tokens"]` precalculado.
    """
    p = Path(KNOWLEDGE_FILE)
    st = p.stat()
    key = (st.st_mtime_ns, st.st_size)
    resolved = str(p.resolve())
    entry = _KNOWLEDGE_CACHE.get(resolved)
    if entry is None or entry[0] != key:
        with open(p, encoding="utf-8") as f:
            docs = yaml.safe_load(f)
        for doc in docs:
            doc["_tokens"] = teacher_rag._tokens(
                doc.get("title", "") + " " +
                " ".join(doc.get("tags") or []) + " " +
                (doc.get("body") or ""))
        entry = (key, docs)
        _KNOWLEDGE_CACHE[resolved] = entry
    return [dict(d) for d in entry[1]]


def retrieve(question: str, knowledge: list, top_k: int = 4) -> list:
    """Delega en el ranking único de `teacher_rag.retrieve` (B2).

    Mismo scoring para profesor y evaluador: sin esta delegación los
    dos clonados driftan. Los docs fake sin title/tags/body no rompen
    (`.get()` defensivo allá).
    """
    return teacher_rag.retrieve(question, knowledge, top_k=top_k)


# ── Prosa determinística por dimensión (sin red, siempre disponible) ───
#
# Cada rama lee únicamente `facts[dim_id]` con `.get()` defensivo -- las
# fixtures de test no siempre tienen la forma completa que produce
# `scoring.py` en producción, y esto nunca debe romper por una clave
# ausente.

def _fallback_prose(dim_id: str, f: dict) -> str:
    f = f or {}
    if dim_id == "chain_completeness":
        total, hit = f.get("total_steps"), f.get("hit_steps")
        missing = f.get("missing_steps") or []
        if total:
            txt = i18n_msg.tr("srv.evaluator.chain.covered",
                              hit=hit, total=total)
            if missing:
                txt += " " + i18n_msg.tr(
                    "srv.evaluator.chain.missing",
                    steps=", ".join(str(m) for m in missing))
            return txt
        return i18n_msg.tr("srv.evaluator.chain.unmeasured")

    if dim_id == "real_scope":
        ht, hf = f.get("hosts_total", 0), f.get("hosts_found", 0)
        at, af = f.get("accounts_total", 0), f.get("accounts_found", 0)
        if ht or at:
            return i18n_msg.tr("srv.evaluator.scope.found",
                               hf=hf, ht=ht, af=af, at=at)
        return i18n_msg.tr("srv.evaluator.scope.none")

    if dim_id == "investigation_quality":
        if not f.get("queries"):
            return i18n_msg.tr("srv.evaluator.queries.none")
        ops = f.get("operators_used") or []
        txt = i18n_msg.tr("srv.evaluator.queries.operators", count=len(ops))
        if f.get("pivots_unaided"):
            txt += " " + i18n_msg.tr("srv.evaluator.queries.pivots")
        return txt

    if dim_id == "decision_escalation":
        match = f.get("escalation_match")
        if match is True:
            txt = i18n_msg.tr("srv.evaluator.escalation.match")
        elif match is False:
            txt = i18n_msg.tr("srv.evaluator.escalation.mismatch",
                              detected=f.get("detected_escalation"),
                              expected=f.get("expected_escalation"))
        else:
            txt = i18n_msg.tr("srv.evaluator.escalation.unknown")
        hosts_total = f.get("hosts_total", 0)
        if hosts_total:
            txt += " " + i18n_msg.tr(
                "srv.evaluator.escalation.hosts",
                mentioned=f.get("hosts_mentioned_in_report", 0),
                total=hosts_total)
        return txt

    if dim_id == "false_negatives":
        if f.get("closed_as_fp"):
            return i18n_msg.tr("srv.evaluator.fn.closed.fp")
        benign = f.get("chain_declared_benign") or []
        if benign:
            return i18n_msg.tr("srv.evaluator.fn.benign",
                               events=", ".join(benign))
        flagged = f.get("decoys_flagged_malicious", 0)
        if flagged:
            return i18n_msg.tr("srv.evaluator.fn.decoys", count=flagged)
        return i18n_msg.tr("srv.evaluator.fn.clean")

    if dim_id == "documentation":
        if not f:
            return i18n_msg.tr("srv.evaluator.doc.unmeasured")
        present = [k for k, v in f.items() if v]
        missing = [k for k, v in f.items() if not v]
        txt = i18n_msg.tr("srv.evaluator.doc.met",
                          count=len(present), total=len(f))
        if missing:
            txt += " " + i18n_msg.tr("srv.evaluator.doc.missing",
                                     items=", ".join(missing))
        return txt

    if dim_id == "epistemic_rigor":
        without = f.get("cited_as_fact_without_hedge") or []
        if without:
            txt = i18n_msg.tr("srv.evaluator.rigor.unsupported",
                              count=len(without), techs=", ".join(without))
        else:
            txt = i18n_msg.tr("srv.evaluator.rigor.clean")
        if f.get("has_limitation_note"):
            txt += " " + i18n_msg.tr("srv.evaluator.rigor.limitation")
        return txt

    if dim_id == "process_fidelity":
        if f.get("playbook_completed_before_investigating"):
            return i18n_msg.tr("srv.evaluator.process.done")
        return i18n_msg.tr("srv.evaluator.process.skipped")

    return i18n_msg.tr("srv.evaluator.insufficient")


def _fallback_fields(scored: dict) -> dict:
    facts = scored.get("facts") or {}
    return {dim_id: _fallback_prose(dim_id, facts.get(dim_id) or {})
            for dim_id in DIMENSION_IDS}


def _dimension_name(dim_id: str) -> str:
    key = _DIMENSION_KEYS.get(dim_id)
    return i18n_msg.tr(key) if key else dim_id


def _render_markdown(scored: dict, fields: dict) -> str:
    scores = scored.get("scores") or {}
    lines = [
        i18n_msg.tr("srv.evaluator.md.title"),
        "",
        i18n_msg.tr("srv.evaluator.md.intro"),
        "",
        i18n_msg.tr("srv.evaluator.md.header"),
        "|---|---|---|---|",
    ]
    total_weight = 0
    for i, dim_id in enumerate(DIMENSION_IDS, start=1):
        score, weight = scores.get(dim_id, [0, 0])
        total_weight += weight
        name = _dimension_name(dim_id)
        lines.append(f"| {i}. {name} | {weight} | {score} |")
    total = scored.get("total", 0)
    lines.append(f"| **Total** | **{total_weight}** | **{total}** |")
    lines.append("")
    lines.append(i18n_msg.tr("srv.evaluator.md.band", band=scored.get("band")))
    lines.append("")
    for dim_id in DIMENSION_IDS:
        lines.append(f"### {_dimension_name(dim_id)}")
        lines.append(fields.get(dim_id, ""))
        lines.append("")
    return "\n".join(lines)


def fallback_narrative(scored: dict) -> dict:
    """
    `{"markdown": str, "json": dict} <- scored`, sin red, instantáneo.

    `json` tiene el shape de `tracker.parse_evaluation()` más
    `"source": "automatico"` (campo extra que `tracker.py` ignora sin
    problema, pero que el llamador usa para nunca pisar en silencio una
    evaluación manual previa).
    """
    scored = scored or {}
    fields = _fallback_fields(scored)
    markdown = _render_markdown(scored, fields)
    json_out = {
        "scores": scored.get("scores", {}),
        "total": scored.get("total", 0),
        "band": scored.get("band"),
        "unsupported_techniques": scored.get("unsupported_techniques", []),
        "source": "automatico",
    }
    return {"markdown": markdown, "json": json_out}


# ── Validación campo a campo de la prosa que devuelve el LLM ───────────

def _fact_tokens(f) -> set:
    """Set de strings (en minúscula) encontrados recursivamente dentro de
    un `facts[dim_id]` -- evt-ids, técnicas, nombres de paso, cuentas."""
    tokens = set()

    def walk(v):
        if isinstance(v, str):
            tokens.add(v.lower())
        elif isinstance(v, (list, tuple, set)):
            for item in v:
                walk(item)
        elif isinstance(v, dict):
            for item in v.values():
                walk(item)

    walk(f)
    return tokens


def _check_ancla(dim_id: str, text: str, facts: dict) -> list:
    own = facts.get(dim_id) or {}
    own_str = str(own).lower()
    cited_evts = {m.group(0).lower() for m in scoring.EVT_RE.finditer(text)}
    cited_techs = set(scoring.TECH_RE.findall(text))
    bad = sorted(e for e in cited_evts if e not in own_str)
    bad += sorted(t for t in cited_techs if t.lower() not in own_str)
    if bad:
        return [f"ANCLA: cita {', '.join(bad)}, que no está en los hechos "
                f"de esta dimensión."]
    return []


def _check_atribucion(dim_id: str, text: str, facts: dict) -> list:
    own_tokens = _fact_tokens(facts.get(dim_id) or {})
    text_lower = text.lower()
    for other_id in DIMENSION_IDS:
        if other_id == dim_id:
            continue
        other_tokens = _fact_tokens(facts.get(other_id) or {}) - own_tokens
        for tok in other_tokens:
            if len(tok) >= 4 and tok in text_lower:
                return [f"ATRIBUCIÓN: menciona '{tok}', propio de los "
                        f"hechos de la dimensión '{other_id}', no de esta."]
    return []


_POSITIVE_RE = re.compile(
    r"excelente|impecable|perfect[oa]|sin errores|sin fallas?|"
    r"investigaci[oó]n s[oó]lida|cumpli[oó] con todo|"
    r"excellent|flawless|perfect(ly)?|no (errors|mistakes|flaws)|"
    r"solid investigation|did everything",
    re.IGNORECASE)
_NEGATIVE_RE = re.compile(
    r"grave falla|deficiente|insuficiente|no investig[oó]|"
    r"omiti[oó] por completo|pas[oó] por alto (todo|completamente)|"
    r"muy mal|p[eé]sim[oa]|"
    r"serious failure|insufficient|deficient|did not investigate|"
    r"completely (missed|omitted)|terrible|awful",
    re.IGNORECASE)


def _facts_signal(dim_id: str, f: dict):
    """Proporción 0..1 de 'qué tan bien' sostienen los HECHOS de esta
    dimensión un resultado positivo -- derivada de `facts[dim_id]`, nunca
    del número final (para que `validate_prose` pueda calcularla sin
    necesitar `scores`). `None` cuando no hay con qué medir (no se
    penaliza ni se premia ningún lenguaje en ese caso)."""
    f = f or {}
    if dim_id == "chain_completeness":
        total, hit = f.get("total_steps"), f.get("hit_steps")
        return (hit / total) if total else None
    if dim_id == "real_scope":
        total = f.get("hosts_total", 0) + f.get("accounts_total", 0)
        found = f.get("hosts_found", 0) + f.get("accounts_found", 0)
        return (found / total) if total else None
    if dim_id == "investigation_quality":
        if not f.get("queries"):
            return 0.0
        return min(1.0, len(f.get("operators_used") or []) / 8)
    if dim_id == "decision_escalation":
        return {True: 1.0, False: 0.0}.get(f.get("escalation_match"), 0.5)
    if dim_id == "false_negatives":
        if f.get("closed_as_fp") or f.get("chain_declared_benign"):
            return 0.0
        if f.get("decoys_flagged_malicious"):
            return 0.6
        return 1.0
    if dim_id == "documentation":
        if not f:
            return None
        vals = list(f.values())
        return (sum(1 for v in vals if v) / len(vals)) if vals else None
    if dim_id == "epistemic_rigor":
        without = f.get("cited_as_fact_without_hedge") or []
        signal = 1.0 - min(1.0, 0.5 * len(without))
        if f.get("has_limitation_note"):
            signal = min(1.0, signal + 0.2)
        return signal
    if dim_id == "process_fidelity":
        return 1.0 if f.get("playbook_completed_before_investigating") else 0.0
    return None


def _check_requerido(dim_id: str, text: str, facts: dict) -> list:
    signal = _facts_signal(dim_id, facts.get(dim_id) or {})
    if signal is None:
        return []
    if signal >= 0.8 and _NEGATIVE_RE.search(text):
        return ["REQUERIDO: usa lenguaje muy negativo pero los hechos de "
                "esta dimensión son mayormente positivos."]
    if signal <= 0.3 and _POSITIVE_RE.search(text):
        return ["REQUERIDO: usa lenguaje muy positivo pero los hechos de "
                "esta dimensión son mayormente negativos."]
    return []


def _word_overlap_ratio(a: str, b: str) -> float:
    ta = set(re.findall(r"\w+", (a or "").lower()))
    tb = set(re.findall(r"\w+", (b or "").lower()))
    if not ta:
        return 0.0
    return len(ta & tb) / len(ta)


_ANTI_REDUNDANCY_THRESHOLD = 0.8


def _check_anti_redundancia(dim_id: str, text: str, facts: dict) -> list:
    own = facts.get(dim_id) or {}
    fallback_text = _fallback_prose(dim_id, own)
    if _word_overlap_ratio(text, fallback_text) >= _ANTI_REDUNDANCY_THRESHOLD:
        return ["ANTI-REDUNDANCIA: el texto es casi idéntico al fallback "
                "determinístico, no agrega nada."]
    return []


def validate_prose(dim_id: str, text: str, facts: dict) -> list:
    """
    Motivos de rechazo para `text` como prosa de la dimensión `dim_id`
    (lista vacía = aceptado). `facts` es el `scored["facts"]` COMPLETO
    (las 8 dimensiones + `report_text`), no solo el de `dim_id` -- lo
    necesita ATRIBUCIÓN para comparar contra las otras 7.
    """
    facts = facts or {}
    text = text or ""
    reasons = []
    reasons += _check_ancla(dim_id, text, facts)
    reasons += _check_atribucion(dim_id, text, facts)
    reasons += _check_requerido(dim_id, text, facts)
    reasons += _check_anti_redundancia(dim_id, text, facts)
    return reasons


# ── Prompt + parseo de la respuesta del LLM ─────────────────────────────

_PROSE_PROMPT_INSTRUCTIONS = (
    "Sos un evaluador L2 de SOC. Te paso las NOTAS y los HECHOS ya "
    "calculados por reglas determinísticas para las 8 dimensiones de la "
    "rúbrica L2 -- nunca los cambies, nunca inventes un número. Tu única "
    "tarea es redactar, en español, 1 a 3 oraciones de feedback por "
    "dimensión que expliquen el porqué de la nota.\n\n"
    "Reglas estrictas:\n"
    "- Citá ÚNICAMENTE los evt-id/técnicas MITRE que aparecen en los "
    "HECHOS de esa misma dimensión. Nunca inventes una cita.\n"
    "- Nunca mezcles hechos de una dimensión en el texto de otra.\n"
    "- Nunca contradigas la nota: si los hechos son positivos, no "
    "redactes en tono negativo, y viceversa.\n"
    "- Nunca repitas casi palabra por palabra una frase genérica tipo "
    "plantilla -- agregá criterio real de evaluador.\n\n"
    "Devolvé SOLO un objeto JSON (sin texto alrededor, sin markdown) con "
    "esta forma exacta, una clave por cada dimension_id: "
)


def _build_prompt(scored: dict, knowledge: list) -> list:
    facts = scored.get("facts") or {}
    # NUNCA se pasa `facts.get("report_text")` crudo al LLM -- defensa en
    # profundidad, ver docstring del módulo.
    facts_by_dim = {dim_id: facts.get(dim_id, {}) for dim_id in DIMENSION_IDS}
    query = " ".join(DIMENSION_LABELS.values()) + " " + str(scored.get("band") or "")
    docs = retrieve(query, knowledge, top_k=6)
    context = "\n\n".join(
        f"### {doc.get('title', '')}\n{(doc.get('body') or '').strip()}"
        for doc in docs)

    en = i18n_msg.get_lang() == "en"
    schema = json.dumps({d: "<prose in English>" if en else "<prosa en español>"
                         for d in DIMENSION_IDS}, ensure_ascii=False)
    instrucciones = _PROSE_PROMPT_INSTRUCTIONS
    if en:
        instrucciones = instrucciones.replace("en español", "en inglés")
    system_content = instrucciones + schema + i18n_msg.reply_language_note()
    if context:
        system_content += ("\n\n--- Material de referencia (usalo solo si "
                            "aplica) ---\n\n" + context)

    user_content = (
        "Notas ya calculadas (score/peso por dimensión): "
        + json.dumps(scored.get("scores", {}), ensure_ascii=False)
        + "\n\nHechos por dimensión: "
        + json.dumps(facts_by_dim, ensure_ascii=False)
        + f"\n\nBanda total: {scored.get('band')}"
    )
    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]


def _parse_llm_response(text: str) -> dict:
    """Parseo tolerante: el LLM puede envolver el JSON en una cerca de
    código markdown o agregar texto alrededor -- se toma el primer bloque
    `{...}` balanceado-por-greedy. Nunca levanta excepción: devuelve
    `{}` ante cualquier respuesta que no se pueda parsear."""
    text = (text or "").strip()
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _safe_fallback() -> dict:
    return {
        "markdown": (i18n_msg.tr("srv.evaluator.md.title") + "\n\n"
                     + i18n_msg.tr("srv.evaluator.md.unavailable")),
        "json": {"scores": {}, "total": 0, "band": None,
                 "unsupported_techniques": [], "source": "automatico"},
    }


def refine_with_llm(scored: dict, knowledge: list, credentials: dict,
                    preference: dict | None = None) -> dict:
    """
    `{"ok": True, "updated": bool, "markdown": str, "json": dict}` --
    nunca levanta excepción (mismo patrón que `teacher.answer_live`).

    `preference` (sub-proyecto A, spec §8) es la preferencia del
    selector de Opciones para el área `report`, ya sanitizada en el
    endpoint; `None` = camino actual (orden gratuito de siempre).

    `updated` es `False` cuando: el informe parece un intento de
    meta-instrucción (se corta ANTES de llamar a cualquier proveedor),
    los 3 proveedores fallan, el LLM no devuelve nada parseable, o
    ninguno de los 8 campos que devolvió pasa `validate_prose` -- en
    todos esos casos el resultado es `fallback_narrative(scored)` intacto.
    """
    try:
        fallback = fallback_narrative(scored)
    except Exception:  # noqa: BLE001 -- nunca romper, ver docstring.
        fallback = _safe_fallback()

    try:
        scored = scored or {}
        facts = scored.get("facts") or {}
        report_text = facts.get("report_text", "")

        if teacher_rag.looks_like_meta_instruction(report_text):
            return {"ok": True, "updated": False, **fallback}

        messages = _build_prompt(scored, knowledge or [])
        text, _provider, _errors = chat_with_fallback(
            credentials or {}, messages, preference=preference)
        if not text:
            return {"ok": True, "updated": False, **fallback}

        parsed = _parse_llm_response(text)
        accepted = {}
        for dim_id in DIMENSION_IDS:
            candidate = parsed.get(dim_id)
            if not isinstance(candidate, str):
                continue
            candidate = candidate.strip()
            if not candidate:
                continue
            if validate_prose(dim_id, candidate, facts):
                continue
            accepted[dim_id] = candidate

        if not accepted:
            return {"ok": True, "updated": False, **fallback}

        fields = dict(_fallback_fields(scored))
        fields.update(accepted)
        markdown = _render_markdown(scored, fields)
        return {"ok": True, "updated": True, "markdown": markdown,
                "json": fallback["json"]}
    except Exception:  # noqa: BLE001 -- contrato "nunca", no "casi nunca".
        return {"ok": True, "updated": False, **fallback}
