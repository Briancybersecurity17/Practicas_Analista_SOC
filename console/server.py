"""
Servidor de la consola SOC (SPEC §15).

    python console/server.py          → http://127.0.0.1:8099

FRONTERA DE AISLAMIENTO (SPEC §4.2 y §15.3, último punto)
─────────────────────────────────────────────────────────
El requisito de §15.3 es explícito: "Nada de la clave de corrección llega al
frontend. Si está en el DOM, está filtrada."

Por eso la consola NO es una página que embebe el dataset. Los eventos se
quedan de este lado, en el mismo `QueryEngine` que usa `play.py`, y el
navegador solo recibe:

  · el metadato público de `scenario.yaml`
  · las filas que devuelve la query que el analista escribió
  · su propio historial y timeline

`QueryEngine` ya filtra `attck`/`noise`/`chain_step` de toda salida
(§4.2.3). Fuera de una única excepción documentada, este servidor nunca
abre `answer-key.yaml`, y hay un test que lo verifica buscando los campos
de clave en cada respuesta HTTP.

La excepción (evaluador L2 automático, docs/superpowers/specs/
2026-11-05-evaluador-l2-automatico-design.md §5): `_score_current_report`
SÍ abre `answer-key.yaml` del escenario activo, gateado por
`ticket.report_unlocked` en sus dos únicos llamadores
(`api_report_finalize`/`api_report_narrative_refine`). No es una excepción
a la frontera de aislamiento de CLAUDE.md §4.2 -- esa frontera es sobre lo
que YO (el orquestador) leo con mis herramientas, nunca sobre lo que el
código del motor lee en tiempo de ejecución (el mismo principio que ya usa
`QueryEngine` con `events.yaml`/`noise.yaml`). Lo que sale de ahí por HTTP
son números agregados (`scores`/`total`/`band`), nunca un campo de
`ANSWER_KEY_FIELDS`.

Segunda excepción, mismo archivo, mismo gate (Task 6 del plan):
`api_report_export_evaluation` SÍ manda `answer-key.yaml` completo al
navegador -- a propósito, no es un bug. El diseño (docs/superpowers/specs/
2026-11-05-evaluador-l2-automatico-design.md §4/§5) es explícito: la clave
nunca puede mostrarse "fuera de una evaluación ya cerrada", pero DESPUÉS de
cerrada (gate: `evaluacion-<SC>.json` ya existe) entregarla es el mismo
principio que ya usa `api_rule_reference` con `exercises.yaml` y el matiz
de CLAUDE.md §4.2 ("la solución se entrega cuando se pide, no cuando se
carga la pantalla") -- el paquete entero existe para pegarse en el chat
gratis de claude.ai y pedir una evaluación manual, así que sin la clave no
cumple su propósito.

Solo stdlib: sin Flask, sin npm, sin build. Escucha únicamente en loopback.
"""

import base64
import binascii
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import sys
import threading
import time
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engine" / "query"))
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "engine" / "bridge"))
sys.path.insert(0, str(ROOT / "engine" / "sigma"))
sys.path.insert(0, str(ROOT / "engine" / "portfolio"))
sys.path.insert(0, str(ROOT / "engine" / "progress"))
sys.path.insert(0, str(ROOT / "engine" / "evaluator"))
sys.path.insert(0, str(ROOT / "training"))

import yaml  # noqa: E402
import yaml_load  # noqa: E402

import ai_credentials  # noqa: E402
import progress_bundle  # noqa: E402  (console/: exportar/importar el progreso)
import app_update  # noqa: E402  (console/: ¿hay versión nueva? ¿se puede bajar?)
from content_lang import content_path, load_content_yaml  # noqa: E402  (contenido por idioma)
import i18n_msg  # noqa: E402  (engine/: tr() de los mensajes, spec i18n Fase 3)
import learning_profile  # noqa: E402
import teacher_seed  # noqa: E402
import teacher  # noqa: E402
import teacher_memory  # noqa: E402
import teacher_rag  # noqa: E402
import teacher_client  # noqa: E402  (sanitize_ai_pref, sub-proyecto A)
import tracker  # noqa: E402
import current_scenario  # noqa: E402
import blocks as pathway  # noqa: E402
import edr  # noqa: E402
import logmgmt  # noqa: E402
import threat_intel  # noqa: E402
import email_security  # noqa: E402
import newsletter  # noqa: E402
import interview  # noqa: E402  (raíz del repo: el mismo módulo que el CLI)
import interview_levels  # noqa: E402  (training/: pools por nivel)
import interview_ai  # noqa: E402  (engine: capa opcional de IA, spec 2026-12-08)
import ticket  # noqa: E402
import exam  # noqa: E402  (training/: notas de los exámenes de cierre)
import exam_ai  # noqa: E402  (capa opcional de IA, spec 2026-12-19)
import track  # noqa: E402
import sigma_steps  # noqa: E402  (training/: corrección de reglas/decisiones B6)
import playbook  # noqa: E402
import scoring as evaluator_scoring  # noqa: E402  (engine/evaluator/scoring.py)
import narrative as evaluator_narrative  # noqa: E402  (engine/evaluator/narrative.py)
import export as evaluator_export  # noqa: E402  (engine/evaluator/export.py)

from bridge import diagnose  # noqa: E402
from compiler import SigmaError  # noqa: E402
from drill import grade as grade_drill  # noqa: E402
from escalate import grade as grade_escalation  # noqa: E402
from simulations import grade_detail as grade_simulation  # noqa: E402
from simulations import shuffled_options  # noqa: E402
from engine import QueryEngine  # noqa: E402
from errors import QueryError  # noqa: E402
from errors import SchemaError  # noqa: E402
from measure import DEPLOYABLE_FP_LIMIT  # noqa: E402
from measure import compile_to_query_text as compile_rule_text  # noqa: E402
from measure import measure as measure_rule  # noqa: E402
import academy  # noqa: E402  (training/academy.py — ◆ Academia)
import mixed  # noqa: E402  (training/mixed.py — ejercicios mixtos)
from progress_track import Progress as TrainingProgress  # noqa: E402
from publish import publish_case  # noqa: E402

SCENARIOS_DIR = ROOT / "scenarios"


def progress_dir(env):
    """Dónde vive el progreso del analista.

    SOC_PROGRESS_ROOT (mismo override que ya usa close.py) lo redirige a
    otra carpeta — un test, una prueba manual o Termux sin tocar el
    progreso real. Vacía cuenta como no seteada.
    """
    root = env.get("SOC_PROGRESS_ROOT")
    return (Path(root) if root else ROOT / "progress") / "brian"


# Sigue siendo una variable de módulo: las suites la monkeypatchean.
PROGRESS = progress_dir(os.environ)


def portfolio_dir(env):
    """
    Dónde publica el writeup. Con SOC_PROGRESS_ROOT (sandbox, test,
    prueba manual) va adentro de ese mismo root: un server de prueba no
    escribe en el portfolio real. Sin la variable, None = el default de
    publish_case (portfolio/<perfil>/).
    """
    root = env.get("SOC_PROGRESS_ROOT")
    return Path(root) / "portfolio" / "brian" if root else None


# Variable de módulo por la misma razón que PROGRESS.
PORTFOLIO_DIR = portfolio_dir(os.environ)

# Campos de la clave de corrección. Nunca deben salir por HTTP.
ANSWER_KEY_FIELDS = ("attck", "noise", "chain_step")

DEFAULT_HOST, DEFAULT_PORT = "127.0.0.1", 8099


def parse_args(argv):
    """Flags del arranque -> (host, port, warning).

    `warning` es None en loopback; si no, el aviso de que la consola no
    tiene login y cualquiera de la red puede entrar (--host 0.0.0.0).
    """
    import argparse
    ap = argparse.ArgumentParser(
        prog="server.py", description="Consola SOC (servidor local).")
    ap.add_argument("--host", default=DEFAULT_HOST,
                    help="interfaz donde escuchar (default %(default)s; "
                         "0.0.0.0 expone la consola a tu red, sin login)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help="puerto (default %(default)s)")
    args = ap.parse_args(argv)
    warning = None
    if args.host != "127.0.0.1":
        warning = (f"  ⚠  Escuchando en {args.host}: sin login, "
                   f"cualquiera de tu red puede entrar.")
    return args.host, args.port, warning


def jsonable(obj):
    """
    PyYAML convierte los timestamps ISO de los .yaml en objetos datetime,
    y json.dumps no los serializa. Pasa en `alert.ts`, en `time_range` y en
    `sources[].published`. Se normaliza acá, en un solo lugar: hacerlo campo
    por campo se rompería con cada escenario nuevo que agregue una fecha.
    """
    if isinstance(obj, datetime):
        return obj.isoformat().replace("+00:00", "Z")
    if isinstance(obj, date):
        return obj.isoformat()
    raise TypeError(f"No sé serializar {type(obj).__name__}")


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, default=jsonable)


def rel(path):
    """
    Ruta relativa al repo, con barras normales.

    `Path.relative_to` lanza ValueError si la ruta queda fuera del repo, y
    eso pasa de verdad: el test redirige la sesión y el portfolio a un
    directorio temporal. Un 500 por formatear una ruta sería absurdo.
    """
    try:
        return str(Path(path).relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


# ── Estado del servidor ────────────────────────────────────────────────

class Lab:
    """
    Los eventos viven acá, no en el navegador.

    Se cachea un motor por (escenario, stack): construirlo renderiza
    ~1800 eventos y no tiene sentido repetirlo en cada query, ni al
    volver a investigar un escenario ya visitado antes.
    """

    def __init__(self):
        self.config = yaml.safe_load(
            (ROOT / "lab.config.yaml").read_text(encoding="utf-8"))
        self._engines = {}       # (scenario_id, stack) -> QueryEngine
        self._scenarios = {}     # (scenario_id, idioma) -> dict (scenario.yaml)
        self._host_os = None     # host -> "windows"|"linux" (inventario ACME)

    def host_os(self):
        """
        SO por host, del inventario único de ACME. El motor lo necesita
        para no mostrar un host Linux bajo un sourcetype Sysmon de Windows
        en SPL; sin él (None) el motor no filtra nada.
        """
        if self._host_os is None:
            inv = yaml.safe_load(
                (ROOT / "detection" / "org" / "inventory.yaml").read_text(
                    encoding="utf-8"))
            self._host_os = {h["id"]: h["os"]
                             for h in inv.get("hosts", []) if h.get("os")}
        return self._host_os

    def current_scenario_id(self):
        sid = current_scenario.read(PROGRESS)
        if sid is None:
            current_scenario.write(PROGRESS, "SC-001")
            return "SC-001"
        return sid

    def scenario_dir(self):
        sid = self.current_scenario_id()
        matches = list(SCENARIOS_DIR.glob(f"{sid}-*"))
        if not matches:
            raise FileNotFoundError(
                f"No existe ningún directorio scenarios/{sid}-* para el "
                f"escenario activo '{sid}'.")
        return matches[0]

    @property
    def scenario(self):
        # La clave incluye el idioma: el texto del caso puede tener copia
        # en inglés (scenario.en.yaml) y cambiar de idioma no reinicia.
        key = (self.current_scenario_id(), i18n_msg.get_lang())
        if key not in self._scenarios:
            self._scenarios[key] = load_content_yaml(self.scenario_dir() / "scenario.yaml")
        return self._scenarios[key]

    def engine(self, stack):
        sid = self.current_scenario_id()
        key = (sid, stack)
        if key not in self._engines:
            events = []
            for name in ("events.yaml", "noise.yaml"):
                # libyaml: el dataset (519KB de ruido) parsea 7x más rápido
                # que yaml.safe_load y da exactamente el mismo árbol.
                events.extend(yaml_load.load_path(
                    self.scenario_dir() / name) or [])
            self._engines[key] = QueryEngine(events, stack=stack,
                                             host_os=self.host_os())
        return self._engines[key]

    # ── Sesión: se comparte con play.py, es el mismo archivo ──────────

    def session_path(self):
        sid = self.current_scenario_id()
        name = f"session-{sid}.json" if sid else "session-_sin_caso.json"
        return PROGRESS / name

    def load_session(self):
        p = self.session_path()
        if p.exists():
            s = json.loads(p.read_text(encoding="utf-8"))
        else:
            s = {"scenario": self.current_scenario_id(),
                 "started": None, "queries": [], "hints_used": 0}
        s.setdefault("timeline", [])
        s.setdefault("pinned", [])
        s.setdefault("email_deleted", [])
        return s

    def save_session(self, session):
        p = self.session_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(session, indent=2, ensure_ascii=False,
                                default=jsonable), encoding="utf-8")

    # ── Informe y ejercicio de detección: mismo patrón que session_path ──

    def report_path(self):
        sid = self.current_scenario_id()
        return PROGRESS / f"informe-{sid}.md"

    def exercise_path(self):
        sid = self.current_scenario_id()
        return ROOT / "detection" / "exercises" / f"{sid}.yaml"


LAB = Lab()


def scaffold_level(config):
    """
    Andamiaje visible (§15.3, primer punto): el analista tiene que saber
    en qué nivel está. `auto` se deriva del tool_track.
    """
    declared = config.get("query_scaffold", "auto")
    if declared != "auto":
        return declared, "configurado en lab.config.yaml"
    track = config.get("tool_track", "T0")
    derived = {"T0": "S3", "T1": "S2", "T2": "S1"}.get(track, "S3")
    return derived, f"derivado de tool_track {track}"


SCAFFOLD_TEXT = {
    "S3": "Query completa con explicación.",
    "S2": "Plantilla con huecos para completar.",
    "S1": "Solo la intención; la query la escribís vos.",
    "S0": "Sin ayuda.",
}


# ── Endpoints ──────────────────────────────────────────────────────────

def api_state(_payload):
    """Todo lo que la consola necesita para pintarse. Solo datos públicos."""
    sc = LAB.scenario
    config = LAB.config
    session = LAB.load_session()
    level, origin = scaffold_level(config)
    stack = config["stack"]

    return {
        "lab": {
            "profile": config.get("profile", "analista"),
            "stack": stack,
            "mode": config.get("mode", "cases"),
            "level": config.get("level", "L2"),
            "tool_track": config.get("tool_track", "T0"),
            "scaffold": level,
            "scaffold_origin": origin,
            "scaffold_help": SCAFFOLD_TEXT.get(level, ""),
        },
        "scenario": {
            "id": sc["id"],
            "title": sc["title"],
            "level": sc["level"],
            "estimated_minutes": sc["estimated_minutes"],
            "objectives": sc["objectives"],
            "environment": sc["environment"],
            "sources": [{"title": s["title"], "publisher": s["publisher"],
                         "url": s["url"]} for s in sc.get("sources", [])],
            "available_data": sc["available_data"][stack],
            "time_range": sc["available_data"]["time_range"],
            "hints_total": len(sc.get("hints", [])),
        },
        "alert": sc["alert"],
        "ticket": ticket.ensure_ticket(session),
        "sources_list": LAB.engine(stack).available_sources(),
        "session": {
            "queries": session["queries"],
            "hints_used": session["hints_used"],
            "timeline": session["timeline"],
            "hints_revealed": sc.get("hints", [])[: session["hints_used"]],
            "teacher_chat": session.get("teacher_chat", []),
            # Modo post-cierre (spec §13.2): id del escenario cerrado o
            # None. El alumno que está acá ya cerró ese caso — no es un
            # spoiler ni dato de otro caso.
            "post_close": session.get("post_close"),
        },
    }


def api_query(payload):
    """Corre la query del analista. Lo único que vuelve son filas."""
    text = (payload.get("query") or "").strip()
    stack = payload.get("stack") or LAB.config["stack"]

    if not text:
        return {"ok": False, "error": i18n_msg.tr("srv.query.empty")}
    if stack not in ("kql", "spl"):
        return {"ok": False, "error": i18n_msg.tr("srv.query.stack.invalido", stack=stack)}

    session = LAB.load_session()
    if session["started"] is None:
        session["started"] = datetime.now(timezone.utc).isoformat(
            timespec="seconds")
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "query": text, "stack": stack}

    try:
        result = LAB.engine(stack).run(text)
    except QueryError as e:
        entry["error"] = str(e).splitlines()[0]
        entry["rows"] = None
        session["queries"].append(entry)
        LAB.save_session(session)
        # El mensaje completo incluye el HINT del motor: es material didáctico,
        # no un stacktrace. Se manda entero.
        #
        # Y el puente de §9.4: si el error revela un operador que falta, se
        # adjunta el ejercicio puntual. Viene del Instructor ciego — solo
        # habla del dataset de juguete, nada del escenario activo.
        return {"ok": False, "error": str(e), "kind": type(e).__name__,
                "bridge": diagnose(str(e))}

    entry["rows"] = result.count
    session["queries"].append(entry)
    LAB.save_session(session)

    rows = result.rows[:500]
    return {
        "ok": True,
        "columns": result.columns,
        "rows": rows,
        "count": result.count,
        "shown": len(rows),
        "truncated": result.truncated,
    }


def api_hint(_payload):
    """Pedir pistas queda registrado pero NO baja la nota (§9.3)."""
    session = LAB.load_session()
    hints = LAB.scenario.get("hints", [])
    used = session["hints_used"]

    if used >= len(hints):
        return {"ok": False, "error": i18n_msg.tr("srv.hint.quedan.mas.pistas")}

    session["hints_used"] = used + 1
    LAB.save_session(session)
    return {"ok": True, "hint": hints[used], "total": len(hints),
             "used": used + 1}


def api_timeline_add(payload):
    """
    El timeline se construye solo con lo que el analista confirma (§15.3).
    Es SU reconstrucción: el servidor no valida si está bien. Esa diferencia
    es justamente lo que evalúa la rúbrica.
    """
    fact = (payload.get("fact") or "").strip()
    if not fact:
        return {"ok": False, "error": i18n_msg.tr("srv.timeline.add.hecho.puede.estar")}

    session = LAB.load_session()
    session["timeline"].append({
        "fact": fact,
        "when": (payload.get("when") or "").strip(),
        "evidence": (payload.get("evidence") or "").strip(),
        "basis": payload.get("basis") or "evidencia",
        "added": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    LAB.save_session(session)
    return {"ok": True, "timeline": session["timeline"]}


def api_timeline_remove(payload):
    session = LAB.load_session()
    i = payload.get("index")
    if not isinstance(i, int) or not 0 <= i < len(session["timeline"]):
        return {"ok": False, "error": i18n_msg.tr("srv.timeline.remove.indice.fuera.rango")}
    session["timeline"].pop(i)
    LAB.save_session(session)
    return {"ok": True, "timeline": session["timeline"]}


# ── El ticket (recursos externos del 2026-10-12: LetsDefend, TryHackMe) ─
#
# Ciclo de vida: new → in_progress (al tomarla) → closed (con veredicto).
# La lógica vive en engine/ticket.py, compartida con close.py — el mismo
# principio que ya aplican track.py y drill.py: un solo lugar decide las
# reglas, para que la consola y la CLI no puedan calificar distinto.
#
# AISLAMIENTO: este servidor NUNCA valida si el veredicto es correcto —
# no puede, no lee answer-key.yaml. Solo registra la decisión, igual que
# ya hace con el timeline. Ver el docstring de engine/ticket.py.

def api_alert_take(_payload):
    session = LAB.load_session()
    result = ticket.take(session)
    if result["ok"]:
        LAB.save_session(session)
    return result


def api_alert_verdict(payload):
    session = LAB.load_session()
    result = ticket.submit_verdict(
        session, payload.get("verdict"), payload.get("reason"))
    if result["ok"]:
        LAB.save_session(session)
    return result


def api_alert_restart(_payload):
    """
    Reiniciar la alerta cerrada: el ticket vuelve a 'new' limpio (ver
    ticket.restart) y se liberan los dispositivos aislados DURANTE esa
    investigación — los que set_containment registró con esa alerta
    activa + el hostname de la propia alerta, por si se aisló antes de
    tomarla (edr.release_containment_for_alert).

    También descarta el informe escrito durante el intento si su fecha
    es >= taken_at: es el mismo archivo por escenario, y sin esto el
    próximo intento lo cargaría como si fuera suyo. Un informe de un
    intento ANTERIOR (más viejo que taken_at) no se toca.
    """
    session = LAB.load_session()
    t = ticket.ensure_ticket(session)
    alert_id = t.get("alert_id")
    result = ticket.restart(session)
    if not result["ok"]:
        return result

    hostname = None
    if alert_id:
        for a in _monitoring_alerts():
            if a["id"] == alert_id:
                hostname = a.get("hostname")
                break
    released = edr.release_containment_for_alert(session, alert_id, hostname)

    since = result.get("cleared_since")
    report = LAB.report_path()
    if report.exists():
        stale = True
        if since:
            try:
                stale = (report.stat().st_mtime
                         >= datetime.fromisoformat(since).timestamp())
            except ValueError:
                stale = True
        if stale:
            report.unlink()

    LAB.save_session(session)
    return {"ok": True, "ticket": result["ticket"], "released": released}


def api_alert_status(_payload):
    """Solo lectura: el estado del ticket, para pintar el botón correcto
    sin tener que pedir /api/state entero."""
    session = LAB.load_session()
    return {"ok": True, "ticket": ticket.ensure_ticket(session)}


# ── Monitoring + Case Management + Playbook (2026-10-14) ───────────────
#
# AISLAMIENTO: monitoring-alerts.yaml es contenido curado a mano, mismo
# nivel que action-drills.yaml — ninguna alerta deriva de
# scenarios/*/generate.py. playbook-generic.yaml no tiene clave que
# proteger: es un árbol de navegación, no un ejercicio con respuesta
# correcta (ver el propio YAML).

def _monitoring_alerts():
    data = load_content_yaml(ROOT / "training" / "monitoring-alerts.yaml")
    return data["alerts"]


def api_monitoring_alerts(_payload):
    """El catálogo completo, con el status derivado del ticket de cada
    alerta (si lo tiene). Un solo ticket activo a la vez (guardrail de
    api_monitoring_create_ticket) garantiza que LAB.load_session() lee
    siempre la única sesión que puede tener ese ticket — las demás
    session-<SC>.json en disco, de casos ya cerrados, no se leen acá."""
    session = LAB.load_session()
    t = ticket.ensure_ticket(session)
    out = []
    for a in _monitoring_alerts():
        entry = dict(a)
        if t.get("alert_id") == a["id"]:
            entry["status"] = (
                "closed" if t["status"] == "closed" else "investigation")
        else:
            entry["status"] = "main"
        out.append(entry)
    return {"ok": True, "alerts": out}


def api_monitoring_create_ticket(payload):
    """
    Toma una alerta del catálogo como ticket. Mismo patrón que
    api_alert_take, pero fijando además de qué alerta se trata.

    El guardrail de abajo ("una alerta activa a la vez") sigue siendo
    necesario aunque ya exista un archivo de sesión por escenario
    (`session-<SC>.json`, ver `Lab.session_path`): el ticket activo vive
    en la sesión del escenario ACTUAL, y tomar una alerta B mientras A
    está `in_progress` pisaría silenciosamente `alert_id`/`taken_at` de A
    dentro de esa misma sesión — A volvería a aparecer en Main como si
    nunca se hubiera tomado, perdiendo su progreso. La regla es: una sola
    alerta activa a la vez, y pedir otra se rechaza nombrando cuál está
    activa.

    HALLAZGO DE LA REVISIÓN FINAL (2026-10-20, antes de mergear este
    branch): tomar una alerta `is_case` de un escenario DISTINTO del
    activo movía el puntero (`current_scenario.write`) pero seguía
    operando sobre el objeto `session` ya cargado del escenario VIEJO —
    `LAB.save_session(session)` resuelve el archivo por el puntero, que
    ya era el nuevo, así que el contenido completo de la sesión vieja
    quedaba grabado bajo el archivo del escenario nuevo. Por eso acá se
    recarga `session` DESPUÉS de mover el puntero, y se restaura el
    puntero anterior si `ticket.take()` falla para el escenario nuevo.
    """
    alert_id = (payload.get("alert_id") or "").strip()
    alerts = {a["id"]: a for a in _monitoring_alerts()}
    if alert_id not in alerts:
        return {"ok": False,
                "error": i18n_msg.tr("srv.alert.missing", alert_id=alert_id)}

    session = LAB.load_session()
    t = ticket.ensure_ticket(session)
    active = t.get("alert_id")
    if active and active != alert_id and t["status"] != "closed":
        return {"ok": False,
                "error": i18n_msg.tr("srv.monitoring.create.ticket.tenes.activa.progress", active=active, alert_id=alert_id)}

    alert = alerts[alert_id]
    changes_scenario = (alert.get("is_case") and alert.get("scenario")
                         and alert["scenario"] != LAB.current_scenario_id())
    if changes_scenario:
        previous_scenario = LAB.current_scenario_id()
        current_scenario.write(PROGRESS, alert["scenario"])
        session = LAB.load_session()
        session["scenario"] = alert["scenario"]
        t = ticket.ensure_ticket(session)

    t["alert_id"] = alert_id
    result = ticket.take(session)
    if result["ok"]:
        LAB.save_session(session)
    elif changes_scenario:
        current_scenario.write(PROGRESS, previous_scenario)
    return result


def api_playbook_get(payload):
    pb = playbook.load_playbook()
    node_id = (payload.get("node_id") or "start").strip()
    n = playbook.node(pb, node_id)
    if n is None:
        return {"ok": False, "error": i18n_msg.tr("srv.playbook.get.existe.nodo", node_id=node_id)}
    return {"ok": True, "node": n}


def api_playbook_advance(payload):
    node_id = (payload.get("node_id") or "").strip()
    choice = (payload.get("choice") or "").strip()
    session = LAB.load_session()
    result = playbook.advance(session, node_id, choice)
    if result["ok"]:
        LAB.save_session(session)
    return result


# ── Gate del modo análisis (umbral de L2) ─────────────────────────────
# El candado del menú "Analizar alertas" bloquea de VERDAD desde
# 2026-11-23 (pedido en revisión: antes era sólo opacidad en CSS — ni el
# cliente ni el server rechazaban nada). Con el gate cerrado (B0–B3
# incompletos) los endpoints del módulo responden el `why` del gate.
# Fail-open: si el gate no se puede computar no se bloquea; el módulo
# tiene sus propios errores. El modo admin que existía para saltárselo
# (header X-Soc-Admin) se quitó el 2026-12-13: el repo no ofrece un
# bypass de los gates.
ANALYSIS_GATED = ("/api/monitoring/alerts", "/api/monitoring/create-ticket",
                  "/api/playbook/get", "/api/playbook/advance")


def _analysis_gate_error(path):
    """None = puede pasar; dict = respuesta JSON del rechazo."""
    if path not in ANALYSIS_GATED:
        return None
    try:
        doc, ctx = _pathway()
        mapped = pathway.block_map(doc, ctx, _progress().done,
                                   exams=_exams())
        gate = pathway.gate(mapped)
    except Exception:  # noqa: BLE001
        return None
    if gate.get("open"):
        return None
    return {"ok": False,
            "error": gate.get("why") or i18n_msg.tr("srv.gate.closed.fallback")}


def api_report_save(payload):
    """
    Guarda el informe donde close.py y el evaluador ya lo buscan.

    Gateado por el veredicto: un falso positivo no necesita el checklist
    L2 completo — ese caso ya se cerró con su justificación corta. Guardar
    antes de hora sería dejar escribir un informe para un caso que, según
    lo que el propio analista declaró, no lo necesita.
    """
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.save.informe.completo.habilita")}

    text = payload.get("text") or ""
    out = LAB.report_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    return {"ok": True, "path": rel(out), "chars": len(text)}


def api_report_load(_payload):
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.load.informe.completo.habilita"),
                "locked": True}

    out = LAB.report_path()
    template = ROOT / "templates" / "soc-report.md"
    if out.exists():
        return {"ok": True, "text": out.read_text(encoding="utf-8"),
                "source": i18n_msg.tr("srv.report.source.draft")}
    template = content_path(template)
    if template.exists():
        return {"ok": True, "text": template.read_text(encoding="utf-8"),
                "source": i18n_msg.tr("srv.report.source.template")}
    return {"ok": False, "error": i18n_msg.tr("srv.report.load.hay.plantilla.informe")}


def api_report_publish(_payload):
    """
    La segunda salida del cierre (§14bis.1): el artefacto público.

    Se guarda primero lo que está en el editor, así que el writeup refleja
    lo que el analista ve, no una versión anterior en disco.
    """
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.load.informe.completo.habilita")}

    sc = LAB.scenario
    report = LAB.report_path()
    if not report.exists():
        return {"ok": False, "error": i18n_msg.tr("srv.report.publish.guarda.informe.antes")}

    meta = {
        "id": sc["id"], "title": sc["title"], "level": sc["level"],
        "sources": sc.get("sources", []),
        "environment": sc.get("environment", {}),
        "available_data": sc["available_data"][LAB.config["stack"]],
    }
    paths, missing = publish_case(
        meta, report.read_text(encoding="utf-8"), LAB.load_session(),
        profile=LAB.config.get("profile", "brian"),
        out_dir=PORTFOLIO_DIR)

    return {"ok": True,
            "paths": [rel(p) for p in paths],
            "missing": missing,
            "draft": bool(missing)}


# ── Evaluador L2 automático (SPEC §8.1, plan docs/superpowers/plans/
#    2026-11-05-evaluador-l2-automatico.md, Task 4) ────────────────────
#
# AISLAMIENTO: `evaluator_scoring.score_report` SÍ abre `answer-key.yaml`
# del escenario activo -- es la MISMA frontera que ya cruza
# `agents/evaluator.md` (el subagente manual), solo que acá lo hace código
# determinístico, no un modelo. `evaluator_narrative` nunca toca ese
# archivo (ver su propio docstring). Lo que sale por HTTP es `scores`
# (dim_id -> [score, peso]), `total` y `band` -- nunca un campo de
# `ANSWER_KEY_FIELDS`, igual que el resto de este servidor.

def _evaluation_paths():
    sid = LAB.current_scenario_id()
    return (PROGRESS / f"evaluacion-{sid}.md",
            PROGRESS / f"evaluacion-{sid}.json")


def _existing_evaluation_json(json_path):
    if not json_path.exists():
        return None
    try:
        return json.loads(json_path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


def _manual_evaluation_exists(md_path, json_path):
    """
    True si hay una evaluación MANUAL (del subagente de
    `agents/evaluator.md`) que el automático no debe pisar en silencio.

    El flujo automático SIEMPRE escribe `.md` y `.json` JUNTOS (ver
    `_write_evaluation`) -- así que un `.md` sin su `.json` al lado es,
    por definición, una evaluación manual: ese flujo nunca generó ningún
    `.json` (es el caso real de `progress/brian/evaluacion-SC-001.md`,
    escrito antes de que el automático existiera). Si el `.json` SÍ
    existe, confiar en su `"source"`: ausente o distinto de
    `"automatico"` también es manual.
    """
    existing = _existing_evaluation_json(json_path)
    if existing is not None:
        return existing.get("source") != "automatico"
    return md_path.exists()


def _write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.name + ".tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(str(tmp_path), str(path))


def _write_evaluation(md_path, json_path, narrative_out):
    _write_atomic(md_path, narrative_out["markdown"])
    _write_atomic(json_path, json.dumps(narrative_out["json"], indent=2,
                                         ensure_ascii=False))


def _score_current_report():
    """
    `evaluator_scoring.score_report` sobre el informe guardado del
    escenario activo. Devuelve `None` si todavía no hay informe.
    """
    report = LAB.report_path()
    if not report.exists():
        return None
    answer_key = yaml.safe_load(
        (LAB.scenario_dir() / "answer-key.yaml").read_text(encoding="utf-8"))
    rubric = load_content_yaml(ROOT / "rubrics" / "L2.yaml")  # bandas por idioma
    report_text = report.read_text(encoding="utf-8")
    return evaluator_scoring.score_report(
        answer_key, rubric, report_text, LAB.load_session())


def api_report_finalize(_payload):
    """
    Calcula las 8 dimensiones con reglas determinísticas y guarda
    `evaluacion-<SC>.md`/`.json` -- sin ningún LLM (eso es
    `/api/report/evaluation-narrative`, un paso aparte y opcional).

    Anti-goal (nunca pisar en silencio una evaluación manual): si ya
    existe una evaluación manual del subagente de `agents/evaluator.md`
    -- `evaluacion-<SC>.json` con `"source"` distinto de `"automatico"`,
    O `evaluacion-<SC>.md` SIN su `.json` al lado (el caso real: ese
    flujo nunca generó ningún `.json`) -- esto rechaza SIN tocar ningún
    archivo. Ver `_manual_evaluation_exists`. Re-finalizar cuando
    `source` SÍ es `"automatico"` es idempotente: se recalcula y se
    sobreescribe la propia evaluación automática anterior.

    La respuesta agrega `"markdown"` con la misma prosa ya escrita en
    `evaluacion-<SC>.md` (`narrative_out["markdown"]`, sin releer el
    archivo ni recalcular nada) -- antes de esto la consola calculaba las
    8 barras pero nunca mostraba ningún texto de feedback.
    """
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.load.informe.completo.habilita")}

    md_path, json_path = _evaluation_paths()
    if _manual_evaluation_exists(md_path, json_path):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.finalize.existe.una.evaluacion")}

    scored = _score_current_report()
    if scored is None:
        return {"ok": False, "error": i18n_msg.tr("srv.report.finalize.guarda.informe.antes")}

    narrative_out = evaluator_narrative.fallback_narrative(scored)
    _write_evaluation(md_path, json_path, narrative_out)
    return {"ok": True, "scores": scored["scores"], "total": scored["total"],
            "band": scored["band"], "markdown": narrative_out["markdown"]}


def api_report_narrative_refine(payload):
    """
    Segundo paso opcional: intenta mejorar la PROSA (nunca los números,
    que ya quedaron escritos por `/api/report/finalize`) con un LLM
    gratuito. Si los 3 proveedores fallan, o ninguno de los campos que
    devuelve pasa la validación de `narrative.validate_prose`, el
    resultado es `{"ok": True, "updated": False}` -- nunca un error HTTP
    (mismo contrato que `evaluator_narrative.refine_with_llm`).

    `ai_pref` (sub-proyecto A, spec §8) es la preferencia del selector
    de Opciones para el área `report`: se valida con
    `teacher_client.sanitize_ai_pref` (nunca lanza) y viaja como
    `preference=`; ausente o inválido = None = camino actual.

    Mismo guard anti-pisado que `api_report_finalize` -- `_manual_
    evaluation_exists`: una `evaluacion-<SC>.json` con `"source"` distinto
    de `"automatico"`, O un `evaluacion-<SC>.md` SIN su `.json` al lado
    (el caso real del subagente de `agents/evaluator.md`), rechaza sin
    tocar nada -- sin esto, un LLM que sí devuelve prosa válida
    sobrescribiría en silencio esa evaluación manual.

    Exige además que `/api/report/finalize` ya haya corrido para este
    caso (`_existing_evaluation_json` no `None`): sin este chequeo, este
    endpoint podía actuar como un finalize encubierto -- calcular la nota
    y escribir `evaluacion-<SC>.md`/`.json` por primera vez él mismo, si
    el LLM devolvía prosa válida antes de que el alumno finalizara (Minor
    parqueado de la revisión final del plan sellado).

    La respuesta agrega `"markdown"` con la prosa vigente
    (`out["markdown"]`, sin releer el archivo): el texto refinado por el
    LLM cuando `updated` es `True`, o el mismo fallback por reglas de
    siempre cuando es `False` -- `refine_with_llm` garantiza que esa
    clave está presente en los dos casos (ver su docstring).
    """
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.load.informe.completo.habilita")}

    md_path, json_path = _evaluation_paths()
    if _manual_evaluation_exists(md_path, json_path):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.finalize.existe.una.evaluacion")}
    if _existing_evaluation_json(json_path) is None:
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.narrative.refine.finaliza.informe.con")}

    scored = _score_current_report()
    if scored is None:
        return {"ok": False, "error": i18n_msg.tr("srv.report.narrative.refine.finaliza.informe.primero")}

    knowledge = evaluator_narrative.load_knowledge()
    credentials = ai_credentials.read_all(PROGRESS)
    out = evaluator_narrative.refine_with_llm(
        scored, knowledge, credentials,
        preference=teacher_client.sanitize_ai_pref(payload.get("ai_pref")))
    if out.get("updated"):
        _write_evaluation(md_path, json_path,
                           {"markdown": out["markdown"], "json": out["json"]})
    return {"ok": True, "updated": bool(out.get("updated")),
            "markdown": out["markdown"]}


def api_report_export_evaluation(_payload):
    """
    "Exportar para evaluación" (Task 6): arma el paquete de texto completo
    -- informe + clave del caso + rúbrica L2 + instrucciones del
    evaluador -- para pegarlo en el chat web GRATIS de claude.ai y obtener
    una evaluación de calidad Claude sin Claude Code ni API.

    AISLAMIENTO -- ver la nota al principio de este archivo ("Segunda
    excepción"): esto SÍ manda `answer-key.yaml` completo al navegador, a
    propósito, gateado por evaluación ya finalizada. `export.build_export_
    bundle` en sí es puro ensamblado de strings, nunca abre ningún archivo
    -- lo que lee acá es este endpoint, server-side, igual que
    `_score_current_report` ya lee la misma clave para la nota automática.

    Gate: hace falta que la evaluación automática ya haya corrido
    (`evaluacion-<SC>.json` en disco), no solo que el informe esté
    guardado -- mismo criterio textual ("Finalizá el informe primero.")
    que ya usan los otros dos endpoints de este bloque.
    """
    session = LAB.load_session()
    if not ticket.report_unlocked(session):
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.load.informe.completo.habilita")}

    _, json_path = _evaluation_paths()
    report = LAB.report_path()
    if not json_path.exists() or not report.exists():
        return {"ok": False, "error":
                i18n_msg.tr("srv.report.export.evaluation.finaliza.informe.antes")}

    sc = LAB.scenario
    rubric_text = (ROOT / "rubrics" / "L2.yaml").read_text(encoding="utf-8")
    evaluator_instructions = (ROOT / "agents" / "evaluator.md").read_text(
        encoding="utf-8")
    answer_key_text = (LAB.scenario_dir() / "answer-key.yaml").read_text(
        encoding="utf-8")
    report_text = report.read_text(encoding="utf-8")

    bundle = evaluator_export.build_export_bundle(
        {"id": sc["id"], "title": sc["title"]},
        rubric_text, evaluator_instructions, answer_key_text, report_text)
    return {"ok": True, "bundle": bundle}


# ── Pestaña Matriz de acción (§11, Fase 9) ─────────────────────────────
#
# AISLAMIENTO: `action-drills.yaml` tiene la señal Y su clave en el mismo
# archivo. El navegador recibe la señal sin la clave; la clave sale recién
# después de que el analista respondió. Mandar las dos juntas y "no
# mostrarla" en el frontend sería lo mismo que no tener aislamiento: está
# en el DOM, se lee con F12.

def _drills():
    data = load_content_yaml(ROOT / "training" / "action-drills.yaml")
    return data["signals"]


def _matrix_rubric():
    return load_content_yaml(ROOT / "rubrics" / "action-matrix.yaml")


def _decision_rules():
    """Los dos criterios que repiten simulaciones, drills y escalado.

    Una sola fuente (`rubrics/escalation.yaml` → `decision_rules`) para que
    las tres pantallas los muestren con la misma redacción. Es material de
    referencia, no clave: saber que existe un "criterio de autoridad" no
    dice si ESTE caso lo activa.
    """
    doc = load_content_yaml(ROOT / "rubrics" / "escalation.yaml")
    return [{"id": r["id"], "name": r["name"], "rule": r["rule"].strip(),
             "example": r["example"].strip()}
            for r in doc.get("decision_rules", [])]


def _action_guide(rubric):
    """Qué significa cada acción (nombre, definición, ejemplo), sin marcar
    cuál corresponde a una señal."""
    return {a: {"name": g["name"], "means": g["means"].strip(),
                "example": g["example"].strip()}
            for a, g in (rubric.get("action_guide") or {}).items()}


def api_drill_get(payload):
    """Una señal del drill, SIN su clave."""
    drills = _drills()
    idx = payload.get("index", 0)
    if not isinstance(idx, int) or not 0 <= idx < len(drills):
        return {"ok": False, "error": i18n_msg.tr("srv.drill.get.indice.fuera.rango", p1=len(drills)-1)}

    d = drills[idx]
    rubric = _matrix_rubric()
    return {
        "ok": True,
        "index": idx,
        "total": len(drills),
        "drill": {"id": d["id"], "signal": d["signal"].strip(),
                  "context": d["context"].strip()},
        "model": rubric["model"],
        "actions": sorted({a for row in rubric["matrix"].values()
                           for a in row.values()}),
        "action_guide": _action_guide(rubric),
        "modifiers": rubric.get("modifiers", {}),
    }


def api_drill_answer(payload):
    """
    Corrige la respuesta del analista y AHORA sí devuelve la clave.

    La corrección la hace `drill.py` (misma lógica, un solo lugar): la
    consola es otra cara del mismo ejercicio, no una reimplementación.
    """
    drills = _drills()
    idx = payload.get("index")
    if not isinstance(idx, int) or not 0 <= idx < len(drills):
        return {"ok": False, "error": i18n_msg.tr("srv.drill.answer.indice.fuera.rango")}

    answer = {
        "confidence": (payload.get("confidence") or "").strip().lower(),
        "precision": (payload.get("precision") or "").strip().lower(),
        "action": (payload.get("action") or "").strip(),
        "error_cost": (payload.get("error_cost") or "").strip(),
    }
    rubric = _matrix_rubric()
    levels = rubric["model"]["confidence"]["levels"]
    for field in ("confidence", "precision"):
        if answer[field] not in levels:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.drill.answer.tiene.que.ser", field=field, p2=', '.join(levels))}
    if not answer["action"]:
        return {"ok": False, "error": i18n_msg.tr("srv.drill.answer.elegi.una.accion")}
    if len(answer["error_cost"]) < 20:
        return {"ok": False,
                "error": i18n_msg.tr("srv.drill.answer.falta.costo.del")}

    key = drills[idx]["key"]
    # Misma función que usa drill.py: la consola es otra cara del mismo
    # ejercicio, no una reimplementación que pueda divergir.
    score, notes = grade_drill(answer, key, rubric)

    session = LAB.load_session()
    session.setdefault("drills", {})[drills[idx]["id"]] = {
        "answer": answer,
        "score": score,
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    LAB.save_session(session)

    return {"ok": True, "score": score,
            "notes": [{"area": a, "verdict": v, "text": t}
                      for a, v, t in notes],
            "key": key, "id": drills[idx]["id"]}


def api_matrix(_payload):
    """La matriz de referencia, para estudiarla antes de practicar."""
    rubric = _matrix_rubric()
    return {"ok": True, "model": rubric["model"], "matrix": rubric["matrix"],
            "governing_rule": rubric.get("governing_rule"),
            "modifiers": rubric.get("modifiers", {})}


# ── Pestaña Regla (§10, Fase 9) ────────────────────────────────────────

def api_rule_measure(payload):
    """
    Mide una regla Sigma con ejecución doble (§10.2).

    Lo que vuelve es TP, FP y las fuentes de FP — nunca qué eventos son
    maliciosos. El analista ve "21 FP, vienen de WINWORD lanzando
    MSOXMLMF.DLL", que es la información que endurece la regla, no la clave.
    """
    text = (payload.get("rule") or "").strip()
    stack = payload.get("stack") or LAB.config["stack"]
    if not text:
        return {"ok": False, "error": i18n_msg.tr("srv.rule.measure.escribi.una.regla")}
    if stack not in ("kql", "spl"):
        return {"ok": False, "error": i18n_msg.tr("srv.query.stack.invalido", stack=stack)}

    # `scenario.yaml` puede declarar su propio corpus benigno (SC-002:
    # acme-linux-7d, un stack distinto no se mide contra ruido Windows).
    # acme-7d es el default — el que SC-001 siempre usó.
    benign_name = LAB.scenario.get("benign_corpus", "acme-7d")
    try:
        m = measure_rule(text, stack, LAB.scenario_dir(),
                         ROOT / "benign-corpus" / benign_name)
    except SigmaError as e:
        return {"ok": False, "error": str(e), "kind": "sigma"}

    try:
        active_engine = LAB.engine(stack)
        compiled = compile_rule_text(text, stack, active_engine.mapping,
                                     host_os=active_engine.host_os,
                                     events=active_engine.events)
    except SigmaError:
        compiled = None

    # Una regla que compila y se midió destraba "Ver referencia" en este
    # caso (revisión didáctica, ola 3: antes la solución estaba a un clic,
    # sin intento). Se guarda en la sesión del escenario, que ya es por caso.
    session = LAB.load_session()
    if not session.get("rule_measured"):
        session["rule_measured"] = True
        LAB.save_session(session)

    return {
        "ok": True,
        "tp": m.tp,
        "fp": m.fp,
        "deployable": m.deployable,
        "fp_limit": DEPLOYABLE_FP_LIMIT,
        "fp_source_kind": m.fp_source_kind,
        "fp_sources": [{"parent": s[0][0], "cmdline": s[0][1], "count": s[1]}
                       for s in m.fp_sources()[:8]],
        "compiled": compiled,
        "report": m.report(),
    }


def api_rule_reference(_payload):
    """
    La regla de referencia del ejercicio, y sus lecciones.

    No es la clave del escenario, es material didáctico del ejercicio de
    detección (§10.4). No hay gate por ticket/informe — pedirla antes de
    cerrar el caso puede adelantar alguna pista (la lección de cada
    ejercicio documenta explícitamente cuándo eso pasa, p. ej. una
    excepción por cuenta en la regla). Sí exige un intento: una medición
    de una regla propia en este caso (`rule_measured`, lo marca
    `api_rule_measure`). Sin eso la solución saltearía las pistas.
    """
    path = LAB.exercise_path()
    if not path.exists():
        return {"ok": False, "error": i18n_msg.tr("srv.rule.reference.falta.ejercicio.deteccion")}
    if not LAB.load_session().get("rule_measured"):
        return {"ok": False, "locked": True,
                "error": i18n_msg.tr("srv.rule.reference.locked")}
    ex = load_content_yaml(path)
    return {
        "ok": True,
        "reference_rule": ex["reference_rule"],
        "durability": ex["evaluation"]["durability"],
        "evasion": ex["evaluation"]["evasion"],
        "hardening_lesson": ex["hardening_lesson"],
    }


def _rule_exercise():
    """El ejercicio de detección del escenario activo, o None si no hay."""
    path = LAB.exercise_path()
    if not path.exists():
        return None
    return load_content_yaml(path)


def api_rule_task(_payload):
    """
    Qué se pide en la pestaña Regla (revisión didáctica, ola 3, X1).

    Entrega SOLO `task` y cuántas pistas hay: ni la regla de referencia, ni
    `target`, ni las pistas (esas salen de a una por `api_rule_hint`). La
    pestaña se usa con el caso abierto, así que el `task` de cada ejercicio
    se escribe sin técnica ni datos del caso; el test
    `console/test_rule_task_http.py` lo verifica derivando la cadena real
    del motor.
    """
    ex = _rule_exercise()
    if ex is None or not str(ex.get("task") or "").strip():
        return {"ok": False, "error": i18n_msg.tr("srv.rule.reference.falta.ejercicio.deteccion")}
    return {"ok": True, "task": ex["task"].strip(),
            "hints_total": len(ex.get("hints") or []),
            "reference_unlocked": bool(LAB.load_session().get("rule_measured"))}


def api_rule_hint(payload):
    """
    Una pista del ejercicio de detección, a pedido (andamiaje: de a una).

    Sin estado: el cliente pide el nivel 1, después el 2... La pista 3
    apunta, no entrega la regla. No toca el progreso.
    """
    ex = _rule_exercise()
    hints = (ex or {}).get("hints") or []
    if not hints:
        return {"ok": False, "error": i18n_msg.tr("srv.rule.hint.este.ejercicio.tiene")}
    level = payload.get("level")
    if isinstance(level, bool) or not isinstance(level, int):
        return {"ok": False,
                "error": i18n_msg.tr("srv.rule.hint.pedi.pista.con", p1=len(hints))}
    if not 1 <= level <= len(hints):
        return {"ok": False,
                "error": i18n_msg.tr("srv.rule.hint.este.ejercicio.tiene.2", p1=len(hints), level=level)}
    return {"ok": True, "level": level, "total": len(hints),
            "text": str(hints[level - 1]["text"]).strip()}


def api_checklist(_payload):
    data = load_content_yaml(ROOT / "rubrics" / "closing-checklist.yaml")
    return {"ok": True, "items": data["items"]}


# ── Entrenamiento (v2.1) ───────────────────────────────────────────────
#
# La frontera de §4.2 aplicada a la pista: `exercises.yaml` tiene las
# respuestas (el `answer` de cada T0 y la query resuelta en `scaffold.S3`).
# `/api/training/track` y `/api/training/exercise` las retienen; salen solo
# por `/api/training/reveal`, que las pide explícitamente y las registra.
#
# El dataset de entrenamiento (`oficina-limpia.yaml`) no tiene adversario ni
# clave: se puede cachear un motor por stack sin riesgo, igual que `Lab`.

# "data" va por idioma (los ejercicios pueden tener copia en inglés); los
# datasets y motores no dependen del idioma.
_TRAINING = {"data": {}, "events": {}, "engines": {}}


def _training_data():
    lang = i18n_msg.get_lang()
    if lang not in _TRAINING["data"]:
        _TRAINING["data"][lang] = track.load_exercises()
    return _TRAINING["data"][lang]


def _training_engine(stack, item=None):
    """
    El motor para un ejercicio, cacheado por (dataset, stack).

    Un ejercicio puede declarar su propio `dataset:` (Task 4 del plan de
    contenido sellado de SC-002 — telemetría Linux, no mezclarla con
    oficina-limpia). Sin `item`, usa el default — mismo comportamiento
    de siempre, para no romper ningún caller que no conozca el ejercicio.
    """
    data = _training_data()
    path = track.dataset_path(data, item)
    if path not in _TRAINING["events"]:
        _TRAINING["events"][path] = track.load_dataset(data, item=item)
    key = (path, stack)
    if key not in _TRAINING["engines"]:
        _TRAINING["engines"][key] = track.make_engine(
            _TRAINING["events"][path], stack)
    return _TRAINING["engines"][key]


def _ids_by_level(data):
    return [(level, [i["id"] for i in data.get(level, [])])
            for level in track.LEVELS]


def _progress():
    return TrainingProgress(LAB.config.get("profile", "brian"),
                            base=PROGRESS)


def _training_stack(payload):
    """El stack del payload si es válido; si no, el del laboratorio."""
    asked = (payload.get("stack") or "").strip().lower()
    return asked if asked in ("kql", "spl") else LAB.config["stack"]


def api_training_track(payload):
    """
    El mapa de la pista: niveles, ejercicios, estado de cada uno.

    Sin respuestas. Es lo que convierte la lista de ejercicios en un camino
    con un "estás acá".
    """
    data = _training_data()
    by_level = _ids_by_level(data)
    prog = _progress()
    stack = _training_stack(payload)

    levels = []
    mapped = {l["level"]: l for l in prog.map_for(by_level)["levels"]}
    for level, ids in by_level:
        state = mapped[level]
        items = {i["id"]: i for i in state["items"]}
        detail = []
        for item in data.get(level, []):
            text = item.get("task") or item.get("question", "")
            detail.append({
                **items[item["id"]],
                "teaches": item.get("teaches", ""),
                "summary": " ".join(text.strip().split())[:90],
                "kind": "choice" if level == "T0" else "query",
            })
        levels.append({
            "level": level,
            "title": track.LEVEL_TITLES[level],
            "items": detail,
            "solved": state["solved"],
            "total": state["total"],
            "complete": state["complete"],
        })

    ordered = track.all_ids(data)
    return {
        "ok": True,
        "stack": stack,
        "levels": levels,
        "resume": prog.resume_id(ordered),
        "gate": prog.gate(by_level),
    }


def api_training_exercise(payload):
    """Un ejercicio, SIN su respuesta."""
    data = _training_data()
    level, item = track.find(data, payload.get("id"))
    if not item:
        return {"ok": False, "error": i18n_msg.tr("srv.training.exercise.existe.ejercicio", p1=payload.get('id'))}

    stack = _training_stack(payload)
    scaffold = (payload.get("scaffold") or "S2").upper()
    if scaffold not in track.SCAFFOLDS:
        scaffold = "S2"

    prog = _progress()
    return {
        "ok": True,
        "exercise": track.public_view(level, item, stack, scaffold),
        "state": prog.entry(item["id"]),
        "next": track.next_id(data, item["id"]),
    }


def api_training_check(payload):
    """
    Verifica la respuesta del alumno y registra el intento.

    Para T1/T2 **ejecuta la query** y compara el resultado, no el texto:
    cualquier camino que llegue al resultado correcto vale. La corrección la
    hace `track.py`, el mismo módulo que usa la CLI.
    """
    data = _training_data()
    level, item = track.find(data, payload.get("id"))
    if not item:
        return {"ok": False, "error": i18n_msg.tr("srv.training.check.ejercicio.inexistente")}

    stack = _training_stack(payload)
    prog = _progress()

    if level == "T0":
        outcome = track.check_choice(item, payload.get("choice"))
        prog.record_attempt(item["id"], outcome["ok"])
        return {"ok": True, "kind": "choice", "result": outcome,
                "state": prog.entry(item["id"]),
                "next": track.next_id(data, item["id"]),
                "gate": prog.gate(_ids_by_level(data))}

    engine = _training_engine(stack, item)
    outcome = track.verify(engine, item, payload.get("query"))
    prog.record_attempt(item["id"], outcome["ok"])

    # El puente: si el motor rechazó la query, mandarlo al ejercicio que
    # enseña justamente eso (§9.3). Es el mismo `diagnose` del modo análisis.
    if outcome.get("stage") == "engine":
        outcome["bridge"] = diagnose(outcome["message"])

    return {"ok": True, "kind": "query", "result": outcome,
            "state": prog.entry(item["id"]),
            "next": track.next_id(data, item["id"]),
            "gate": prog.gate(_ids_by_level(data))}


def api_training_reveal(payload):
    """
    La solución, porque la pidió.

    Se registra ANTES de devolverla: pedir la respuesta es legítimo, pero
    queda constancia, y el andamiaje automático de la Fase 8 la usa.
    """
    data = _training_data()
    level, item = track.find(data, payload.get("id"))
    if not item:
        return {"ok": False, "error": i18n_msg.tr("srv.training.check.ejercicio.inexistente")}

    stack = _training_stack(payload)
    prog = _progress()
    prog.record_reveal(item["id"])

    return {"ok": True, "reveal": track.reveal(level, item, stack),
            "state": prog.entry(item["id"])}


def _sigma_step(step_id, kind):
    """
    El ejercicio Sigma de un paso `rule`|`decision`, o el error listo.

    Devuelve (ejercicio, None) o (None, respuesta). Mismo aislamiento que
    `resolve_item`: acá se busca el enunciado, jamás la clave — la clave
    sale recién por /api/training/rule o /api/training/decision.

    `rule` agrupa los modos write y fix (spec B6 D4): son el mismo tipo
    de paso para el alumno, con la diferencia de que el fix entrega su
    broken_rule como enunciado.
    """
    _, ctx = _pathway()
    found = sigma_steps.find(ctx["sigma"]["exercises"], step_id)
    if not found:
        return None, {"ok": False,
                      "error": i18n_msg.tr("srv.sigma.step.existe.ejercicio.sigma", step_id=step_id),
                      "__status__": 404}
    if kind == "rule":
        ok_mode = found.get("mode") in ("write", "fix")
    else:
        ok_mode = found.get("mode") == "decision"
    if not ok_mode:
        return None, {"ok": False,
                      "error": i18n_msg.tr("srv.sigma.step.ejercicio.mode", step_id=step_id, p2=found.get('mode'), kind=kind),
                      "__status__": 400}
    return found, None


def api_training_hint(payload):
    """
    El andamiaje S1/S2 de un ejercicio: la intención, o la plantilla.

    No es la solución, así que no se registra como reveal. Es el escalón
    intermedio que evita el salto de "no tengo idea" a "mostrame la
    respuesta".
    """
    kind = (payload.get("kind") or "").strip().lower()
    if kind in ("rule", "decision"):
        # Los ejercicios Sigma (B6) no viven en training-data: su
        # scaffold está en sigma-exercises.yaml. La plantilla S2 es un
        # solo texto (no una variante por stack, como los T1/T2).
        found, err = _sigma_step((payload.get("id") or "").strip(), kind)
        if err:
            return err
        scaffold = found.get("scaffold") or {}
        if (payload.get("scaffold") or "S2").upper() == "S1":
            text = (scaffold.get("S1") or "").strip()
            if not text:
                return {"ok": False,
                        "error": i18n_msg.tr("srv.training.hint.este.paso.tiene.2")}
            return {"ok": True, "scaffold": "S1", "hint": text}
        template = ((scaffold.get("S2") or {}).get("template") or "").strip()
        if not template:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.training.hint.este.paso.tiene")}
        return {"ok": True, "scaffold": "S2", "template": template}

    data = _training_data()
    level, item = track.find(data, payload.get("id"))
    if not item:
        return {"ok": False, "error": i18n_msg.tr("srv.training.check.ejercicio.inexistente")}
    if level == "T0":
        return {"ok": False, "error": i18n_msg.tr("srv.training.hint.los.llevan.andamiaje")}

    stack = _training_stack(payload)
    want = (payload.get("scaffold") or "S2").upper()
    blocks = item.get("scaffold", {})

    if want == "S1":
        return {"ok": True, "scaffold": "S1",
                "hint": (blocks.get("S1") or "").strip()}
    return {"ok": True, "scaffold": "S2",
            "template": (blocks.get("S2", {}).get(stack) or "").strip()}


# ── El camino de seis bloques (v2.1, SPEC-v2 §3.2) ─────────────────────
#
# `/api/training/track` sigue devolviendo el mapa por niveles T0/T1/T2, porque
# es lo que la CLI y el puente de errores entienden. Lo de acá es la otra
# vista del mismo progreso: el camino como seis tramos.
#
# AISLAMIENTO, y acá hay un matiz nuevo. Un drill de `action-drills.yaml` y un
# caso de `escalation-cases.yaml` tienen la clave en el mismo archivo que el
# enunciado. `resolve_item` manda solo el título; `/api/training/step` manda
# el enunciado completo SIN `key`, y la clave sale recién por
# `/api/training/judge`, después de que respondió. Es la misma regla que ya
# aplicaba `api_drill_get`.

_BLOCKS = {}  # idioma -> (doc, ctx): blocks.yaml puede tener copia en inglés


def _pathway():
    """Los bloques y su contexto, cargados una vez.

    Se valida en el primer uso: un bloque que referencia un ejercicio
    inexistente tiene que fallar al arrancar, no al hacer clic. El camino es
    la puerta de entrada del simulador — romperse a mitad de camino es el
    fallo de onboarding de la v1 otra vez.
    """
    lang = i18n_msg.get_lang()
    if lang not in _BLOCKS:
        doc = pathway.load_blocks()
        ctx = pathway.context(_training_data())
        problems = pathway.validate(doc, ctx)
        if problems:
            raise RuntimeError(
                "blocks.yaml tiene referencias rotas:\n  - "
                + "\n  - ".join(problems))
        _BLOCKS[lang] = (doc, ctx)
    return _BLOCKS[lang]


def api_training_blocks(_payload):
    """El camino completo: seis bloques con su avance. Sin respuestas."""
    doc, ctx = _pathway()
    prog = _progress()
    mapped = pathway.block_map(doc, ctx, prog.done, exams=_exams())
    return {
        "ok": True,
        "blocks": mapped["blocks"],
        "done": mapped["done"],
        "total": mapped["total"],
        "resume": pathway.resume_item(mapped),
        "gate": pathway.gate(mapped),
        # Las notas de exámenes para pintar el estado de cada bloque
        # (mejor nota, disponibilidad) sin un segundo request.
        "exams": _exams(),
        # El examen final no es un bloque, pero sí necesita su fila en el
        # camino (es lo que abre Analizar alertas): viaja aparte, con el
        # mismo shape que el `exam` de cada bloque.
        "final_exam": mapped["final_exam"],
    }


def api_training_step(payload):
    """
    Un paso del camino, con su contenido y SIN su clave.

    Un paso puede ser de varios tipos y cada uno trae lo suyo: una ficha
    trae su texto, un ejercicio delega en `track.public_view`, un drill
    trae señal y contexto, un caso de escalado trae el caso y los
    triggers posibles, y una regla o decisión de B6 trae su enunciado.
    """
    doc, ctx = _pathway()
    kind = (payload.get("kind") or "").strip().lower()
    step_id = (payload.get("id") or "").strip()
    prog = _progress()

    if kind == "card":
        card = pathway.find_card(step_id, doc)
        if not card:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.ficha", step_id=step_id)}
        # Leerla ES completarla: no hay nada que verificar en un texto.
        prog.record_card(step_id)
        return {"ok": True, "kind": "card",
                "card": {"id": card["id"], "title": card["title"],
                         "body": card["body"].strip(),
                         # "Para saber más" colapsable (A-32): el texto que
                         # mdBlock NO puede recibir como HTML — el
                         # <details> lo arma renderCard.
                         "more": (card.get("more") or "").strip(),
                         "takeaway": card.get("takeaway", ""),
                         # «Ver ejemplo» (C-join): datos inventados, ya
                         # en el idioma pedido (blocks.en.yaml).
                         "example": card.get("example")},
                "state": prog.card_state(step_id)}

    if kind == "exercise":
        return api_training_exercise(payload)

    if kind == "drill":
        found = next((d for d in ctx["drills"]["signals"]
                      if d["id"] == step_id), None)
        if not found:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.senal", step_id=step_id)}
        rubric = _matrix_rubric()
        state = prog.judgment_state(step_id)
        # Ya respondido: la mejor respuesta vuelve con su corrección, para
        # que «APROBADO» no aparezca al lado de un formulario vacío. La clave
        # ya se mostró al responder; corregir de nuevo la trae en el idioma
        # de ahora.
        best = _best_answer(state)
        last = None
        if best:
            score, notes = grade_drill(best, found["key"], rubric)
            last = {"answer": best, "score": score, "max": 100,
                    "notes": [{"area": a, "verdict": v, "text": t}
                              for a, v, t in notes],
                    "key": found["key"], "state": state}
        return {
            **({"last": last} if last else {}),
            "ok": True, "kind": "drill",
            "drill": {"id": found["id"], "signal": found["signal"].strip(),
                      "context": found["context"].strip()},
            "model": rubric["model"],
            "actions": sorted({a for row in rubric["matrix"].values()
                               for a in row.values()}),
            "action_guide": _action_guide(rubric),
            "decision_rules": _decision_rules(),
            "modifiers": rubric.get("modifiers", {}),
            "state": state,
        }

    if kind == "escalation":
        found = next((c for c in ctx["escalations"]["cases"]
                      if c["id"] == step_id), None)
        if not found:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.caso", step_id=step_id)}
        criteria = load_content_yaml(ROOT / "rubrics" / "escalation.yaml")
        state = prog.judgment_state(step_id)
        best = _best_answer(state)
        return {
            "ok": True, "kind": "escalation",
            "case": {"id": found["id"], "case": found["case"].strip()},
            # Los triggers posibles son material de referencia, no la clave:
            # saber que "credenciales privilegiadas" es un trigger no te dice
            # si ESTE caso lo cumple. Sin la lista, el ejercicio sería
            # adivinar vocabulario en vez de aplicar criterio.
            "triggers": [{"id": t["id"], "text": t["text"]}
                         for t in criteria["triggers"]],
            "decision_rules": _decision_rules(),
            "state": state,
            # Ya respondido: la mejor respuesta y su corrección (ver drill).
            **({"last": {"answer": best, "state": state,
                         **_escalation_result(found, best, criteria)}}
               if best else {}),
        }

    if kind == "simulation":
        found = next((s for s in ctx["simulations"]
                      if s["id"] == step_id), None)
        if not found:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.training.step.existe.situacion", step_id=step_id)}
        # Mezcladas, no en el orden del YAML: servirlas en el orden en
        # que se curan (relevantes primero, distractores después)
        # convertía "elegir las primeras 4, en orden" en una estrategia
        # ganadora sin leer la situación (hallazgo de la revisión final).
        shuffled = shuffled_options(step_id, found["options"], found["key"])
        state = prog.judgment_state(step_id)
        best = _best_answer(state)
        return {
            "ok": True, "kind": "simulation",
            "simulation": {
                "id": found["id"],
                "situation": found["situation"].strip(),
                "options": [{"id": o["id"], "label": o["label"]}
                            for o in shuffled],
            },
            "decision_rules": _decision_rules(),
            "state": state,
            # Ya respondida: el mejor orden y su corrección (ver drill).
            **({"last": {"answer": best, "state": state,
                         **_simulation_result(found, best["order"])}}
               if best and best.get("order") else {}),
        }

    if kind in ("rule", "decision"):
        # Ejercicios Sigma (B6): enunciado + andamiajes, SIN la clave.
        # La corrección (y la clave) la hace /api/training/rule y
        # /api/training/decision, después de que el alumno respondió.
        found, err = _sigma_step(step_id, kind)
        if err:
            return err
        scaffold = found.get("scaffold") or {}
        exercise = {
            "id": found["id"],
            "mode": found.get("mode"),
            "title": (found.get("title") or "").strip(),
            "brief": (found.get("brief") or "").strip(),
            "available": {
                "S1": bool((scaffold.get("S1") or "").strip()),
                "S2": bool(((scaffold.get("S2") or {}).get("template")
                            or "").strip()),
            },
        }
        # En un fix, broken_rule ES el enunciado: el alumno no puede
        # corregir lo que no ve (spec B6: síntoma público). La
        # reference_rule es la respuesta y jamás sale de acá.
        if found.get("broken_rule"):
            exercise["broken_rule"] = str(found["broken_rule"]).strip()
        return {"ok": True, "kind": kind, "exercise": exercise,
                "state": prog.judgment_state(step_id)}

    return {"ok": False,
            "error": i18n_msg.tr("srv.training.step.tipo.paso.desconocido", kind=kind, p2=', '.join(pathway.KINDS))}


def _escalation_result(found, answer, criteria):
    """Corrige un escalado: lo usan responder y reabrir, así se ve igual."""
    # `escalate.grade` devuelve sobre 40: es la parte A de §12.4, donde el
    # resto del puntaje son la calidad del handoff, que no se mide acá.
    score, notes = grade_escalation(answer, found["key"], criteria)
    return {"score": score, "max": 40,
            "notes": [{"area": a, "verdict": v, "text": t}
                      for a, v, t in notes],
            "key": found["key"]}


def _simulation_result(found, order):
    """Corrige una simulación: lo usan responder y reabrir."""
    labels = {o["id"]: o["label"] for o in found["options"]}
    result = grade_simulation(order, found["key"], labels)
    return {"score": result["score"], "max": 100,
            "notes": [{"area": a, "verdict": v, "text": t}
                      for a, v, t in result["notes"]],
            "breakdown": result["breakdown"], "picks": result["picks"],
            "key": found["key"]}


def _best_answer(state):
    """La mejor respuesta guardada de un paso de criterio, o None."""
    return (state.get("detail") or {}).get("answer")


def api_training_judge(payload):
    """
    Corrige un paso de criterio (bloque 4) y AHORA sí devuelve la clave.

    La corrección la hacen `drill.grade` y `escalate.grade` — los mismos
    módulos que usa la CLI. Reimplementarlo acá significaría que el día que
    cambie un criterio, la CLI y la consola califican distinto y el alumno no
    sabe a cuál creerle.
    """
    _, ctx = _pathway()
    kind = (payload.get("kind") or "").strip().lower()
    step_id = (payload.get("id") or "").strip()
    prog = _progress()

    if kind == "drill":
        found = next((d for d in ctx["drills"]["signals"]
                      if d["id"] == step_id), None)
        if not found:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.senal", step_id=step_id)}

        answer = {
            "confidence": (payload.get("confidence") or "").strip().lower(),
            "precision": (payload.get("precision") or "").strip().lower(),
            "action": (payload.get("action") or "").strip(),
            "error_cost": (payload.get("error_cost") or "").strip(),
        }
        rubric = _matrix_rubric()
        levels = rubric["model"]["confidence"]["levels"]
        for field in ("confidence", "precision"):
            if answer[field] not in levels:
                return {"ok": False,
                        "error": i18n_msg.tr("srv.drill.answer.tiene.que.ser", field=field, p2=', '.join(levels))}
        if not answer["action"]:
            return {"ok": False, "error": i18n_msg.tr("srv.drill.answer.elegi.una.accion")}
        if len(answer["error_cost"]) < 20:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.drill.answer.falta.costo.del")}

        score, notes = grade_drill(answer, found["key"], rubric)
        state = prog.record_judgment(step_id, score, 100, {"answer": answer})
        return {"ok": True, "kind": "drill", "id": step_id,
                "score": score, "max": 100,
                "notes": [{"area": a, "verdict": v, "text": t}
                          for a, v, t in notes],
                "key": found["key"], "state": state}

    if kind == "escalation":
        found = next((c for c in ctx["escalations"]["cases"]
                      if c["id"] == step_id), None)
        if not found:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.caso", step_id=step_id)}

        if "escalate" not in payload:
            return {"ok": False, "error": i18n_msg.tr("srv.training.judge.escalas.falta.decision")}

        answer = {
            "escalate": bool(payload.get("escalate")),
            "triggers": [t for t in (payload.get("triggers") or [])
                         if isinstance(t, str)],
        }
        criteria = load_content_yaml(ROOT / "rubrics" / "escalation.yaml")
        res = _escalation_result(found, answer, criteria)
        state = prog.record_judgment(step_id, res["score"], 40,
                                     {"answer": answer})
        return {"ok": True, "kind": "escalation", "id": step_id,
                **res, "state": state}

    if kind == "simulation":
        found = next((s for s in ctx["simulations"]
                      if s["id"] == step_id), None)
        if not found:
            return {"ok": False, "error": i18n_msg.tr("srv.training.step.existe.situacion", step_id=step_id)}

        order = payload.get("order")
        if (not isinstance(order, list) or len(order) != 4
                or not all(isinstance(o, str) for o in order)):
            return {"ok": False,
                    "error": i18n_msg.tr("srv.training.judge.elegi.exactamente.pasos")}
        if len(set(order)) != len(order):
            return {"ok": False,
                    "error": i18n_msg.tr("srv.training.judge.hay.paso.repetido")}
        valid_ids = {o["id"] for o in found["options"]}
        bad = [o for o in order if o not in valid_ids]
        if bad:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.training.judge.una.opcion.esta", p1=bad[0])}

        res = _simulation_result(found, order)
        state = prog.record_judgment(step_id, res["score"], 100,
                                      {"answer": {"order": order}})
        return {"ok": True, "kind": "simulation", "id": step_id,
                **res, "state": state}

    return {"ok": False,
            "error": i18n_msg.tr("srv.training.judge.solo.los.pasos")}


def api_training_events(payload):
    """
    Eventos de ejemplo de un ejercicio de regla, para mirar antes de
    escribirla. Sin marcas: `sigma_steps.sample_events` arma cada fila
    solo con los campos que una regla puede usar.
    """
    found, err = _sigma_step((payload.get("id") or "").strip(), "rule")
    if err:
        return err
    return {"ok": True, "groups": sigma_steps.sample_events(found)}


def api_training_rule(payload):
    """
    Corrige una regla de B6 con ejecución doble: contra el ataque (TP)
    y contra el corpus benigno (FP).

    La corrección la hace `sigma_steps.grade_rule` — el mismo motor que
    usa la CLI y la pista de entrenamiento — así que la consola nunca
    juzga distinto que el resto del producto. El umbral es `max_fp` del
    EJERCICIO, no el límite global de despliegue.

    Devuelve 100 o 0 (pasó / no pasó): en una regla no hay punto
    parcial, hay medición. SigmaError y QueryError (columna inexistente
    en `Hashes`) vuelven `kind: sigma` con el mensaje del compilador —
    es un error de formato del texto, no un error del servidor.
    """
    step_id = (payload.get("id") or "").strip()
    found, err = _sigma_step(step_id, "rule")
    if err:
        return err

    text = payload.get("rule")
    if not isinstance(text, str):
        text = "" if text is None else str(text)

    try:
        result = sigma_steps.grade_rule(found, text, _training_stack(payload))
    except (SigmaError, QueryError) as e:
        return {"ok": False, "error": str(e), "kind": "sigma"}

    state = _progress().record_judgment(
        step_id, 100 if result["passed"] else 0, 100,
        {"rule": text, "stack": _training_stack(payload)})
    # El teach ("por qué esta condición y no otra") explica la solución:
    # sale recién al APROBAR. Con una regla que no pasa regalaría la
    # referencia, y la regla no tiene otro escalón que S1/S2.
    teach = (found.get("teach") or "").strip() if result["passed"] else ""
    return {"ok": True, "kind": "rule", "result": result, "state": state,
            "teach": teach}


def api_training_decision(payload):
    """
    Corrige una decisión de B6: ¿detection, block, hunt o monitor?

    Acción correcta vale 60, justificación con al menos la mitad de los
    grupos de sinónimos vale 40 (spec B6 D6). La clave — acción y
    keywords — sale recién en ESTA respuesta, igual que en drill y
    escalado.

    ValueError de la justificación corta -> 400: es la traducción del
    contrato `grade_decision`, igual que `error_cost` en los drills.
    """
    step_id = (payload.get("id") or "").strip()
    found, err = _sigma_step(step_id, "decision")
    if err:
        return err

    action = (payload.get("action") or "").strip()
    if action not in sigma_steps.ACTIONS:
        return {"ok": False,
                "error": i18n_msg.tr("srv.training.decision.accion.tiene.que", p1=', '.join(sigma_steps.ACTIONS)),
                "__status__": 400}
    justification = payload.get("justification")
    if justification is None:
        justification = ""

    try:
        otro = _en_otro_idioma(lambda: sigma_steps.find(
            sigma_steps.load()["exercises"], step_id))
        score, notes = sigma_steps.grade_decision(found, action,
                                                  justification, otro)
    except ValueError as e:
        return {"ok": False, "error": str(e), "__status__": 400}

    state = _progress().record_judgment(
        step_id, score, 100,
        {"action": action, "justification": str(justification)})
    return {"ok": True, "kind": "decision", "id": step_id,
            "score": score, "max": 100,
            "notes": [{"area": a, "verdict": v, "text": t}
                      for a, v, t in notes],
            "key": found.get("key"),
            **sigma_steps.decision_feedback(found, justification, otro),
            # Junto con la clave: la acción correcta ya sale en esta
            # respuesta, así que el porqué también.
            "teach": (found.get("teach") or "").strip(),
            "state": state}


def api_training_reference(_payload):
    """
    La referencia de Event IDs (§3.5), consultable desde cualquier pantalla.

    No es la clave de nada: son hechos documentados por Microsoft. Va entera.
    """
    doc = pathway.load_event_ids()
    return {"ok": True, "reference": doc["reference"]}


def api_training_atomics(_payload):
    """
    Atomic Red Team: de la técnica al comando real que la produce.

    Tampoco es clave de nada: son comandos públicos de un repositorio MIT.
    Va entero, igual que la referencia de Event IDs.
    """
    doc = pathway.load_atomic_tests()
    return {"ok": True, "reference": doc["reference"]}


def api_training_telemetry(_payload):
    """
    DetectionLab: de dónde sale cada log y por qué a veces no está.

    Arquitectura pública (DetectionLab, MIT), no clave de nada. Va entera.
    """
    doc = pathway.load_telemetry_architecture()
    return {"ok": True, "reference": doc["reference"]}


def api_training_forensics(_payload):
    """
    Velociraptor: cuando el log no alcanza, hay que ir a preguntarle al
    endpoint. Arquitectura pública (Velocidex, AGPLv3), no clave de nada.
    """
    doc = pathway.load_forensic_triage()
    return {"ok": True, "reference": doc["reference"]}


def api_training_sysmon(_payload):
    """
    Sysmon explicado en sí mismo: catálogo completo de Event IDs + fichas
    en profundidad. Documentación pública de Microsoft, no clave de nada.
    """
    doc = pathway.load_sysmon_reference()
    return {"ok": True, "reference": doc["reference"]}


def api_training_powershell(_payload):
    """
    PowerShell para SOC: triage en el endpoint + lectura de comandos
    ofuscados. Referencia pública (Microsoft Learn), no clave de nada.
    """
    doc = pathway.load_powershell_triage()
    return {"ok": True, "reference": doc["reference"]}


def api_training_fields(_payload):
    """
    Catálogo "Campos del lab": qué columna tiene cada tabla, en KQL y SPL.

    Derivado de schema/mappings/*.yaml (blocks.load_lab_fields) — los
    nombres de columna son documentación del esquema, lo contrario que la
    respuesta de un ejercicio: verlos ANTES de escribir la query es el
    punto del bloque 1, y por eso viven acá y no en el `requires:`. Sin
    datos de escenarios: solo el esquema que ya usa el motor.
    """
    return {"ok": True, "fields": pathway.load_lab_fields()}


# ── Organización ACME / Endpoint Security (SPEC-v2.5-EDR.md §4) ────────
#
# edr.py nunca lee events.yaml/noise.yaml directo — recibe el QueryEngine
# que LAB.engine(stack) ya construyó y corre queries reales sobre él. El
# containment persiste en la sesión, igual que el ticket.

def api_edr_devices(_payload):
    """
    Todos los dispositivos de ACME, agrupados por departamento.

    Vía el motor de queries — edr.py nunca lee events.yaml/noise.yaml
    directo. Ver SPEC-v2.5-EDR.md §4.
    """
    config = LAB.config
    engine = LAB.engine(config["stack"])
    session = LAB.load_session()
    devices = edr.list_devices(engine)
    for d in devices:
        d["contained"] = edr.is_contained(session, d["hostname"])
    return {"ok": True, "devices": devices}


def api_edr_device(payload):
    """
    La ficha completa de un dispositivo: las cuatro pestañas + si está
    contenido.
    """
    hostname = (payload.get("hostname") or "").strip()
    if not hostname:
        return {"ok": False, "error": i18n_msg.tr("srv.edr.device.falta.hostname.del")}

    config = LAB.config
    engine = LAB.engine(config["stack"])

    processes = edr.device_activity(engine, hostname, "processes")
    if processes is None:
        return {"ok": False,
                "error": i18n_msg.tr("srv.edr.device.existe.ningun.dispositivo", hostname=hostname)}

    session = LAB.load_session()
    return {
        "ok": True,
        "device": {
            "hostname": hostname,
            "department": edr.department_for(hostname),
            "contained": edr.is_contained(session, hostname),
            "processes": processes,
            "network": edr.device_activity(engine, hostname, "network"),
            "terminal": edr.device_activity(engine, hostname, "terminal"),
            "browser": edr.device_activity(engine, hostname, "browser"),
        },
    }


def api_edr_containment(payload):
    """
    Aislar o des-aislar un dispositivo. Acción real: el estado persiste en
    la sesión (§4.4 del spec). Idempotente — ver edr.set_containment.
    """
    hostname = (payload.get("hostname") or "").strip()
    if not hostname:
        return {"ok": False, "error": i18n_msg.tr("srv.edr.device.falta.hostname.del")}

    config = LAB.config
    engine = LAB.engine(config["stack"])
    if edr.device_activity(engine, hostname, "processes") is None:
        return {"ok": False,
                "error": i18n_msg.tr("srv.edr.device.existe.ningun.dispositivo", hostname=hostname)}

    contained = bool(payload.get("contained"))

    session = LAB.load_session()
    edr.set_containment(session, hostname, contained)
    LAB.save_session(session)

    return {"ok": True, "contained": contained}


# ── Log Management (SPEC-v2.5-EDR.md §3) ───────────────────────────────
#
# Point-and-click NO es un segundo motor: arma el mismo AST que ya corre
# KQL/SPL (engine/logmgmt.py) y lo ejecuta con QueryEngine.run_ast(). Una
# búsqueda por point-and-click cuenta en session["queries"] igual que una
# escrita a mano (decisión de diseño, 2026-10-13) — con "built_via" en vez
# de "query" como marca de cómo se armó.

def api_logmgmt_sources(_payload):
    """Las tablas disponibles, para el desplegable de fuente."""
    config = LAB.config
    engine = LAB.engine(config["stack"])
    return {"ok": True, "sources": engine.available_sources()}


def api_logmgmt_fields(payload):
    """
    Las columnas de una tabla, para el desplegable de campo. Mismo truco
    que ya usa executor.py para table_schema: unir las columnas de las
    primeras 50 filas ya renderizadas, no solo la primera -- una tabla
    puede mezclar tipos de evento (ej. DeviceNetworkEvents mezcla
    conexiones reales y respuestas DNS, distinguidas por ActionType), y
    la primera fila sola puede no traer todas las columnas reales
    (hallado en la revisión final de este plan: DeviceNetworkEvents[0]
    en SC-001 es justo una DNS, sin RemotePort/Protocol/SentBytes).
    """
    source = (payload.get("source") or "").strip()
    if not source:
        return {"ok": False, "error": i18n_msg.tr("srv.logmgmt.fields.falta.nombre.fuente")}

    config = LAB.config
    engine = LAB.engine(config["stack"])
    try:
        rows = engine.rows_for_source(source)
    except SchemaError as e:
        return {"ok": False, "error": str(e)}

    fields = set()
    for r in rows[:50]:
        fields.update(r.keys())
    return {"ok": True, "fields": sorted(fields)}


def api_logmgmt_run(payload):
    """Corre los filtros point-and-click. Misma forma de respuesta que api_query."""
    source = (payload.get("source") or "").strip()
    filters = payload.get("filters") or []
    if not source:
        return {"ok": False, "error": i18n_msg.tr("srv.logmgmt.fields.falta.nombre.fuente")}

    config = LAB.config
    engine = LAB.engine(config["stack"])

    session = LAB.load_session()
    if session["started"] is None:
        session["started"] = datetime.now(timezone.utc).isoformat(
            timespec="seconds")
    # "query" también se guarda, con el mismo texto KQL equivalente que el
    # preview del frontend. Sin esto, cualquier consumidor de
    # session["queries"] que no sabe de "built_via" -- publish_case /
    # build_notebook, tracker.query_fluency, play.show_history -- revienta
    # con un KeyError apenas se usa Log Management una vez (hallado en la
    # revisión final de este plan).
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "built_via": "point_and_click", "source": source,
             "filters": filters,
             "query": logmgmt.describe(source, filters), "stack": config["stack"]}

    try:
        result = logmgmt.run(engine, source, filters)
    except (SchemaError, ValueError) as e:
        entry["error"] = str(e).splitlines()[0]
        entry["rows"] = None
        session["queries"].append(entry)
        LAB.save_session(session)
        return {"ok": False, "error": str(e)}

    entry["rows"] = result.count
    session["queries"].append(entry)
    LAB.save_session(session)

    rows = result.rows[:500]
    return {
        "ok": True,
        "columns": result.columns,
        "rows": rows,
        "count": result.count,
        "shown": len(rows),
        "truncated": result.truncated,
    }


def api_threat_intel_lookup(payload):
    value = (payload.get("value") or "").strip()
    if not value:
        return {"ok": False, "error": i18n_msg.tr("srv.threat.intel.lookup.falta.indicador.buscar")}
    detected_type = threat_intel.detect_type(value)
    match = threat_intel.lookup(value)
    if match:
        resp = {"ok": True, "found": True, "type": match["type"],
                "source": match["source"]}
        # F14 (2026-11-15): de qué feed salió el match -- "curado"
        # (lista curada) o "urlhaus" (snapshot local). Lo usa la tarjeta
        # para mostrar de dónde viene el indicador.
        if "feed" in match:
            resp["feed"] = match["feed"]
        # B (2026-11-15): los 3 IOCs del caso vuelven SIN `report` (el
        # viejo apuntaba al generador del caso = leak). La clave solo
        # viaja si existe -- nunca como null/vacío.
        if "report" in match:
            resp["report"] = match["report"]
        # F13 (2026-11-15): URL del informe para el DATA SOURCE
        # clickeable. Los IOC de caso no traen report → tampoco esta
        # clave → la tarjeta queda sin link.
        report_url = threat_intel.report_url(match)
        # F14: un match del snapshot linkea la PÁGINA de urlhaus (segura
        # de abrir, describe el indicador) -- nunca el indicador mismo.
        if not report_url and match.get("feed") == "urlhaus":
            ref = match.get("reference")
            if isinstance(ref, str) and ref.startswith(
                    "https://urlhaus.abuse.ch/"):
                report_url = ref
            else:
                # 2026-11-22: los hashes del snapshot no traen
                # `reference` (los payloads de la API no la aportan) y su
                # tarjeta quedaba sin link. Caemos a la URL de BÚSQUEDA
                # de urlhaus (página segura que describe el indicador).
                # Sólo para feed urlhaus: los IOC de caso (curated, sin
                # report) siguen sin link (B).
                report_url = ("https://urlhaus.abuse.ch/search/?search="
                              + quote(str(match.get("value", ""))))
        if report_url:
            resp["report_url"] = report_url
        if isinstance(match.get("tags"), list):
            resp["tags"] = match["tags"]
        if isinstance(match.get("signature"), str):
            resp["signature"] = match["signature"]
        return resp
    return {"ok": True, "found": False, "type": detected_type}


def api_email_inbox(payload):
    session = LAB.load_session()
    deleted = set(session.get("email_deleted", []))
    inbox = email_security.load_inbox()
    inbox = [e for e in inbox if e["id"] not in deleted]
    inbox = email_security.filter_inbox(
        inbox,
        sender=(payload.get("sender") or "").strip() or None,
        recipient=(payload.get("recipient") or "").strip() or None,
    )
    return {"ok": True, "emails": [email_security.public_view(e) for e in inbox]}


def api_email_delete(payload):
    email_id = (payload.get("id") or "").strip()
    if not email_id:
        return {"ok": False, "error": i18n_msg.tr("srv.email.delete.falta.del.correo")}
    inbox_ids = {e["id"] for e in email_security.load_inbox()}
    if email_id not in inbox_ids:
        return {"ok": False, "error": i18n_msg.tr("srv.email.delete.existe.correo.con", email_id=repr(email_id))}
    session = LAB.load_session()
    deleted = session.setdefault("email_deleted", [])
    if email_id not in deleted:
        deleted.append(email_id)
    LAB.save_session(session)
    return {"ok": True, "deleted_ids": deleted}


def api_email_restore(_payload):
    """
    Deshace TODAS las eliminaciones de Email Security sin tocar nada más
    de la sesión del caso. Antes de esto, la única forma de recuperar un
    correo eliminado era play.py --reset, que borra queries/timeline/
    ticket junto con todo -- un costo real para repetir el ejercicio de
    phishing (hallado en la revisión final de este plan).
    """
    session = LAB.load_session()
    session["email_deleted"] = []
    LAB.save_session(session)
    return {"ok": True, "deleted_ids": []}


def api_options_ai_status(_payload):
    """
    Solo-lectura. Nunca devuelve la key completa -- `ai_credentials.status`
    ya la enmascara antes de que esto exista. Si algún día se filtra una
    key entera por HTTP, es un bug de ESTA función (o de `mask`), no del
    frontend que la muestra.
    """
    return {"ok": True, "providers": ai_credentials.status(PROGRESS)}


def api_options_ai_save(payload):
    provider = (payload.get("provider") or "").strip()
    if provider not in ai_credentials.PROVIDERS:
        return {"ok": False,
                "error": i18n_msg.tr("srv.options.ai.save.proveedor.desconocido", provider=repr(provider))}
    key = payload.get("key") or ""
    ai_credentials.save_key(PROGRESS, provider, key)
    return {"ok": True, "providers": ai_credentials.status(PROGRESS)}


# ── Respaldo del progreso: exportar / importar un .zip (versión móvil) ──
# Tope del base64 que se acepta ANTES de decodificar: 28 MiB de base64 son
# ~21 MB de zip, justo sobre MAX_TOTAL_BYTES (20 MB) de progress_bundle.
MAX_IMPORT_B64 = 28 * 1024 * 1024
# Tope de CUALQUIER body POST (do_POST lo corta antes de leerlo): el import
# más el JSON que lo envuelve.
MAX_BODY_BYTES = MAX_IMPORT_B64 + 1024 * 1024


def _platform_label(platform=None, env=None, prefix=None):
    """Plataforma que se anota en el manifest del respaldo. Termux reporta
    `linux`: se distingue por TERMUX_VERSION o por el prefix de Python."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    prefix = sys.prefix if prefix is None else prefix
    if platform.startswith("linux") and (
            "TERMUX_VERSION" in env or "com.termux" in prefix):
        return "android"
    if platform == "win32":
        return "windows"
    return platform


def _zip_from_payload(payload):
    """(bytes, None) o (None, respuesta de error). Un `zip_b64` demasiado
    largo es 413 y NO se decodifica; uno ilegible es ok: false."""
    raw = payload.get("zip_b64")
    if not isinstance(raw, str) or not raw:
        return None, {"ok": False, "error": i18n_msg.tr("srv.zip.from.payload.falta.archivo.zip")}
    if len(raw) > MAX_IMPORT_B64:
        return None, {"ok": False, "error": i18n_msg.tr("srv.zip.from.payload.archivo.demasiado.grande"),
                      "__status__": 413}
    try:
        return base64.b64decode(raw, validate=True), None
    except (binascii.Error, ValueError):
        return None, {"ok": False,
                      "error": i18n_msg.tr("srv.zip.from.payload.archivo.pudo.leer")}


def api_progress_export(_payload):
    """Arma el .zip con el progreso actual (nunca las API keys). No escribe
    nada: va en READ_ONLY."""
    try:
        filename, data = progress_bundle.build_bundle(
            PROGRESS, _platform_label())
    except progress_bundle.BundleError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "filename": filename,
            "zip_b64": base64.b64encode(data).decode("ascii")}


_SCENARIO_ID_RE = re.compile(r"SC-\d{3}")


def _bundle_scenario_error(data):
    """None si el `current-scenario.json` del zip (si trae uno) es del
    mismo formato que lee `current_scenario.read` y apunta a un caso que
    existe en esta versión; si no, el mensaje. Sólo lista nombres de
    carpeta de scenarios/ (nunca abre un archivo del caso). Un zip que no
    valida se deja pasar: lo rechaza progress_bundle con su propio error."""
    try:
        raw = progress_bundle._validate(data)["files"].get(
            current_scenario.POINTER_NAME)
    except progress_bundle.BundleError:
        return None
    if raw is None:
        return None
    try:
        pointer = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        pointer = None
    if not isinstance(pointer, dict):
        return "El respaldo trae un puntero de caso con formato inválido."
    sid = pointer.get("scenario")
    if sid is None:
        return None            # "sin caso": read() devuelve None y Lab usa SC-001
    if not isinstance(sid, str) or _SCENARIO_ID_RE.fullmatch(sid) is None:
        return "El respaldo trae un puntero de caso con formato inválido."
    if not any(SCENARIOS_DIR.glob(f"{sid}-*")):
        return ("El respaldo apunta a un caso que no existe en esta versión: "
                "actualizá la app (al abrirla te ofrece la versión nueva).")
    return None


def api_progress_inspect(payload):
    """Resumen de un .zip sin escribir nada (la pantalla de confirmación)."""
    data, err = _zip_from_payload(payload)
    if err is not None:
        return err
    err = _bundle_scenario_error(data)
    if err is not None:
        return {"ok": False, "error": err}
    try:
        return {"ok": True, "summary": progress_bundle.inspect_bundle(data)}
    except progress_bundle.BundleError as e:
        return {"ok": False, "error": str(e)}


def api_progress_import(payload):
    """Reemplaza el progreso por el del .zip (con backup previo). Exige
    `confirm: true` literal: un import es destructivo. El escenario activo
    se lee del disco en cada request, así que no hay caché que limpiar."""
    if payload.get("confirm") is not True:
        return {"ok": False, "error": i18n_msg.tr("srv.progress.import.falta.confirmar")}
    data, err = _zip_from_payload(payload)
    if err is not None:
        return err
    err = _bundle_scenario_error(data)
    if err is not None:
        return {"ok": False, "error": err}
    try:
        result = progress_bundle.apply_bundle(
            PROGRESS, data, PROGRESS.parent / "backups")
    except progress_bundle.BundleError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, **result}


# ── Actualizar desde la app (spec 2026-12-15) ─────────────────────────
# `console/app_update.py` habla con git; acá sólo se exponen sus tres
# endpoints, se serializa el "Actualizar" y se reinicia el proceso.
#
#   /api/update/status  {"fetch": false?}  estado + `seen` + `pending_notes`
#   /api/update/apply   {discard_local?}   avance rápido + reinicio
#   /api/update/seen    {"version": int}   última versión de notas vista
#
# Ninguna está en ANALYSIS_GATED (actualizar no depende del progreso).
#
# SOC_UPDATE_RESTART=auto fuerza el auto-reinicio en Windows, donde por
# defecto la respuesta es "manual" (os.execv en consola de Windows lanza un
# proceso nuevo y suelta el viejo: la terminal queda mezclada). Existe para
# poder verificar el camino `auto` en una máquina Windows; no es una opción
# de la UI.
REPO = ROOT
UPDATER = None            # None = el módulo real (app_update); un test inyecta un doble
BOUND_HOST = DEFAULT_HOST  # lo fija main(): apply sólo si escucha en loopback
HTTPD = None              # lo fija main(): el servidor que hay que bajar para reiniciar
RESTART_HOOK = None       # un test lo reemplaza: se llama en vez de reiniciar de verdad
_UPDATE_LOCK = threading.Lock()
_RESTART = {"requested": False, "thread": None}
# Identifica a ESTE proceso: tras actualizar, el cliente sabe que el server es
# otro (reinició) cuando el boot_id cambia, aunque la versión ya coincida.
BOOT_ID = secrets.token_hex(8)


def _restart_hint(platform=None):
    """Qué hacer para volver a abrir la app si no vuelve sola (texto para
    quien juega). En Android el server corre en segundo plano: no hay una
    terminal donde apretar Ctrl+C."""
    if _platform_label(platform) == "android":
        return "Tocá el atajo start-soc.sh del widget de Termux."
    return "Cerralo (Ctrl+C) y abrilo de nuevo con: python console/server.py"


def _updater():
    return UPDATER if UPDATER is not None else app_update


def _app_version_path():
    # progress/ (raíz), NO progress/<usuario>/: lo que viaja en el export es
    # el progreso del analista, esto es estado de la instalación.
    return PROGRESS.parent / "app-version.json"


def _seen_version():
    """Última versión de novedades vista; 0 si no hay archivo o está roto."""
    try:
        data = json.loads(_app_version_path().read_text(encoding="utf-8"))
        v = data.get("seen") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return 0
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _seed_seen_if_fresh():
    """Instalación nueva (sin app-version.json y sin ningún archivo de
    progreso): se da por vistas las Novedades de la versión que trae, así
    quien recién clonó no lee "después de actualizar…" sin haber actualizado
    nada. Quien viene de una versión anterior al aviso SÍ tiene progreso y
    sigue viendo las notas pendientes. True si sembró."""
    try:
        if _app_version_path().exists():
            return False
        if PROGRESS.exists() and any(f.is_file() for f in PROGRESS.rglob("*")):
            return False
        v = app_update.local_version(REPO)
        if v <= 0:
            return False
        _write_atomic(_app_version_path(), json.dumps({"seen": v}))
        return True
    except OSError:
        return False


def _is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _restart_mode():
    if os.name == "nt" and os.environ.get("SOC_UPDATE_RESTART") != "auto":
        return "manual"
    return "auto"


def _self_argv():
    """Cómo se lanzó este proceso, con los flags del intérprete (-X utf8):
    `sys.orig_argv` (Python 3.10+) los conserva, `sys.argv` no."""
    orig = getattr(sys, "orig_argv", None)
    if orig:
        return [sys.executable] + list(orig[1:])
    return [sys.executable] + sys.argv


def _exec_self():
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, _self_argv())


def _restart_worker(httpd):
    # shutdown() espera a que serve_forever termine la request en curso (la
    # que está respondiendo "ok"); server_close() libera el puerto ANTES del
    # exec, si no el proceso nuevo no podría hacer bind.
    try:
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
    finally:
        _exec_self()


def _schedule_restart():
    if RESTART_HOOK is not None:
        RESTART_HOOK()
        return
    t = threading.Thread(target=_restart_worker, args=(HTTPD,),
                         name="soc-restart")
    _RESTART["thread"] = t
    t.start()


# `git fetch` puede tardar (WiFi sin internet, datos débiles) y este server
# atiende una request a la vez: corre en un hilo de fondo y `status` responde
# siempre rápido, con `checking: true` mientras el hilo no terminó.
FETCH_TIMEOUT = 60.0      # el fetch corre fuera del camino de las requests
CHECK_FRESH_SECS = 30.0   # cuánto vale el resultado de un chequeo ya hecho
_CHECK = {"thread": None, "result": None, "done_at": 0.0}
_CHECK_LOCK = threading.Lock()


def _check_worker():
    try:
        res = dict(_updater().status(REPO, fetch=True, timeout=FETCH_TIMEOUT))
    except Exception:  # noqa: BLE001  (el actualizador no lanza; un doble sí)
        res = {"state": "no_aplica", "version": app_update.local_version(REPO),
               "remote_version": None, "notes": [], "changed": [],
               "changed_more": 0, "why": app_update.WHY_NO_APLICA}
    with _CHECK_LOCK:
        _CHECK["result"] = res
        _CHECK["done_at"] = time.monotonic()


def _check_is_running():
    t = _CHECK["thread"]
    return t is not None and t.is_alive()


def api_update_status(payload):
    """Estado de la actualización + lo que el overlay «Novedades» necesita.
    Nunca espera a la red: la primera llamada con fetch arranca el chequeo en
    un hilo y devuelve el estado local con `checking: true`; el cliente vuelve
    a preguntar hasta que `checking` sea false. `fetch: false` no va a la red
    (el sondeo posterior al reinicio, o una apertura ya consultada).
    Nunca hay dos fetch a la vez."""
    want_net = payload.get("fetch") is not False
    st = dict(_updater().status(REPO, fetch=False))
    checking = False
    with _CHECK_LOCK:
        if _check_is_running():
            checking = True
        elif want_net and st.get("state") != "no_aplica":
            fresh = (_CHECK["result"] is not None
                     and time.monotonic() - _CHECK["done_at"] < CHECK_FRESH_SECS)
            if fresh:
                st = dict(_CHECK["result"])
            else:
                _CHECK["result"] = None
                t = threading.Thread(target=_check_worker, daemon=True,
                                     name="soc-update-check")
                _CHECK["thread"] = t
                t.start()
                checking = True
    app_update.localizar(st)
    st["checking"] = checking
    st["boot_id"] = BOOT_ID
    st["restart_hint"] = _restart_hint()
    seen = _seen_version()
    st["seen"] = seen
    st["pending_notes"] = app_update.notes_since(REPO, seen)
    return st


def api_update_apply(payload):
    if not _is_loopback(BOUND_HOST):
        return {"ok": False, "state": "no_aplica",
                "version": app_update.local_version(REPO),
                "error": i18n_msg.tr("srv.update.apply.por.seguridad.app"),
                "restart": "manual", "boot_id": BOOT_ID,
                "restart_hint": _restart_hint()}
    # Un solo merge aunque el botón se toque dos veces: una llamada
    # concurrente, o posterior a un reinicio ya pedido, no hace nada.
    if not _UPDATE_LOCK.acquire(blocking=False):
        return {"ok": False, "busy": True,
                "error": i18n_msg.tr("srv.update.apply.esta.actualizando")}
    try:
        if _RESTART["requested"]:
            return {"ok": False, "busy": True,
                    "error": i18n_msg.tr("srv.update.apply.esta.actualizando")}
        # Estricto como `seen`: solo el bool `true` descarta cambios locales
        # (se guardan aparte con git stash); "true", 1 o ausente = False.
        result = dict(_updater().apply(
            REPO, discard_local=payload.get("discard_local") is True))
        app_update.localizar(result)
        with _CHECK_LOCK:
            _CHECK["result"] = None      # el estado cambió: no servir el viejo
        mode = _restart_mode()
        result["restart"] = mode
        result["boot_id"] = BOOT_ID
        result["restart_hint"] = _restart_hint()
        if result.get("ok") and mode == "auto":
            _RESTART["requested"] = True
            _schedule_restart()
        return result
    finally:
        _UPDATE_LOCK.release()


def api_update_seen(payload):
    v = payload.get("version")
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        return {"__status__": 400, "ok": False,
                "error": i18n_msg.tr("srv.update.seen.version.tiene.que")}
    v = max(v, _seen_version())          # nunca retrocede
    _write_atomic(_app_version_path(), json.dumps({"seen": v}))
    return {"ok": True, "seen": v}


# ── Profesor de IA -- chat EN VIVO (Slice 1, spec §12) ────────────────
TEACHER_MAX_QUESTION_LEN = 2000

# Memoria DENTRO del chat abierto (no un perfil que persista entre
# sesiones -- eso es otra feature, sin diseñar). Acotado para no inflar
# sin límite el prompt de cada pregunta nueva.
TEACHER_HISTORY_TURNS = 6


def _current_case_report() -> str | None:
    """Informe del escenario ACTUAL si existe — el ÚNICO dato de un
    caso que puede entrar al prompt del profesor (spec §4/§13.2: lo
    escribió el propio alumno y no es la clave de corrección). Quien
    llama decide cuándo usarlo (modo post-cierre); acá no se lee
    ningún dataset ni `answer-key.yaml`."""
    report = LAB.report_path()
    if not report.exists():
        return None
    try:
        return report.read_text(encoding="utf-8")
    except OSError:
        return None


def _case_context(sid):
    """Contexto de REVISIÓN (spec 2026-12-13 §3/§4): el informe que el
    propio alumno escribió + SÓLO números de la evaluación. Nunca el texto
    de evaluación, nunca datasets ni la clave -- este helper sólo abre
    progress/<perfil>/.

    `UnicodeDecodeError` va en los dos except porque NO es `OSError`
    (es `ValueError`): el mismo hallazgo que la revisión del Task 1 en
    `_reviewable_cases` -- un archivo corrupto acá degradaría a None con
    causa nombrada, nunca a un 500."""
    report = PROGRESS / f"informe-{sid}.md"
    if not report.exists():
        return None
    try:
        text = report.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    parts = [text]
    ev_path = PROGRESS / f"evaluacion-{sid}.md"
    if ev_path.exists():
        try:
            parsed = tracker.parse_evaluation(
                ev_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            parsed = {}
        if parsed.get("total") is not None:
            dims = ", ".join(
                f"{evaluator_narrative.DIMENSION_LABELS.get(d, d)} {s}/{w}"
                for d, (s, w) in (parsed.get("scores") or {}).items())
            line = (f"Nota de la evaluación (sólo números): total "
                    f"{parsed['total']}/100 — banda "
                    f"{parsed.get('band') or 's/informar'}")
            if dims:
                line += f". Por dimensión: {dims}"
            parts.append(line + ".")
    return "\n\n".join(parts)


def api_teacher_ask(payload):
    question_raw = payload.get("question")
    if not isinstance(question_raw, str):
        return {"ok": False, "error": i18n_msg.tr("srv.teacher.ask.escribi.una.pregunta")}
    question = question_raw.strip()
    if len(question) > TEACHER_MAX_QUESTION_LEN:
        return {"ok": False,
                "error": i18n_msg.tr("srv.teacher.ask.pregunta.demasiado.larga", TEACHER_MAX_QUESTION_LEN=TEACHER_MAX_QUESTION_LEN)}
    session = LAB.load_session()
    # Revisión de un caso cerrado (spec 2026-12-13 §4): `review_sid` en
    # el payload pide el contexto de UN caso ya cerrado. La validación
    # re-escanea _reviewable_cases() en CADA request (un informe borrado
    # deja de estar disponible al instante) y, si pasa, el contexto de
    # REVISIÓN tiene precedencia sobre el modo post-cierre de abajo.
    review_sid = payload.get("review_sid")
    if review_sid is not None:
        sid_ok = (isinstance(review_sid, str)
                  and re.fullmatch(r"SC-\d{3}", review_sid)
                  and any(c["sid"] == review_sid
                          for c in _reviewable_cases()))
        if not sid_ok:
            return {"ok": False,
                    "error": i18n_msg.tr("srv.teacher.ask.caso.esta.disponible", review_sid=repr(review_sid))}
        case_report = _case_context(review_sid)
        if case_report is None:
            # Trampa #7: el informe puede no existir O existir sin poder
            # leerse (no-UTF-8) -- el mensaje nombra la causa real.
            _rp = PROGRESS / f"informe-{review_sid}.md"
            _why = ("no se pudo leer (contenido ilegible)"
                    if _rp.exists() else "no existe más")
            return {"ok": False,
                    "error": i18n_msg.tr("srv.teacher.ask.informe", review_sid=review_sid, _why=_why)}
    else:
        # Modo post-cierre (§13.2): el informe del alumno viaja SOLO si la
        # sesión de ESTE caso se marcó al cerrarlo. Sin la bandera, aunque
        # el archivo exista, el informe no entra al prompt.
        case_report = _current_case_report() if session.get("post_close") else None
    credentials = ai_credentials.read_all(PROGRESS)
    # La memoria ENTRE sesiones (progress/teacher-memory.json) es la
    # fuente del history: sobrevive al cierre del caso y al reinicio
    # del server. La sesión del caso sigue con su propio chat para la
    # UI; esto no depende de ella.
    history = teacher_memory.turns(PROGRESS, TEACHER_HISTORY_TURNS)

    # Semilla del onboarding (spec §5/§13.1): se arma en el momento,
    # en cada pregunta — el perfil no es un documento aparte.
    seed = teacher_seed.load(PROGRESS)

    # Perfil de aprendizaje (docs/superpowers/specs/
    # 2026-11-05-perfil-aprendizaje-design.md §4): el panorama GLOBAL
    # solo se arma cuando el alumno lo pide ("¿cómo voy?") -- nunca para
    # una pregunta normal, para no gastar cómputo de más.
    is_progress_request = teacher_rag.looks_like_progress_request(question)
    user_profile = None
    if is_progress_request:
        exclude = learning_profile.excluded_scenarios(PROGRESS)
        progress_history = tracker.load_history(base_dir=PROGRESS, exclude=exclude)
        user_profile = {
            **tracker.summary(progress_history),
            "dimensions": tracker.dimension_snapshot(progress_history),
            "topics": learning_profile.load_topics(PROGRESS),
        }

    # Preferencia por área (spec 2026-12-08-proveedor-anthropic-por-
    # area-design.md §3/§8): el selector de Opciones viaja en el payload
    # y se valida server-side ANTES del motor. `sanitize_ai_pref` nunca
    # lanza y devuelve None para cualquier cosa fuera de la whitelist --
    # un alumno con un `ai_pref` raro sigue recibiendo respuesta.
    preference = teacher_client.sanitize_ai_pref(payload.get("ai_pref"))

    result = teacher.answer_live(question, credentials, progress_dir=PROGRESS,
                                  history=history, user_profile=user_profile,
                                  seed=seed, case_report=case_report,
                                  preference=preference)
    if not result["ok"]:
        return result
    turn = {"question": question, "answer": result["answer"],
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    session.setdefault("teacher_chat", []).append(turn)
    LAB.save_session(session)
    # ...y en la memoria global: es la que sostiene el chat entre
    # sesiones/casos (el turno es el mismo objeto, se serializa igual).
    teacher_memory.append(PROGRESS, turn)

    # Señal B del perfil de aprendizaje: tagear el tema de la pregunta.
    # Best-effort de verdad (try/except, no solo el comentario) -- nunca
    # romper una respuesta ya exitosa por esto. Un "¿cómo voy?" no es un
    # tema de contenido -- tagearlo cuenta sus propias palabras sueltas
    # ("hasta", "ahora") como si fueran preguntas técnicas reales.
    if not is_progress_request:
        try:
            category = learning_profile.tag_question(question)
            if category is not None:
                learning_profile.record_topic(PROGRESS, category)
        except Exception:  # noqa: BLE001
            pass

    return {"ok": True, "answer": result["answer"]}


def api_progress_profile(_payload):
    """Solo lectura, para la sección "Progreso" de Opciones. Agrega la
    Señal A (rúbrica L2 de casos cerrados) y la Señal B (temas del chat)
    -- nunca el caso en curso (tracker.load_history solo lee
    evaluacion-*.md de casos YA cerrados)."""
    exclude = learning_profile.excluded_scenarios(PROGRESS)
    history = tracker.load_history(base_dir=PROGRESS, exclude=exclude)
    topics = learning_profile.load_topics(PROGRESS)
    return {"ok": True, "summary": tracker.summary(history),
            "dimensions": tracker.dimension_snapshot(history),
            "topics": topics,
            # Etiqueta en español por categoría (hallazgo Minor #2) -- el
            # cliente la usa para mostrar, "topics" sigue clave por
            # categoría interna para no romper lo que ya cuenta sobre ella.
            # Solo las categorías que de verdad aparecen (nunca el
            # CATEGORY_LABELS completo): "mitre_attck" es una categoría
            # pública legítima, no la clave de corrección, pero contiene
            # la subcadena "attck" que los tests de aislamiento verifican
            # que NUNCA aparezca en una respuesta -- no tiene sentido
            # mandarla si nadie preguntó nunca sobre MITRE.
            "topic_labels": {cat: teacher_rag.category_label(cat)
                              for cat in topics}}


def api_teacher_seed(payload):
    """Onboarding del profesor (spec 2026-10-14 §5/§13.1).

    `{"answers": {...}}` valida y guarda `teacher-seed.json`; sin
    `answers` sólo lee. La validación vive en `teacher_seed` (server-
    side): "obligatorio, sin Saltar" es una garantía de integridad del
    perfil, no un botón deshabilitado del cliente — un seed a medias
    convertiría el prompt del profesor en prosa inventada."""
    answers = payload.get("answers") if isinstance(payload, dict) else None
    if answers is None:
        seed = teacher_seed.load(PROGRESS)
        return {"ok": True, "exists": seed is not None, "seed": seed}
    err = teacher_seed.save(PROGRESS, answers)
    if err is not None:
        return {"ok": False, "error": err}
    return {"ok": True, "exists": True, "seed": teacher_seed.load(PROGRESS)}


def api_teacher_pending_notice(_payload):
    """El aviso proactivo post-cierre (§4 + §13.2 del spec): la primera
    vez que se pide después de que la evaluación de un caso ya exista.

    Desde el slice 2 hace dos cosas más: si el caso pendiente ES el
    escenario actual (auto-open inmediato tras cerrar), el resumen se
    arma TAMBIÉN con el informe del alumno (case_report) y la sesión
    queda en modo post-cierre (`session["post_close"] = scenario`) —
    así las preguntas siguientes ven ese informe hasta que se cierre el
    siguiente caso (que ya tiene su propia sesión, §13.2). Si el
    pendiente es de OTRO caso, el aviso se entrega igual pero el modo
    NO se abre retroactivamente.

    Solo cita contenido de ESE caso (lo que su propio informe L2 ya le
    mostró), nunca el agregado global ni otro caso."""
    exclude = learning_profile.excluded_scenarios(PROGRESS)
    history = tracker.load_history(base_dir=PROGRESS, exclude=exclude)
    scenario = learning_profile.pending_post_close(PROGRESS, history)
    if scenario is None:
        return {"ok": True, "notice": None, "post_close": False}

    case = next(c for c in history["cases"] if c["scenario"] == scenario)
    evaluation = case["evaluation"]
    dims_text = "; ".join(
        f"{dim}: {score}/{weight}"
        for dim, (score, weight) in evaluation.get("scores", {}).items()
    ) or "sin dimensiones parseadas"
    credentials = ai_credentials.read_all(PROGRESS)
    # El modo sólo se abre con el escenario ACTUAL: es el auto-open
    # tras cerrar, no una puerta de servicio para casos viejos.
    post_close = scenario == LAB.current_scenario_id()
    case_report = _current_case_report() if post_close else None
    seed = teacher_seed.load(PROGRESS)
    # Caso puntual, no el agregado: el feedback post-cierre (§4 del spec)
    # es sobre ESE ejercicio, no el panorama global -- por eso va en la
    # pregunta, no en user_profile (que es para el agregado de "cómo voy").
    cierre = ("la evaluación de arriba Y el informe que escribió el "
              "alumno (recién pegado abajo)"
              if case_report else "SOLO estos datos")
    result = teacher.answer_live(
        f"Dame feedback de cierre para el caso {scenario} que el alumno "
        f"recién terminó. Evaluación: total {evaluation.get('total')}/100, "
        f"banda {evaluation.get('band')}. Puntajes por dimensión: "
        f"{dims_text}. Contame en 3-4 oraciones qué le costó y qué hizo "
        f"bien, con criterio técnico, usando {cierre}.",
        credentials, progress_dir=PROGRESS, seed=seed,
        case_report=case_report)
    if not result["ok"]:
        # Nunca marcar notificado un aviso que no llegó a entregarse --
        # si no, el alumno se queda sin su único aviso de este caso.
        return {"ok": True, "notice": None, "post_close": False}

    # Se persiste en teacher_chat ANTES de marcar notificado (hallazgo
    # Important #3 de la revisión final: el cliente solo lo agregaba al
    # DOM -- cerrar y reabrir el panel lo perdía para siempre, aunque el
    # server ya lo había marcado como entregado).
    # "kind": "notice" (hallazgo Minor #4 de la revisión final): distingue
    # este mensaje de un Q&A real para que el cliente lo muestre como una
    # sola burbuja de aviso, no como una "pregunta" que el alumno nunca
    # escribió con un texto literal poco natural.
    session = LAB.load_session()
    notice_turn = {"question": f"[Aviso automático al cerrar {scenario}]",
                   "answer": result["answer"], "kind": "notice",
                   "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    session.setdefault("teacher_chat", []).append(notice_turn)
    if post_close:
        # El flag guarda el id del escenario: es la marca de "este caso
        # ya cerró" que /api/teacher/ask lee para pasar el informe.
        session["post_close"] = scenario
    LAB.save_session(session)
    # El aviso también entra a la memoria entre sesiones: es parte del
    # mismo chat que el profesor tiene que recordar al reabrir.
    teacher_memory.append(PROGRESS, notice_turn)

    learning_profile.mark_notified(PROGRESS, scenario)
    return {"ok": True, "notice": result["answer"], "post_close": post_close}


def _reviewable_cases():
    """Casos finalizados: par completo informe+evaluación en PROGRESS.
    Devuelve SÓLO números (nunca texto de informe ni de evaluación)."""
    out = []
    for report in sorted(PROGRESS.glob("informe-*.md")):
        m = re.fullmatch(r"informe-(SC-\d{3})\.md", report.name)
        if not m:
            continue
        sid = m.group(1)
        ev_path = PROGRESS / f"evaluacion-{sid}.md"
        if not ev_path.exists():
            continue
        try:
            parsed = tracker.parse_evaluation(
                ev_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        out.append({"sid": sid, "total": parsed.get("total"),
                    "band": parsed.get("band")})
    return out


def api_teacher_reviewable(_payload):
    """Lista de casos revisables para el selector del panel del profesor
    (spec 2026-12-13 §4). Sólo ids y números -- jamás texto."""
    return {"ok": True, "reviewable": _reviewable_cases()}


def api_newsletter_list(payload):
    news = newsletter.load_news()
    news = newsletter.filter_news(
        news,
        category=(payload.get("category") or "").strip() or None,
        q=(payload.get("q") or "").strip() or None,
    )
    return {"ok": True, "news": news}


# ── Entrevista técnica (SPEC §14bis.3) ────────────────────────────────
# Misma lógica que `interview.py` (raíz), importada, no reescrita. El
# historial es `interview.json`, propio — NO la sesión del caso — y el
# mismo archivo que usa el CLI, así que los dos comparten rondas.
#
# La regla del ejercicio: la respuesta modelo (`interview.REVEAL_FIELDS`)
# sale recién en `/api/interview/answer`, después de que el alumno
# respondió. `/next` entrega solo la pregunta.
# `interview-bank.yaml` no es un escenario ni tiene clave del SIEM: no
# aplica la frontera de aislamiento de SPEC §4.2.

def interview_path():
    # Se resuelve al llamar (no al importar) para que un test pueda
    # sandboxear `PROGRESS`, igual que la sesión.
    return PROGRESS / "interview.json"


def exams_path():
    # Mismo molde que `interview_path`: resuelto al llamar, para que el
    # sandbox del harness (PROGRESS temporal) también aísle las notas.
    return PROGRESS / "exam.json"


def _exams():
    """
    El resumen de notas de exámenes para los gates y el payload.

    Best-effort al doble: `exam.load` ya devuelve vacío si el archivo no
    existe o está roto, así que esto nunca tira — el gate cerrado es la
    consecuencia, no una excepción.
    """
    return exam.summary(exam.load(exams_path()))


def _interview_question(qid):
    bank = interview.load_bank()
    for q in bank["questions"]:
        if q["id"].upper() == str(qid or "").upper():
            return bank, q
    return bank, None


def api_interview_next(payload):
    mode = payload.get("mode") or "single"
    kind = payload.get("kind") or None
    if mode not in ("single", "full"):
        return {"ok": False, "error": i18n_msg.tr("srv.interview.next.modo.desconocido.single", mode=repr(mode))}
    if kind and kind not in interview.KINDS:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.next.tipo.desconocido", kind=repr(kind), p2=', '.join(interview.KINDS))}
    questions = interview.load_bank()["questions"]
    # El nivel recorta la pool ANTES del sorteo: pick_round y
    # pick_single no saben que existe, y la rúbrica / round_tally
    # tampoco (diseño 2026-12-10) -- el nivel cambia QUÉ preguntas
    # salen, nunca cómo se evalúan. Un nivel que no existe es error del
    # payload: no se cae al default en silencio.
    try:
        pool = interview_levels.pool_for(
            questions, payload.get("level") or None)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    if mode == "full":
        # Ronda completa: evita las preguntas respondidas en la ronda
        # anterior del historial (mismo `interview.json` que el CLI).
        # Una ronda sin respuestas no está en el archivo, no se evita.
        avoid = interview.previous_round_ids(
            interview.load_answers(interview_path()))
        picked = interview.pick_round(pool, kind, avoid=avoid)
    else:
        picked = interview.pick_single(pool, kind)
    if not picked:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.next.hay.preguntas.ese")}
    # `started` identifica la ronda; no se escribe nada hasta la primera
    # respuesta (una ronda sin respuestas no queda en el historial).
    return {"ok": True, "mode": mode, "started": interview.now_iso(),
            "questions": [interview.public_question(q) for q in picked]}


def api_interview_answer(payload):
    bank, q = _interview_question(payload.get("id"))
    if q is None:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.answer.existe.pregunta", p1=repr(payload.get('id')))}
    answer = payload.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        return {"ok": False, "error": i18n_msg.tr("srv.interview.answer.respuesta.esta.vacia")}
    answer = answer.strip()
    started = payload.get("started")
    if not isinstance(started, str) or not started:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.answer.falta.started.entrega")}
    try:
        seconds = max(0, int(payload.get("seconds") or 0))
    except (TypeError, ValueError):
        seconds = 0

    path = interview_path()
    data = interview.load_answers(path)
    round_entry = next((r for r in data["rounds"]
                        if r.get("started") == started),
                       {"started": started, "answers": []})
    # Sin editar: si esta pregunta ya se respondió en esta ronda, la
    # respuesta guardada no se pisa — se devuelve la modelo igual.
    if not any(a["id"] == q["id"] for a in round_entry["answers"]):
        round_entry["answers"].append({
            "id": q["id"], "answer": answer, "seconds": seconds,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "self_check": {}})
        interview.save_answers(interview.upsert_round(data, round_entry),
                               path)
    model = {k: q[k] for k in interview.REVEAL_FIELDS}
    # Capa opcional de IA (spec 2026-12-08-entrevista-ia-feedback):
    # sólo si el alumno la pidió (`ai: true`). Va DESPUÉS de guardar:
    # un timeout del proveedor no puede perder la respuesta ya
    # congelada. Cualquier fallo vuelve `ai_feedback` ok: False y la
    # respuesta sigue siendo la estática de siempre.
    ai_feedback = None
    if payload.get("ai"):
        # Preferencia por área `interview` (spec 2026-12-08-proveedor-
        # anthropic-por-area-design.md §8): validada server-side, None =
        # camino actual. `feedback` nunca recibe un valor crudo.
        ai_feedback = interview_ai.feedback(
            q, answer, bank["rubric"], ai_credentials.read_all(PROGRESS),
            preference=teacher_client.sanitize_ai_pref(
                payload.get("ai_pref")))
    return {"ok": True, "id": q["id"], "seconds": seconds,
            "time_hint": q["time_hint"], "words": len(answer.split()),
            "chars": len(answer), **model, "rubric": bank["rubric"],
            "ai_feedback": ai_feedback}


def api_interview_self_check(payload):
    bank, q = _interview_question(payload.get("id"))
    if q is None:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.answer.existe.pregunta", p1=repr(payload.get('id')))}
    marks = payload.get("marks") or {}
    valid = {r["id"] for r in bank["rubric"]}
    if (not isinstance(marks, dict) or set(marks) != valid
            or not all(isinstance(v, bool) for v in marks.values())):
        return {"ok": False, "error": i18n_msg.tr("srv.interview.self.check.marks.tiene.que", p1=len(valid), p2=', '.join(sorted(valid)))}
    started = payload.get("started")
    path = interview_path()
    data = interview.load_answers(path)
    rounds = [r for r in data["rounds"]
              if not started or r.get("started") == started]
    target = None
    for r in reversed(rounds):
        for a in reversed(r["answers"]):
            if a["id"] == q["id"]:
                target = a
                break
        if target:
            break
    if target is None:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.self.check.tiene.una.respuesta", p1=q['id'])}
    target["self_check"] = marks
    interview.save_answers(data, path)
    return {"ok": True, "id": q["id"], "self_check": marks}


def api_interview_round_summary(payload):
    started = payload.get("started")
    data = interview.load_answers(interview_path())
    round_entry = next((r for r in data["rounds"]
                        if r.get("started") == started), None)
    if not round_entry or not round_entry["answers"]:
        return {"ok": False, "error": i18n_msg.tr("srv.interview.round.summary.esa.ronda.tiene")}
    summary = interview.round_tally(round_entry, interview.load_bank()["rubric"])
    return {"ok": True, "started": started, **summary}


def api_interview_history(payload):
    by_id = {q["id"]: q for q in interview.load_bank()["questions"]}
    data = interview.load_answers(interview_path())
    # Filtra preguntas que ya no están en el banco ANTES de armar rounds y
    # progression, para que cuenten lo mismo (si no, un punto de progresión
    # podía aparecer sin ronda visible que lo respalde).
    kept_rounds = [{**r, "answers": [a for a in r.get("answers", [])
                                      if a["id"] in by_id]}
                   for r in data["rounds"]]
    kept_rounds = [r for r in kept_rounds if r["answers"]]
    rounds = []
    for r in kept_rounds:
        answers = [{**a, "question": by_id[a["id"]]["question"],
                    "kind": by_id[a["id"]]["kind"],
                    "difficulty": by_id[a["id"]]["difficulty"],
                    "words": len(a["answer"].split()),
                    # Repaso con respuesta modelo (auditoría 2026-12-08,
                    # #6): el historial es POST-respuesta, así que los
                    # campos de la respuesta modelo pueden viajar — el
                    # alumno viene a comparar, no a adivinar.
                    **{k: by_id[a["id"]][k]
                       for k in interview.REVEAL_FIELDS}}
                   for a in r["answers"]]
        rounds.append({"started": r["started"], "answers": answers})
    return {"ok": True, "rounds": rounds,
            "progression": interview.progression(kept_rounds)}


def api_interview_rubric(payload):
    return {"ok": True, "rubric": interview.load_bank()["rubric"]}


# ── Exámenes de cierre (spec 2026-12-10 §9) ────────────────────────────
# Molde de los endpoints de entrevista: el server manda sólo lo que el
# alumno ve (`exam.public_question`) y corrige SIEMPRE del lado server
# (`build` + `grade` de nuevo en /answer): lo que manda el cliente es
# la respuesta, nunca la nota. En exam.json sólo queda la nota — ni las
# respuestas ni el texto escrito (spec §9).

def _exam_block(payload):
    """`(block, None)` si el block existe; `(None, ok:false)` si no."""
    block = payload.get("block")
    if block not in exam.BLOCKS + (exam.FINAL,):
        return None, {"ok": False,
                      "error": i18n_msg.tr(
                          "srv.exam.unknown", block=repr(block),
                          validos=", ".join(exam.BLOCKS + (exam.FINAL,)))}
    return block, None


def _exam_disponible(block):
    """`None` si se puede rendir; `ok:false` con el motivo si no."""
    doc, ctx = _pathway()
    mapped = pathway.block_map(doc, ctx, _progress().done, exams=_exams())
    if block == exam.FINAL:
        estado = mapped["final_exam"]
    else:
        estado = next((b["exam"] for b in mapped["blocks"]
                       if b["id"] == block), None)
    if estado is not None and estado["available"]:
        return None
    # El reason viene del pathway (contenido); el fallback es nuestro.
    motivo = ((estado or {}).get("reason")
              or i18n_msg.tr("srv.exam.not.ready"))
    return {"ok": False, "error": motivo}


def api_exam_start(payload):
    """Las preguntas del examen, SIN las claves (spec §9)."""
    block, err = _exam_block(payload)
    if err:
        return err
    bloqueo = _exam_disponible(block)
    if bloqueo:
        return bloqueo

    built = exam.build(exam.load_bank(), block)
    resumen = _exams()
    registro = (resumen["exams"][block] if block != exam.FINAL
                else (resumen["final"] or {}))
    return {"ok": True, "block": block,
            "questions": [exam.public_question(q) for q in built],
            "best": registro.get("best"),
            "attempts": registro.get("attempts")}


def _en_otro_idioma(cargar):
    """El contenido en el otro idioma, para aceptar respuestas escritas antes
    de cambiarlo. Si no se puede leer, se corrige sólo con el actual."""
    with i18n_msg.otro_idioma():
        try:
            return cargar()
        except Exception:  # noqa: BLE001
            return None


def api_exam_answer(payload):
    """
    Corrige en el server y guarda SÓLO la nota.

    No confía en el cliente: rehace `build` + `grade` acá. Un valor que
    no es número o una query a medias es una respuesta mala, no un 500
    (`grade` nunca lanza).
    """
    block, err = _exam_block(payload)
    if err:
        return err
    bloqueo = _exam_disponible(block)
    if bloqueo:
        return bloqueo

    answers = payload.get("answers") or []
    # Stack validado por el helper de todo el bloque de entrenamiento: un
    # valor inventado cae al del laboratorio en vez de reventar el request.
    stack = _training_stack(payload)
    built = exam.build(exam.load_bank(), block)
    engine = _training_engine(stack)
    # Capa opcional de IA (spec 2026-12-19 §6): sólo si el alumno la
    # prendió en Opciones (`ai: true`). Sin ella — o si falla — la
    # corrección es la de siempre, byte por byte.
    ai = (exam_ai.preparar(ai_credentials.read_all(PROGRESS))
          if payload.get("ai") else None)
    otros = _en_otro_idioma(lambda: exam.build(exam.load_bank(), block))
    result = exam.grade(built, answers, engine, block, ai=ai, otros=otros)

    data = exam.load(exams_path())
    exam.record_attempt(data, block, result["score"], result["right"],
                        result["total"])
    exam.save(data, exams_path())
    return {"ok": True, "result": result, "exams": exam.summary(data)}


def api_exam_history(_payload):
    """Resumen + intentos (sólo notas; las respuestas jamás se guardan)."""
    data = exam.load(exams_path())
    return {"ok": True, "exams": exam.summary(data),
            "attempts": data["exams"]}


# ── ◆ Academia (spec §3.2/§5, plan Task 4) ─────────────────────────────
# El catálogo GET sale sanitizado (public_view censura answer/suspicious/
# teach) y el juez sólo se habla por POST: la respuesta de corrección es
# la ÚNICA que revela `suspicious` (regla §5, post-respuesta).

def api_academy(_payload):
    doc = academy.load_academy()
    return {"ok": True, **academy.public_view(doc),
            "progress": academy.progress(PROGRESS),
            "hacker": _academy_hacker()}


def _academy_hacker():
    """
    {"gif": "/img/academy/hacker-<hash>.gif", "png": …} — `None` si
    faltan los assets (el cliente lo tolera; el glob no miente: sólo
    reporta archivos que existen).
    """
    gif = png = None
    for p in sorted(ACADEMY_IMG.glob("*")):
        if p.suffix == ".gif":
            gif = f"/img/academy/{p.name}"
        elif p.suffix == ".png":
            png = f"/img/academy/{p.name}"
    return {"gif": gif, "png": png} if (gif or png) else None


def api_academy_judge(payload):
    attacks = {a["id"]: a for a in academy.load_academy()["attacks"]}

    aid = payload.get("id")
    if aid not in attacks:
        return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.ficha.desconocida"),
                "__status__": 404}
    attack = attacks[aid]

    unit = payload.get("unit")
    if type(unit) is not int or not (0 <= unit < len(attack["practice"])):
        return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.unit.invalido"),
                "__status__": 400}
    exercise = attack["practice"][unit]

    mode = payload.get("mode")
    if mode not in ("junior", "advanced"):
        return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.mode.invalido"),
                "__status__": 400}

    if mode == "junior":
        choice = payload.get("choice")
        opts = exercise["junior"]["options"]
        if type(choice) is not int or not (0 <= choice < len(opts)):
            return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.choice.invalido"),
                    "__status__": 400}
        try:
            res = academy.grade_choice(exercise, choice)
        except ValueError as e:
            return {"ok": False, "error": str(e), "__status__": 400}
        sus = exercise["suspicious"]
    else:
        # Enmienda 2026-11-19: el avanzado juzga contra SU snippet
        # (adv_pair con fallback al junior para las fichas sin replicar)
        # y la respuesta revela el suspicious de ese snippet.
        snip, sus, _ = academy.adv_pair(exercise)
        line = payload.get("line")
        if (type(line) is not int
                or not (0 <= line < len(snip))):
            return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.line.invalido"),
                    "__status__": 400}
        try:
            res = academy.grade_lines(exercise, line)
        except ValueError as e:
            return {"ok": False, "error": str(e), "__status__": 400}

    progress = academy.record(PROGRESS, aid, mode, unit, res["correct"],
                              len(attack["practice"]))
    return {"ok": True, "correct": res["correct"], "teach": res["teach"],
            "more": res.get("more", ""), "suspicious": sus,
            "progress": progress}


def api_academy_mixed(_payload):
    """
    GET /api/academy/mixed (spec §3.3): el catálogo de la tarjeta 11
    STRIPPADO (`public_view` saca answer/suspicious/teach/ref/goal_check/
    FS), más el progreso del perfil y el estado de la cadena.

    También reinicia la sesión de la terminal al abrir la sección
    (spec §3.5): si el alumno recarga a mitad de un nivel, vuelve a
    arrancar en el cwd inicial. Sólo lectura (va en READ_ONLY).
    """
    mixed.reset_session()
    doc = mixed.load()
    return {"ok": True, "exercises": mixed.public_view(doc),
            "progress": mixed.progress(PROGRESS),
            "chain": mixed.chain_state(PROGRESS)}


def api_academy_mixed_judge(payload):
    """
    POST /api/academy/mixed/judge (spec §3.3) — calco de
    `api_academy_judge`, con el tipo de ejercicio decidiendo el juez:

      junior  → `choice`  (opción múltiple de los 3 tipos de lista)
      avanzado→ `line` en registros, `text` en escenario/phishing
      terminal→ `command` SIEMPRE (el modo sólo cambia la pista)
      rules   → `grade_rule` (write/fix: ejecución doble TP/FP) o
                `grade_decision` (decisión: acción + justificación),
                según `item["mode"]` — Práctica Sigma, spec B6 §7

    Errores: 404 id desconocido · 400 payload inválido (los jueces
    lanzan ValueError con mensaje amigable: pipes, whitelist, índices
    fuera de rango) · 405 el GET (molde de la casa). Nunca 500.
    """
    doc = mixed.load()
    indice = {e["id"]: (sec, e) for sec in mixed.SECCIONES
              for e in doc[sec]}

    item_id = payload.get("id")
    if item_id not in indice:
        return {"ok": False, "error": i18n_msg.tr("srv.academy.mixed.judge.ejercicio.desconocido"),
                "__status__": 404}

    mode = payload.get("mode")
    if mode not in ("junior", "advanced"):
        return {"ok": False, "error": i18n_msg.tr("srv.academy.judge.mode.invalido"), "__status__": 400}

    seccion, item = indice[item_id]

    if seccion == "terminal":
        # Candado server-side (spec §2.3): sólo el prefijo resuelto se
        # juzga — sin este gate el candado sería decorativo.
        cadena = mixed.chain_state(PROGRESS)
        pos = doc["terminal"].index(item)
        if pos >= int(cadena.get("unlocked") or 1):
            return {"ok": False,
                    "error": i18n_msg.tr("srv.academy.mixed.judge.nivel.con.candado"), "__status__": 400}
        try:
            res = mixed.grade_cmd(item, payload.get("command"))
        except ValueError as e:
            return {"ok": False, "error": str(e), "__status__": 400}
        progreso = mixed.record(PROGRESS, item_id, "terminal",
                                res["correct"])
        return {"ok": True, "correct": res["correct"],
                "output": res["output"], "teach": res["teach"],
                "progress": progreso,
                "chain": mixed.chain_state(PROGRESS)}

    if seccion == "rules":
        # Práctica Sigma (spec B6 §7): el juez es el motor puro, el
        # mismo que la CLI y la pestaña Regla. El progreso va
        # SIEMPRE a `mixed_rules` (record con mode "rule"): el
        # andamiaje junior/advanced sólo cambia la pista.
        if item.get("mode") == "decision":
            action = payload.get("action")
            if action not in sigma_steps.ACTIONS:
                return {"ok": False,
                        "error": i18n_msg.tr("srv.training.decision.accion.tiene.que", p1=', '.join(sigma_steps.ACTIONS)),
                        "__status__": 400}
            justification = payload.get("justification")
            if justification is None:
                justification = ""
            try:
                otro = _en_otro_idioma(lambda: next(
                    e for e in mixed.load()[seccion] if e["id"] == item_id))
                score, notes = mixed.grade_decision(item, action,
                                                    justification, otro)
            except ValueError as e:
                return {"ok": False, "error": str(e), "__status__": 400}
            progreso = mixed.record(PROGRESS, item_id, "rule",
                                    score >= 60)
            return {"ok": True, "correct": score >= 60, "score": score,
                    "notes": [list(n) for n in notes],
                    **sigma_steps.decision_feedback(item, justification, otro),
                    "teach": item.get("teach") or "",
                    "progress": progreso,
                    "chain": mixed.chain_state(PROGRESS)}

        text = payload.get("rule")
        if not isinstance(text, str):
            text = "" if text is None else str(text)
        try:
            res = mixed.grade_rule(item, text, _training_stack(payload))
        except (SigmaError, QueryError) as e:
            return {"ok": False, "error": str(e), "kind": "sigma",
                    "__status__": 400}
        progreso = mixed.record(PROGRESS, item_id, "rule", res["passed"])
        return {"ok": True, "correct": res["passed"],
                "tp": res["tp"], "fp": res["fp"],
                "fp_limit": res["fp_limit"],
                "fp_sources": res["fp_sources"],
                "teach": item.get("teach") or "",
                "progress": progreso,
                "chain": mixed.chain_state(PROGRESS)}

    try:
        if mode == "junior":
            res = mixed.grade_choice(item, payload.get("choice"))
        elif seccion == "records":
            res = mixed.grade_lines(item, payload.get("line"))
        else:
            otro = _en_otro_idioma(lambda: next(
                e for e in mixed.load()[seccion] if e["id"] == item_id))
            res = mixed.grade_text(item, payload.get("text"), otro)
    except ValueError as e:
        return {"ok": False, "error": str(e), "__status__": 400}

    progreso = mixed.record(PROGRESS, item_id, mode, res["correct"])
    extra = {k: res[k] for k in ("confusion", "model") if k in res}
    return {"ok": True, "correct": res["correct"], "teach": res["teach"],
            "progress": progreso, "chain": mixed.chain_state(PROGRESS), **extra}


ROUTES = {
    "/api/state": api_state,
    "/api/query": api_query,
    "/api/hint": api_hint,
    "/api/timeline/add": api_timeline_add,
    "/api/timeline/remove": api_timeline_remove,
    "/api/alert/take": api_alert_take,
    "/api/alert/verdict": api_alert_verdict,
    "/api/alert/restart": api_alert_restart,
    "/api/alert/status": api_alert_status,
    "/api/report/save": api_report_save,
    "/api/report/load": api_report_load,
    "/api/report/publish": api_report_publish,
    "/api/checklist": api_checklist,
    # Fase 9
    "/api/drill/get": api_drill_get,
    "/api/drill/answer": api_drill_answer,
    "/api/matrix": api_matrix,
    "/api/rule/measure": api_rule_measure,
    "/api/rule/reference": api_rule_reference,
    "/api/rule/task": api_rule_task,
    "/api/rule/hint": api_rule_hint,
    # v2.1 — entrenamiento
    "/api/training/track": api_training_track,
    "/api/training/exercise": api_training_exercise,
    "/api/training/check": api_training_check,
    "/api/training/reveal": api_training_reveal,
    "/api/training/hint": api_training_hint,
    # v2.1 — el camino de seis bloques
    "/api/training/blocks": api_training_blocks,
    "/api/training/step": api_training_step,
    "/api/training/judge": api_training_judge,
    # B6 — detección (Sigma): corrección de reglas y decisiones
    "/api/training/rule": api_training_rule,
    "/api/training/events": api_training_events,
    "/api/training/decision": api_training_decision,
    "/api/training/reference": api_training_reference,
    "/api/training/atomics": api_training_atomics,
    "/api/training/telemetry": api_training_telemetry,
    "/api/training/forensics": api_training_forensics,
    "/api/training/sysmon": api_training_sysmon,
    "/api/training/powershell": api_training_powershell,
    "/api/training/fields": api_training_fields,
    # v2.5 — Organización ACME / Endpoint Security
    "/api/edr/devices": api_edr_devices,
    "/api/edr/device": api_edr_device,
    "/api/edr/containment": api_edr_containment,
    # v2.5 — Organización ACME / Log Management
    "/api/logmgmt/sources": api_logmgmt_sources,
    "/api/logmgmt/fields": api_logmgmt_fields,
    "/api/logmgmt/run": api_logmgmt_run,
    # v2.5 — Organización ACME / Threat Intel
    "/api/threat-intel/lookup": api_threat_intel_lookup,
    # v2.5 — Organización ACME / Email Security
    "/api/email/inbox": api_email_inbox,
    "/api/email/delete": api_email_delete,
    "/api/email/restore": api_email_restore,
    # v2.8 — Organización ACME / Comunicación Interna / Newsletter
    "/api/newsletter/list": api_newsletter_list,
    # v2.6 (profesor de IA) — Opciones / credenciales de proveedores
    "/api/options/ai-status": api_options_ai_status,
    "/api/options/ai-save": api_options_ai_save,
    # Versión móvil — respaldo del progreso. Sólo /export va en READ_ONLY;
    # ninguno está gateado (Opciones es libre).
    "/api/progress/export": api_progress_export,
    "/api/progress/inspect": api_progress_inspect,
    "/api/progress/import": api_progress_import,
    # Actualizar desde la app (spec 2026-12-15): ninguna gateada ni en
    # READ_ONLY (status puede ir a la red y seen/apply escriben).
    "/api/update/status": api_update_status,
    "/api/update/apply": api_update_apply,
    "/api/update/seen": api_update_seen,
    # Profesor de IA -- chat EN VIVO (Slice 1, spec §12)
    "/api/teacher/ask": api_teacher_ask,
    # Perfil de aprendizaje (docs/superpowers/specs/
    # 2026-11-05-perfil-aprendizaje-design.md)
    "/api/progress/profile": api_progress_profile,
    "/api/teacher/pending-notice": api_teacher_pending_notice,
    "/api/teacher/seed": api_teacher_seed,
    # Revisar casos cerrados (spec 2026-12-13 §4): sólo ids y números.
    "/api/teacher/reviewable": api_teacher_reviewable,
    # Entrevista técnica (SPEC §14bis.3, interview-bank.yaml)
    "/api/interview/next": api_interview_next,
    "/api/interview/answer": api_interview_answer,
    "/api/interview/self-check": api_interview_self_check,
    "/api/interview/round-summary": api_interview_round_summary,
    "/api/interview/history": api_interview_history,
    "/api/interview/rubric": api_interview_rubric,
    # Exámenes de cierre (spec 2026-12-10 §9): /answer y /start escriben
    # (la nota va a exam.json); sólo /history va en READ_ONLY.
    "/api/exam/start": api_exam_start,
    "/api/exam/answer": api_exam_answer,
    "/api/exam/history": api_exam_history,
    # Monitoring + Case Management + Playbook
    "/api/monitoring/alerts": api_monitoring_alerts,
    "/api/monitoring/create-ticket": api_monitoring_create_ticket,
    "/api/playbook/get": api_playbook_get,
    "/api/playbook/advance": api_playbook_advance,
    # v2.31 — evaluador automático (docs/superpowers/plans/
    # 2026-11-05-evaluador-l2-automatico.md, Task 4)
    "/api/report/finalize": api_report_finalize,
    "/api/report/evaluation-narrative": api_report_narrative_refine,
    # v2.32 — "Exportar para evaluación" (Task 6 del mismo plan). NO va en
    # READ_ONLY: a diferencia de un GET cómodo para curl, esto SÍ lee
    # `answer-key.yaml` real (gateado) y no tiene sentido cachear por URL.
    "/api/report/export-evaluation": api_report_export_evaluation,
    # v2.37 — ◆ Academia (plan Task 4). El judge NO va en READ_ONLY:
    # escribe el progreso, igual que /api/training/step.
    "/api/academy": api_academy,
    "/api/academy/judge": api_academy_judge,
    # v2.38 — Ejercicios mixtos (tarjeta 11): el GET sólo lee (va en
    # READ_ONLY); el JUDGE escribe progreso — igual que /api/academy/judge.
    "/api/academy/mixed": api_academy_mixed,
    "/api/academy/mixed/judge": api_academy_mixed_judge,
}

# Endpoints de solo lectura: se pueden pedir con GET, cómodo para curl.
# `/api/training/step` NO está acá aunque parezca una lectura: abrir una ficha
# la marca como leída, y eso escribe el progreso.
READ_ONLY = ("/api/state", "/api/report/load", "/api/checklist",
             "/api/matrix", "/api/rule/reference", "/api/rule/task",
             "/api/training/track", "/api/training/blocks",
             "/api/training/reference", "/api/alert/status",
             "/api/training/atomics", "/api/training/telemetry",
             "/api/training/forensics", "/api/training/sysmon",
             "/api/training/powershell", "/api/training/fields",
             "/api/edr/devices", "/api/edr/device",
             "/api/logmgmt/sources", "/api/logmgmt/fields",
             "/api/threat-intel/lookup",
             "/api/email/inbox",
             "/api/newsletter/list",
             "/api/options/ai-status",
             "/api/progress/profile",
             "/api/progress/export",
             "/api/teacher/reviewable",
             "/api/interview/next", "/api/interview/history",
             "/api/interview/rubric",
             "/api/exam/history",
             "/api/academy",
             "/api/academy/mixed",
             "/api/monitoring/alerts", "/api/playbook/get")

STATIC = {"/": "index.html", "/index.html": "index.html",
          "/console.css": "console.css", "/hud.css": "hud.css",
          "/shell.css": "shell.css",
          # i18n (spec 2026-12-21): el motor y el diccionario único que
          # el cliente carga y elige en runtime (es/en en el mismo JSON).
          "/i18n.js": "i18n.js", "/i18n/strings.json": "i18n/strings.json",
          # Retrato del profesor (onboarding, v2): PNG del frame 8 con
          # fondo transparente — sin GIF, sin animación de imagen.
          "/avatar_profe_ia.png": "avatar_profe_ia.png",
          "/console.js": "console.js", "/shell.js": "shell.js",
          "/org-building.js": "org-building.js",
          "/vendor/three.module.js": "vendor/three.module.js",
          "/vendor/OrbitControls.js": "vendor/OrbitControls.js",
          # Edificio Cyber Office HQ (integración 2026-10-16): GLB aprobado
          # + manifiesto, y addons de examples/jsm espejados de three r160
          # (mismo esquema vendor que OrbitControls — sin CDN en runtime).
          "/vendor/building.glb": "vendor/building.glb",
          "/vendor/building-endpoints.json": "vendor/building-endpoints.json",
          "/vendor/addons/loaders/GLTFLoader.js":
              "vendor/addons/loaders/GLTFLoader.js",
          "/vendor/addons/utils/BufferGeometryUtils.js":
              "vendor/addons/utils/BufferGeometryUtils.js",
          "/vendor/addons/postprocessing/EffectComposer.js":
              "vendor/addons/postprocessing/EffectComposer.js",
          "/vendor/addons/postprocessing/RenderPass.js":
              "vendor/addons/postprocessing/RenderPass.js",
          "/vendor/addons/postprocessing/ShaderPass.js":
              "vendor/addons/postprocessing/ShaderPass.js",
          "/vendor/addons/postprocessing/MaskPass.js":
              "vendor/addons/postprocessing/MaskPass.js",
          "/vendor/addons/postprocessing/Pass.js":
              "vendor/addons/postprocessing/Pass.js",
          "/vendor/addons/postprocessing/UnrealBloomPass.js":
              "vendor/addons/postprocessing/UnrealBloomPass.js",
          "/vendor/addons/postprocessing/OutputPass.js":
              "vendor/addons/postprocessing/OutputPass.js",
          "/vendor/addons/shaders/CopyShader.js":
              "vendor/addons/shaders/CopyShader.js",
          "/vendor/addons/shaders/LuminosityHighPassShader.js":
              "vendor/addons/shaders/LuminosityHighPassShader.js",
          "/vendor/addons/shaders/OutputShader.js":
              "vendor/addons/shaders/OutputShader.js",
          "/img/Soc_Menu.png": "img/Soc_Menu.png",
          # Fondo de Entrenamiento (rediseño 2026-11-11): reemplaza al
          # canvas de la lluvia Matrix. Mismo permitido que Soc_Menu.png.
          "/img/Soc_training_menu.png": "img/Soc_training_menu.png",
          # Fondo de Organización ACME (rediseño 2026-12-04): planta de
          # oficina nocturna, imagen del autor convertida a JPEG. Mismo
          # permitido que Soc_Menu.png.
          "/img/org-scene.jpg": "img/org-scene.jpg",
          # Fondo de Referencias (2026-12-24): escena del autor en JPEG.
          "/img/ref-scene.jpg": "img/ref-scene.jpg",
          # Fondo de Opciones (2026-12-24), mismo origen.
          "/img/opt-scene.jpg": "img/opt-scene.jpg",
          # Banners del menú (rediseño 2026-12-04): seis ilustraciones
          # del autor —entrenamiento y analiza, espejadas— más el frame
          # quieto del GIF para prefers-reduced-motion.
          "/img/banner-entrenamiento.gif": "img/banner-entrenamiento.gif",
          "/img/banner-entrenamiento-still.jpg": "img/banner-entrenamiento-still.jpg",
          "/img/banner-analiza.jpg": "img/banner-analiza.jpg",
          "/img/banner-aprende.jpg": "img/banner-aprende.jpg",
          "/img/banner-organizacion.jpg": "img/banner-organizacion.jpg",
          "/img/banner-opciones.jpg": "img/banner-opciones.jpg",
          "/img/banner-entrevista.jpg": "img/banner-entrevista.jpg",
          # Hero del header de Academia (vida al background 2026-12-06):
          # copia DERIVADA del banner-aprende recortada al ratio exacto
          # del header (818×140 → 5.843) — con el original cover
          # recortaba los costados; el derivado entra completo (alerta
          # + cara + atacante). Fuente en assets/banner_aprende_*.
          "/img/banner-aprende-header.jpg": "img/banner-aprende-header.jpg",
          # Tarjetas-resumen de Ejercicios mixtos (mamushka 2026-12-05,
          # 3ª vuelta). Los 4 banners del autor (2048×768 opacos: sujeto
          # a la derecha, zona de texto vacía a la izquierda) se sirven
          # como JPG 1024×384 — patrón de los banners del menú, sin
          # alfa que conservar y 20× más liviano que el PNG original
          # (6.4 MB → 260 KB). La tarjeta los LLENA con cover +
          # object-position right y disuelve su borde izquierdo con
          # mask-image hacia el texto — misma técnica que
          # .menu-item-art. Los originales del autor viven en assets/
          # (banner_situaciones … banner_terminal).
          "/img/banner-situaciones.jpg":
              "img/banner-situaciones.jpg",
          "/img/banner-registros.jpg":
              "img/banner-registros.jpg",
          "/img/banner-correo.jpg":
              "img/banner-correo.jpg",
          "/img/banner-terminal.jpg":
              "img/banner-terminal.jpg",
          # Picker Windows/Linux de la referencia de Event IDs (`?`, nivel 1
          # antes de la grilla) — las imágenes originales del autor viven en
          # assets/, copiadas (no movidas) acá.
          "/img/os-windows.png": "img/os-windows.png",
          "/img/os-linux.png": "img/os-linux.png",
          # Carrusel de 5 secciones de la referencia (`?`) — mismas 3
          # imágenes del autor, copiadas (no movidas) desde assets/.
          "/img/ref-atomic.png": "img/ref-atomic.png",
          "/img/ref-telemetry.png": "img/ref-telemetry.png",
          "/img/ref-forensics.png": "img/ref-forensics.png",
          # La misma con el subtítulo en inglés (la usa la interfaz en en).
          "/img/ref-forensics.en.png": "img/ref-forensics.en.png",
          # Tarjeta "Campos del lab" (catálogo derivado de
          # schema/mappings, boceto aprobado 2026-11-13) — SVG propio,
          # no imagen del autor.
          "/img/ref-fields.svg": "img/ref-fields.svg",
          # PWA en Android (plan version-movil Task 6): manifest, service
          # worker (en la raíz para que su scope sea "/"), página offline
          # e íconos. El SW nunca toca /api/* (ver sw.js).
          "/manifest.webmanifest": "manifest.webmanifest",
          "/sw.js": "sw.js", "/offline.html": "offline.html",
          # Capa móvil base (Task 7): todo cuelga de html.is-touch.
          "/mobile.js": "mobile.js", "/mobile.css": "mobile.css",
          "/img/pwa-192.png": "img/pwa-192.png",
          "/img/pwa-512.png": "img/pwa-512.png",
          "/img/pwa-maskable-512.png": "img/pwa-maskable-512.png"}

# mimetypes no conoce .webmanifest en todas las plataformas (en Windows
# depende del registro): sin este tipo Chrome no lo toma como manifest.
mimetypes.add_type("application/manifest+json", ".webmanifest")

# ◆ Academia — assets del personaje (plan Task 5): el GIF animado y su
# PNG hermano (prefers-reduced-motion) viven en training/academy/img/
# con el hash sha256[:8] en el nombre. Las claves salen de un glob de
# ARCHIVOS REALES: el request nunca construye rutas → traversal
# imposible por diseño.
ACADEMY_IMG = ROOT / "training" / "academy" / "img"
for _p in sorted(ACADEMY_IMG.glob("*")):
    if _p.suffix in (".gif", ".png"):
        STATIC[f"/img/academy/{_p.name}"] = \
            f"../training/academy/img/{_p.name}"


# ── Guard de Host/Origin (CSRF y DNS rebinding) ──────────────────────
# El server no tiene login: lo protege estar en loopback. Pero una página
# cualquiera que el usuario visite puede (a) mandar un POST "simple"
# (text/plain) a http://127.0.0.1:8099/api/... sin preflight, y (b) con DNS
# rebinding hacer que su dominio resuelva a 127.0.0.1 y leer las respuestas.
# Ambos se cortan mirando las cabeceras que el navegador no deja falsear.

def _host_name(host):
    """Hostname de un header Host (sin puerto, en minúsculas), o None."""
    host = host.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        return host[1:end] if end > 0 else None
    if host.count(":") == 1:
        host = host.split(":")[0]
    return host or None


def _host_allowed(host):
    name = _host_name(host)
    if name is None:
        return False
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(name)   # un literal IP no se puede rebindear
        return True
    except ValueError:
        return False


def _request_allowed(headers, post):
    """None si el request puede seguir; si no, el mensaje del 403.

    Host: `localhost`, `*.localhost` o un literal IP (IPv4 / [v6]); un
    dominio se rechaza (rebinding necesita uno). Sin Host se permite
    (HTTP/1.0, tests). Sólo en POST: si viene Origin, su host:puerto tiene
    que ser el del Host; y `Sec-Fetch-Site: cross-site` se rechaza. Sin
    Origin se permite (fetch same-origin de motores viejos, curl, tests).
    """
    host = headers.get("Host")
    if host is not None and not _host_allowed(host):
        return i18n_msg.tr("srv.dispatch.host.blocked")
    if post:
        origin = headers.get("Origin")
        if origin is not None:
            if host is None or urlparse(origin).netloc.lower() != host.strip().lower():
                return i18n_msg.tr("srv.dispatch.origin.blocked")
        if (headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site":
            return i18n_msg.tr("srv.dispatch.origin.blocked")
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "SOCSim/1.0"

    def log_message(self, fmt, *args):
        # `send_error` (requests malformados, método HTTP desconocido) llama
        # a `log_message` con un `args[0]` que NO es la request line -- ej.
        # `log_error("code %d, message %s", code, message)` manda un
        # `HTTPStatus`/int primero. Sin este chequeo de tipo, ese camino
        # tira `TypeError: argument of type 'HTTPStatus' is not iterable` y
        # tumba el manejo de ESA conexión (encontrado en vivo: un cliente
        # mandando requests mal formados contra :8099 disparaba esto en
        # ráfaga y dejaba el server mono-hilo atascado).
        if args and isinstance(args[0], str) and "/api/" in args[0]:
            sys.stderr.write(f"  {args[0]}\n")

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # Caché: sólo el asset versionado de ◆ Academia (hash en el
        # nombre = URL inmutable, plan Task 5) — el carve-out queda
        # limitado por regex al patrón versionado. Todo lo demás sigue
        # sin cachear: la consola refleja el estado de la sesión en disco.
        upath = urlparse(self.path).path
        cache = ("public, max-age=31536000, immutable"
                 if re.fullmatch(r"/img/academy/hacker-[0-9a-f]{8}\.(gif|png)",
                                 upath)
                 else "no-store")
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            self.wfile.write(data)
        except ConnectionError:
            # El browser abortó la descarga a mitad (Ctrl+F5, cambio de
            # pantalla): WinError 10053/10054. socketserver lo traga por
            # request igual y sigue sirviendo, pero imprime un traceback
            # que parece fatal en la terminal del usuario.
            return

    def _json(self, code, obj):
        self._send(code, dumps(obj), "application/json; charset=utf-8")

    def _blocked(self, post):
        """403 si el Host/Origin no es de la consola (ver _request_allowed)."""
        err = _request_allowed(self.headers, post)
        if err is None:
            return False
        self._json(403, {"ok": False, "error": err})
        return True

    def do_GET(self):
        # Idioma de la respuesta: se fija ANTES de cualquier salida
        # temprana (spec i18n Fase 3). Sin header → es, siempre.
        i18n_msg.set_lang(self.headers.get("X-Lang"))
        if self._blocked(False):
            return
        path = urlparse(self.path).path

        if path in ROUTES:
            gate_err = _analysis_gate_error(path)
            if gate_err is not None:
                return self._json(200, gate_err)
            if path in READ_ONLY:
                try:
                    return self._json(200, ROUTES[path]({}))
                except Exception as e:  # noqa: BLE001
                    # Mismo molde que do_POST (code review 2026-11-16):
                    # un bug del handler no debe cortar la conexión del
                    # analista -- antes un handler que revientaba mataba
                    # el socket y el cliente veía RemoteDisconnected.
                    sys.stderr.write(
                        f"  ERROR en {path}: {type(e).__name__}: {e}\n")
                    return self._json(
                        500, {"ok": False,
                              "error": i18n_msg.tr("srv.dispatch.error.interno", p1=type(e).__name__)})
            return self._json(405, {"ok": False, "error": i18n_msg.tr("srv.dispatch.post.only")})

        if path in STATIC:
            f = HERE / STATIC[path]
            if not f.exists():
                return self._json(404, {"ok": False,
                                        "error": i18n_msg.tr("srv.dispatch.falta", p1=STATIC[path])})
            ctype = (mimetypes.guess_type(f.name)[0]
                     or "application/octet-stream")
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            return self._send(200, f.read_bytes(), ctype)

        self._json(404, {"ok": False, "error": i18n_msg.tr("srv.dispatch.not.found")})

    def do_POST(self):
        # Mismo orden que do_GET: el idioma antes de cualquier respuesta
        # temprana, para que un header viejo no quede pegado al siguiente
        # request (spec i18n Fase 3).
        i18n_msg.set_lang(self.headers.get("X-Lang"))
        path = urlparse(self.path).path

        # El body se drena ANTES de cualquier respuesta temprana: cerrar
        # un socket dejando bytes sin leer dispara un RST en Windows y el
        # cliente ve "conexión abortada" (10053) en lugar del 404/400 que
        # le corresponde. Sólo se PARSEA más abajo, después del gate.
        try:
            length = int(self.headers.get("Content-Length") or 0)
            # Un body enorme (una página ajena puede mandar un POST `no-cors`
            # de cualquier tamaño) no se carga en memoria para rechazarlo:
            # el único que lleva archivos es el import, con tope MAX_IMPORT_B64.
            if length > MAX_BODY_BYTES:
                self.close_connection = True
                return self._json(413, {"ok": False,
                                        "error": i18n_msg.tr("srv.zip.from.payload.archivo.demasiado.grande")})
            cuerpo = self.rfile.read(length) if length > 0 else b""
        except (ValueError, OSError) as e:
            return self._json(400, {"ok": False,
                                    "error": i18n_msg.tr("srv.dispatch.body.ilegible", e=e)})

        if self._blocked(True):
            return

        handler = ROUTES.get(path)
        if handler is None:
            return self._json(404, {"ok": False, "error": i18n_msg.tr("srv.dispatch.not.found")})

        gate_err = _analysis_gate_error(path)
        if gate_err is not None:
            return self._json(200, gate_err)

        try:
            payload = json.loads(cuerpo or b"{}")
        except (ValueError, json.JSONDecodeError) as e:
            return self._json(400, {"ok": False, "error": i18n_msg.tr("srv.dispatch.json.invalido", e=e)})

        if not isinstance(payload, dict):
            return self._json(400, {"ok": False,
                                    "error": i18n_msg.tr("srv.dispatch.cuerpo.tiene.que")})

        try:
            result = handler(payload)
            # Mecanismo aditivo (plan Task 4): un handler puede pedir un
            # código distinto de 200 (404/400 de Academia) sin que los
            # handlers viejos cambien de comportamiento.
            if isinstance(result, dict) and "__status__" in result:
                return self._json(int(result.pop("__status__")), result)
            return self._json(200, result)
        except Exception as e:  # noqa: BLE001
            # Un bug del servidor no debe tumbar la sesión del analista.
            sys.stderr.write(f"  ERROR en {path}: {type(e).__name__}: {e}\n")
            return self._json(500, {"ok": False,
                                    "error": i18n_msg.tr("srv.dispatch.error.interno", p1=type(e).__name__)})


def main():
    host, port, warning = parse_args(sys.argv[1:])
    _seed_seen_if_fresh()       # antes de cualquier request: PROGRESS sigue vacío
    stack = LAB.config["stack"]

    # Precalentar: que la primera query del analista no pague el renderizado.
    engine = LAB.engine(stack)
    for source in engine.available_sources():
        engine.rows_for_source(source)

    # El título presenta el PROYECTO, no el escenario activo: el caso
    # ya se ve al entrar a la consola, y el banner quedaba desactualizado
    # cada vez que el puntero cambiaba (2026-12-11, pedido en revisión).
    print(f"\n{'=' * 68}")
    print("  CONSOLA SOC — Práctica de Analista SOC")
    print(f"{'=' * 68}\n")
    print("  Entrenamiento con exámenes por módulo, investigación de casos")
    print("  reales en una empresa ficticia (ACME) y entrevistas técnicas.")
    print("  Los eventos viven en este proceso: el navegador sólo recibe")
    print("  las filas de las queries que escribís (§15.3).\n")
    if warning:
        print(warning + "\n")
    print(f"  →  http://{host}:{port}\n")
    print("  Ctrl+C para cortar.\n")

    # El primer load de la consola dispara un burst de ~15 estáticos
    # (three + addons + GLB) contra este HTTPServer single-thread: con el
    # backlog default de socketserver (5) el browser recibe ERR_CONNECTION_
    # REFUSED en los que no entran, el import dinámico de org-building.js
    # revienta y la pantalla de Organización no abre. Cola 128: se
    # serializan (más lento) pero no se rechazan.
    HTTPServer.request_queue_size = 128
    server = HTTPServer((host, port), Handler)
    global BOUND_HOST, HTTPD
    BOUND_HOST, HTTPD = host, server
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Consola cerrada. Tu sesión quedó guardada.\n")
        server.server_close()
    # Reinicio pedido por "Actualizar": el hilo hace server_close() y exec;
    # main espera para no terminar el proceso antes de que relance.
    if _RESTART["thread"] is not None:
        _RESTART["thread"].join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
