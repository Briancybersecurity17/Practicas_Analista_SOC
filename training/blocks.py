"""
El camino de entrenamiento como siete bloques (SPEC-v2 §3.2; B6 desde
el plan 2026-12-12).

POR QUÉ ESTE MÓDULO EXISTE APARTE DE track.py
─────────────────────────────────────────────
`track.py` sabe de ejercicios: cargarlos, verificar una query, revelar la
solución. Eso no cambia.

Lo que falta es el **camino**: siete tramos, cada uno con una pregunta que
responde, y cada uno mezclando cosas de distinta naturaleza — fichas de
lectura, ejercicios de query, drills de criterio, casos de escalado. Un bloque
no es un nivel de dificultad; es un tramo.

La distinción tiene una consecuencia concreta: T1-5 es un T1 para el motor y
un ítem del bloque 2 para el camino, y las dos cosas son ciertas a la vez.
Renombrar los niveles habría cambiado los IDs T1-4..T1-8, y con ellos la CLI,
el puente de errores y buena parte de los tests, sin que el alumno gane nada.

LO QUE NO HACE
──────────────
No corrige nada. La corrección de un ejercicio sigue en `track.verify`, la de
un drill en `drill.grade` y la de un escalado en `escalate.grade`. Acá se
resuelve QUÉ contiene cada bloque y CÓMO VA el alumno; calificar es de otro.

Esa frontera es la que evita el bug que ya nos pasó en la v1: dos lugares
calificando el mismo ejercicio terminan calificando distinto, y el alumno no
sabe a cuál creerle.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
# simulations.py vive en la raíz del repo, al lado de drill.py/escalate.py
# (no en training/) — mismo motivo que ellos: una CLI standalone, si
# existiera algún día, lo importaría igual sin pasar por training/.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

_ENGINE = Path(__file__).resolve().parent.parent / "engine"
if str(_ENGINE) not in sys.path:
    sys.path.insert(0, str(_ENGINE))
from content_lang import load_content_yaml  # noqa: E402  (contenido por idioma)

import exam  # noqa: E402
import sigma_steps  # noqa: E402
import track  # noqa: E402

# i18n_msg vive en engine/ (spec i18n Fase 3): acá sólo estaban
# training/ y la raíz.
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

import i18n_msg  # noqa: E402  (tr() de los mensajes, spec i18n Fase 3)

# Los `kind` que un ítem puede tener. Un kind desconocido es un error de
# carga: un bloque con un paso que nadie sabe mostrar se nota acá, no tres
# pantallas después.
KINDS = ("card", "exercise", "drill", "escalation", "simulation",
         "rule", "decision")

# Qué bloques gatean el modo análisis: LOS SIETE, cada uno con su examen
# de cierre aprobado (spec 2026-12-10 §6; B6 desde el plan 2026-12-12).
#
# HISTORIA DEL UMBRAL, porque el error viejo no se olvida: era (B0, B1)
# y una auditoría pedagógica (soc-mentor, 2026-11-09) encontró que dejaba
# entrar a un caso real sin haber tocado nunca agregación ni pivoteo —
# "nadie debería ver una alerta antes de poder responderla", la misma
# regla que ya aplicaba `progress_track` con T0+T1, traducida a bloques.
# Subió a (B0..B3) ese día. El 2026-12-10 sube a los seis: con los
# exámenes de cierre, aprobar el de B4/B5 también es umbral, y la vieja
# justificación de "B4/B5 siguen opcionales, esa decisión se practica en
# vivo con el ticket del caso real" ya no sostiene el candado. El
# 2026-12-12 agrega B6: detección (Sigma) es el umbral de L2, no una
# materia optativa — un alumno que sabe escribir queries pero no escribir
# una regla que dure no está listo para analizar alertas.
#
# Los pasos del camino ya no cuentan directamente para abrir el modo
# análisis: lo que cuentan es cómo encadenan el camino. Desbloquean el
# examen de su bloque (no se rinde un examen de un bloque incompleto) y
# el Gate A encadena los bloques (el siguiente se abre con el anterior
# completo y su examen aprobado).
GATE_BLOCKS = ("B0", "B1", "B2", "B3", "B4", "B5", "B6")


# ── Carga ──────────────────────────────────────────────────────────────

def load_blocks(path=None):
    path = Path(path) if path else HERE / "blocks.yaml"
    return load_content_yaml(path)


def load_event_ids(path=None):
    path = Path(path) if path else HERE / "event-ids.yaml"
    return load_content_yaml(path)


def load_atomic_tests(path=None):
    path = Path(path) if path else HERE / "atomic-tests.yaml"
    return load_content_yaml(path)


def load_telemetry_architecture(path=None):
    path = Path(path) if path else HERE / "telemetry-architecture.yaml"
    return load_content_yaml(path)


def load_forensic_triage(path=None):
    path = Path(path) if path else HERE / "forensic-triage.yaml"
    return load_content_yaml(path)


def load_sysmon_reference(path=None):
    path = Path(path) if path else HERE / "sysmon-reference.yaml"
    return load_content_yaml(path)


def load_powershell_triage(path=None):
    path = Path(path) if path else HERE / "powershell-triage.yaml"
    return load_content_yaml(path)


def load_drills(path=None):
    path = Path(path) if path else HERE / "action-drills.yaml"
    return load_content_yaml(path)


def load_escalations(path=None):
    path = Path(path) if path else HERE / "escalation-cases.yaml"
    return load_content_yaml(path)


def load_simulations(path=None):
    if path:
        return load_content_yaml(Path(path))["situations"]
    import simulations as sim_engine
    return sim_engine.load_simulations()


# ── Catálogo "Campos del lab" (◆ Referencias) ─────────────────────────
#
# Lo que el alumno mira ANTES de los ejercicios de B1: qué columna tiene
# cada tabla, en KQL y SPL. Los nombres de columna son el conocimiento que
# T1/T2 evalúan, así que no pueden vivir dentro del ejercicio — viven en
# una referencia abrible desde cualquier pantalla.

# Glosa de una línea por campo neutral: la columna "¿qué me responde?" del
# catálogo ("cuándo pasó", "qué hizo exactamente"). `schema/event-types.yaml`
# trae descripciones técnicas y por tipo ("El otro extremo cuando
# direction=outbound…"); acá se necesita la respuesta corta que le sirve a
# un alumno eligiendo columnas. El test `training/test_lab_fields.py`
# exige glosa para TODA clave neutral de los mappings — y ninguna glosa
# huérfana: si agregás un campo a kql.yaml/spl.yaml, agregá su glosa acá.
NEUTRAL_GLOSSES = {
    # comunes (mapping["common"])
    "ts": "cuándo pasó",
    "host": "en qué equipo",
    "user": "con qué cuenta (DOMINIO\\usuario)",
    # process_creation
    "parent.image": "ruta completa del proceso padre",
    "parent.name": "nombre del proceso padre",
    "parent.pid": "PID del proceso padre",
    "process.image": "ruta completa del ejecutable",
    "process.name": "nombre del ejecutable",
    "process.pid": "PID del proceso",
    "process.cmdline": "qué hizo exactamente (línea de comandos)",
    "integrity": "nivel de integridad del proceso (Low…System)",
    "hashes.sha256": "hash SHA256 del ejecutable",
    # network_connection
    "dst.ip": "IP del otro extremo",
    "dst.port": "puerto del otro extremo",
    "dst.hostname": "dominio o host al que se conecta",
    "protocol": "protocolo (tcp/udp)",
    "direction": "si la conexión salió o entró",
    # dns_query
    "query": "dominio consultado",
    "answer": "respuesta DNS (IP resuelta)",
    "record_type": "tipo de registro DNS (A, AAAA, CNAME…)",
    # file_create
    "file.path": "ruta completa del archivo",
    "file.name": "nombre del archivo",
    # registry_set
    "registry.key": "clave de registro escrita",
    "registry.value": "nombre del valor escrito",
    "registry.data": "contenido escrito en el valor",
    # web_request
    "method": "método HTTP (GET, POST…)",
    "url": "URL pedida",
    "status_code": "código de respuesta HTTP",
    "user_agent": "cliente que hizo la acción (navegador, app…)",
    "src.ip": "IP de origen",
    "bytes": "tamaño de la respuesta en bytes",
    "src.port": "puerto de origen (solo SPL en este lab)",
    # kerberos (4768/4769)
    "requester": "cuenta que pidió el ticket",
    "service_account": "cuenta de servicio dueña del SPN",
    "ticket_encryption_type": "tipo de cifrado del ticket (0x17=RC4, 0x12=AES256)",
    "status": "resultado de la solicitud (0x0 = éxito)",
    # cloud_signin (Entra ID)
    "user_principal_name": "cuenta en la nube (UPN)",
    "ip_address": "IP de origen del inicio de sesión",
    "app_display_name": "aplicación a la que se inició sesión",
    "result_type": "resultado del inicio de sesión (0 = éxito)",
    "result_description": "detalle del resultado",
    "client_app_used": "cliente usado (navegador, IMAP…)",
    "session_id": "ID de sesión",
    "unique_token_identifier": "ID único del token",
    "is_interactive": "true = el usuario escribió credenciales",
    "authentication_requirement": "qué exigía la autenticación",
    "conditional_access_status": "estado de los controles condicionales",
    "location_country": "país desde el que se conectó",
    "autonomous_system_number": "AS de red de origen",
    "risk_event_types_v2": "tipos de riesgo detectados",
    "risk_level_during_signin": "nivel de riesgo durante el inicio de sesión",
    # mailbox_audit (Exchange Online)
    "operation": "operación ejecutada (New-InboxRule, Send…)",
    "user_id": "cuenta que ejecutó la operación",
    "client_ip": "IP del cliente",
    "parameters": "parámetros de la operación (multivalor)",
    "object_id": "objeto afectado (buzón, regla, mensaje)",
    "client_info_string": "cliente de Outlook/EWS/IMAP que hizo la operación",
    "mailbox_owner_upn": "dueño del buzón",
    "app_access_context.aad_session_id": "session ID de Entra del token",
    "item.subject": "asunto del mensaje",
    # fila sintética: ver load_lab_fields()
    "event_id": "qué tipo de evento es (4768, 4769, 1, 3…)",
}


# Las mismas glosas en inglés (2026-12-24). test_lab_fields exige una por
# cada clave de NEUTRAL_GLOSSES.
NEUTRAL_GLOSSES_EN = {
    "ts": "when it happened",
    "host": "on which endpoint",
    "user": "with which account (DOMAIN\\user)",
    "parent.image": "full path of the parent process",
    "parent.name": "parent process name",
    "parent.pid": "parent process PID",
    "process.image": "full path of the executable",
    "process.name": "executable name",
    "process.pid": "process PID",
    "process.cmdline": "exactly what it did (command line)",
    "integrity": "process integrity level (Low…System)",
    "hashes.sha256": "SHA256 hash of the executable",
    "dst.ip": "IP of the other end",
    "dst.port": "port of the other end",
    "dst.hostname": "domain or host it connects to",
    "protocol": "protocol (tcp/udp)",
    "direction": "whether the connection went out or came in",
    "query": "domain queried",
    "answer": "DNS answer (resolved IP)",
    "record_type": "DNS record type (A, AAAA, CNAME…)",
    "file.path": "full path of the file",
    "file.name": "file name",
    "registry.key": "registry key written",
    "registry.value": "name of the value written",
    "registry.data": "content written to the value",
    "method": "HTTP method (GET, POST…)",
    "url": "requested URL",
    "status_code": "HTTP response code",
    "user_agent": "client that made the request (browser, app…)",
    "src.ip": "source IP",
    "bytes": "response size in bytes",
    "src.port": "source port (SPL only in this lab)",
    "requester": "account that requested the ticket",
    "service_account": "service account that owns the SPN",
    "ticket_encryption_type": "ticket encryption type (0x17=RC4, 0x12=AES256)",
    "status": "result of the request (0x0 = success)",
    "user_principal_name": "cloud account (UPN)",
    "ip_address": "source IP of the sign-in",
    "app_display_name": "application signed in to",
    "result_type": "sign-in result (0 = success)",
    "result_description": "result details",
    "client_app_used": "client used (browser, IMAP…)",
    "session_id": "session ID",
    "unique_token_identifier": "unique token ID",
    "is_interactive": "true = the user typed credentials",
    "authentication_requirement": "what the authentication required",
    "conditional_access_status": "status of the conditional access controls",
    "location_country": "country it connected from",
    "autonomous_system_number": "source network AS",
    "risk_event_types_v2": "risk types detected",
    "risk_level_during_signin": "risk level during the sign-in",
    "operation": "operation run (New-InboxRule, Send…)",
    "user_id": "account that ran the operation",
    "client_ip": "client IP",
    "parameters": "operation parameters (multivalued)",
    "object_id": "affected object (mailbox, rule, message)",
    "client_info_string": "Outlook/EWS/IMAP client that ran the operation",
    "mailbox_owner_upn": "mailbox owner",
    "app_access_context.aad_session_id": "Entra session ID of the token",
    "item.subject": "message subject",
    "event_id": "which event type it is (4768, 4769, 1, 3…)",
}


def _lang_en():
    """True con la app en inglés (i18n_msg); sin él, castellano."""
    try:
        import i18n_msg
    except ImportError:  # pragma: no cover
        return False
    return i18n_msg.get_lang() == "en"


def load_lab_fields(kql_path=None, spl_path=None, types_path=None):
    """
    El catálogo "Campos del lab": una entrada por tabla KQL del lab, con
    sus columnas en los dos stacks.

    QUÉ DEVUELVE
    ────────────
    {"tables": [
        {"kql": "DeviceProcessEvents",
         "desc": "Los procesos que arrancan en los equipos: …",
         "sources": [{"type": "process_creation",
                      "spl": "index=endpoint sourcetype=\"Sysmon:ProcessCreate\"",
                      # además, cuando aplica:
                      "spl_event": "EventID=1", "kql_event": "EventID == 4769",
                      "kql_filter": "ActionType == \"DnsQueryResponse\"",
                      "os": {"linux": "sysmon:linux"}}],
         "rows": [{"neutral": "ts", "kql": "Timestamp", "spl": "_time",
                   "gloss": "cuándo pasó"}]}]}

    En `rows`, `kql` o `spl` puede ser None cuando el otro stack no tiene
    esa columna mapeada (la UI lo muestra como "—"). `desc` es la frase
    "para qué es" de la pestaña (kql.yaml `table_docs`): el alumno elige
    la tabla sin tener que abrirla. La fila `event_id` es
    sintética: EventID/EventCode (o `category` en cloud) no es un campo de
    `fields`, pero es la columna con la que se distinguen tipos que
    comparten tabla — y los ejercicios de Kerberos la usan.

    POR QUÉ SE DERIVA Y NO SE ESCRIBE A MANO
    ────────────────────────────────────────
    El catálogo es "lo que necesitás saber antes de los ejercicios": si
    estuviera escrito aparte, la primera columna renombrada en kql.yaml lo
    dejaría mintiendo. Una sola verdad: schema/mappings/*.yaml (SPEC §2).
    """
    def _read(path, default):
        p = Path(path) if path else Path(default)
        return yaml.safe_load(p.read_text(encoding="utf-8"))

    kql = _read(kql_path, ROOT / "schema" / "mappings" / "kql.yaml")
    spl = _read(spl_path, ROOT / "schema" / "mappings" / "spl.yaml")
    etypes = _read(types_path, ROOT / "schema" / "event-types.yaml")

    # "Para qué es" de cada pestaña (kql.yaml `table_docs`): una frase
    # para elegir la tabla sin abrirla. Si falta, la UI pinta la tabla
    # sin descripción — la cobertura la chequea test_lab_fields §7.
    en = _lang_en()
    docs = {name: (txt or "").strip()
            for name, txt in (kql.get("table_docs_en" if en else "table_docs")
                              or {}).items()}
    glosses = NEUTRAL_GLOSSES_EN if en else NEUTRAL_GLOSSES

    k_tables = kql.get("tables") or {}
    s_tables = spl.get("tables") or {}
    only_k = set(k_tables) - set(s_tables)
    only_s = set(s_tables) - set(k_tables)
    if only_k or only_s:
        raise ValueError(
            "kql.yaml y spl.yaml declaran tipos distintos: "
            f"solo en KQL {sorted(only_k)}, solo en SPL {sorted(only_s)}")

    tables, by_kql, seen = [], {}, {}
    for etype, ks in k_tables.items():
        ss = s_tables[etype]
        name = ks["table"]
        if name not in by_kql:
            entry = {"kql": name, "desc": docs.get(name, ""),
                     "sources": [], "rows": []}
            by_kql[name] = entry
            seen[name] = set()
            tables.append(entry)
        entry, mark = by_kql[name], seen[name]

        # ── la base de búsqueda SPL de este tipo, y lo que la distingue
        base = f'index={ss["index"]} sourcetype="{ss["sourcetype"]}"'
        if ss.get("source"):
            base += f' source="{ss["source"]}"'
        src = {"type": etype, "spl": base}
        if ss.get("event_id") is not None:
            src["spl_event"] = (f'{ss.get("event_id_column", "EventID")}='
                                f'{ss["event_id"]}')
        if ks.get("event_id") is not None:
            src["kql_event"] = f'EventID == {ks["event_id"]}'
        if ks.get("filter"):
            src["kql_filter"] = ks["filter"]
        if ss.get("os_sourcetypes"):
            src["os"] = dict(ss["os_sourcetypes"])
        entry["sources"].append(src)

        def add(neutral, kcol, scol):
            key = (neutral, kcol, scol)
            if key in mark:
                return
            mark.add(key)
            entry["rows"].append({
                "neutral": neutral, "kql": kcol, "spl": scol,
                "gloss": glosses.get(neutral, ""),
            })

        # ── columnas comunes (ts/host/user), con sus overrides
        # host_required: false = los tipos cloud de SC-004: sin equipo ni
        # cuenta DOMINIO\usuario — la identidad viaja en su propio campo
        # (ver comentario de cloud_signin en kql.yaml).
        # user_required: false = Kerberos (SC-003): los 4768/4769 sí tienen
        # equipo (Computer) pero NO la cuenta genérica — quién pidió vive en
        # requester (TargetUserName). Sin este salto el catálogo prometía
        # AccountName/User y el motor rechazaba la query (error detectado,
        # 2026-12-18).
        tspec = (etypes.get("types") or {}).get(etype) or {}
        hostless = tspec.get("host_required") is False
        userless = tspec.get("user_required") is False
        for neutral in kql.get("common") or {}:
            if hostless and neutral in ("host", "user"):
                continue
            if userless and neutral == "user":
                continue
            kcol = (ks.get("common_override") or {}).get(
                neutral, (kql.get("common") or {})[neutral])
            scol = (ss.get("common_override") or {}).get(
                neutral, (spl.get("common") or {})[neutral])
            add(neutral, kcol, scol)

        # ── campos propios del tipo: unión de los dos mappings (SPL trae
        # un par de columnas que KQL no mapea, ej. src.port)
        k_fields = ks.get("fields") or {}
        s_fields = ss.get("fields") or {}
        for neutral in list(k_fields) + [n for n in s_fields
                                         if n not in k_fields]:
            add(neutral, k_fields.get(neutral), s_fields.get(neutral))

        # ── la columna que distingue tipos que comparten tabla
        if ks.get("event_id") is not None or ss.get("event_id") is not None:
            add("event_id",
                "EventID" if ks.get("event_id") is not None else None,
                ss.get("event_id_column")
                if ss.get("event_id") is not None else None)

    return {"tables": tables}


def cards_by_id(doc):
    return {c["id"]: c for c in doc.get("cards", [])}


# ── Resolución de ítems ────────────────────────────────────────────────
#
# Cada ítem del YAML es un `{kind, id}`. Resolverlo es encontrar su contenido
# en el archivo que corresponde y devolver la forma mínima que la UI necesita
# para pintarlo en el mapa: título, qué es, y nada de la respuesta.

def resolve_item(item, ctx):
    """
    Un ítem del bloque, listo para el mapa. SIN respuestas.

    `ctx` trae los documentos ya cargados (`cards`, `exercises`, `drills`,
    `escalations`) para no releer cuatro archivos por ítem.

    AISLAMIENTO: lo que vuelve de acá va al navegador. Para un drill se manda
    `signal`/`context` pero NUNCA `key`; para un escalado, `case` pero nunca
    `key`. Es la misma regla que ya aplicaba `api_drill_get`: mandar la clave
    y "no mostrarla" en el frontend es no tener aislamiento, porque está en el
    DOM y se lee con F12.
    """
    kind = item.get("kind")
    item_id = item.get("id")

    if kind not in KINDS:
        raise ValueError(
            f"Ítem '{item_id}' tiene kind '{kind}', que no existe. "
            f"Los válidos son: {', '.join(KINDS)}")

    if kind == "card":
        card = ctx["cards"].get(item_id)
        if not card:
            raise ValueError(f"La ficha '{item_id}' no está en blocks.yaml")
        return {
            "kind": "card",
            "id": item_id,
            "title": card["title"],
            "takeaway": card.get("takeaway", ""),
        }

    if kind == "exercise":
        level, found = track.find(ctx["exercises"], item_id)
        if not found:
            raise ValueError(
                f"El ejercicio '{item_id}' no está en exercises.yaml ni en "
                f"event-ids.yaml")
        text = found.get("task") or found.get("question", "")
        return {
            "kind": "exercise",
            "id": item_id,
            "level": level,
            "title": " ".join(text.strip().split())[:90],
            "teaches": (found.get("teaches") or "").strip().split("\n")[0],
            "interaction": "choice" if level == "T0" else "query",
        }

    if kind == "drill":
        found = next((d for d in ctx["drills"]["signals"]
                      if d["id"] == item_id), None)
        if not found:
            raise ValueError(
                f"La señal '{item_id}' no está en action-drills.yaml")
        return {
            "kind": "drill",
            "id": item_id,
            "title": " ".join(found["signal"].strip().split())[:90],
            "interaction": "matrix",
        }

    if kind == "escalation":
        found = next((c for c in ctx["escalations"]["cases"]
                      if c["id"] == item_id), None)
        if not found:
            raise ValueError(
                f"El caso '{item_id}' no está en escalation-cases.yaml")
        return {
            "kind": "escalation",
            "id": item_id,
            "title": " ".join(found["case"].strip().split())[:90],
            "interaction": "escalation",
        }

    if kind in ("rule", "decision"):
        # Los ejercicios Sigma viven en sigma-exercises.yaml, cargados
        # en ctx["sigma"]. Mismo aislamiento que drill/escalation: va
        # el título y la interacción, NUNCA la clave (key sale
        # recién post-respuesta, spec B6 D6).
        found = sigma_steps.find(ctx["sigma"]["exercises"], item_id)
        if not found:
            raise ValueError(
                f"El ejercicio Sigma '{item_id}' no está en "
                f"sigma-exercises.yaml")
        if kind == "rule":
            ok_mode = found.get("mode") in ("write", "fix")
        else:
            ok_mode = found.get("mode") == "decision"
        if not ok_mode:
            raise ValueError(
                f"El ejercicio '{item_id}' es mode "
                f"'{found.get('mode')}', no '{kind}'")
        return {
            "kind": kind,
            "id": item_id,
            "title": " ".join((found.get("title") or "").strip().split()),
            "interaction": kind,
        }

    found = next((s for s in ctx["simulations"]
                  if s["id"] == item_id), None)
    if not found:
        raise ValueError(
            f"La situación '{item_id}' no está en simulations.yaml")
    return {
        "kind": "simulation",
        "id": item_id,
        "title": " ".join(found["situation"].strip().split())[:90],
        "interaction": "sequence",
    }


def context(exercises=None):
    """Los documentos que `resolve_item` necesita, cargados una vez."""
    return {
        "cards": cards_by_id(load_blocks()),
        "exercises": exercises if exercises is not None
        else track.load_exercises(),
        "drills": load_drills(),
        "escalations": load_escalations(),
        "simulations": load_simulations(),
        "sigma": sigma_steps.load(),
    }


def find_card(card_id, doc=None):
    """La ficha completa, con su cuerpo. Una ficha no tiene respuesta que
    proteger: es material de lectura, va entera."""
    doc = doc if doc is not None else load_blocks()
    return cards_by_id(doc).get(card_id)


def find_block(block_id, doc=None):
    doc = doc if doc is not None else load_blocks()
    wanted = (block_id or "").strip().upper()
    for block in doc.get("blocks", []):
        if block["id"].upper() == wanted:
            return block
    return None


def all_items(doc=None):
    """Todos los ítems del camino, en orden, como tuplas (bloque, ítem)."""
    doc = doc if doc is not None else load_blocks()
    out = []
    for block in doc.get("blocks", []):
        for item in block.get("items", []):
            out.append((block["id"], item))
    return out


# ── El mapa del camino ─────────────────────────────────────────────────

def block_map(doc, ctx, done, exams=None):
    """
    Los siete bloques con su avance. Es lo que pinta la pantalla.

    `done` es un callable `(kind, id) -> bool`: si ese ítem está hecho. Se
    pasa desde afuera porque el progreso de un ejercicio vive en
    `progress_track.json` y el de un drill en la sesión del lab — dos
    almacenamientos distintos que este módulo no tiene por qué conocer.

    `exams` es `exam.summary(...)` (o None): trae las notas de los
    exámenes de cierre. Con None todo bloque viaja con `exam: None` —
    retrocompatible con cualquier caller que todavía no pase notas, y
    además cierra el gate: sin datos de examen no se abre nada.

    Por bloque ACTIVO:
      block["exam"]    = None | {"best", "attempts", "passed",
                                 "available", "reason"}
      block["locked"]  = bool  (Gate A: el anterior completo y aprobado)
      block["reason"]  = str | None (qué falta para destrabar)
    Bloque `pending`: exam=None, locked=False, reason=None — fuera de los
    cálculos igual que de `total_done`/`total_items`.
    `mapped["final_exam"]` = None | {"best", "attempts", "passed",
                                     "distinction", "available", "reason"}

    Un bloque `pending` viaja con su aviso y sin ítems. Se muestra en el
    mapa a propósito: que se vea lo que falta del camino es información,
    y esconderlo haría que el alumno crea que terminó.
    """
    blocks = []
    activos = []
    total_done = total_items = 0
    prev = None  # estado del último bloque activo visto (Gate A)

    for block in doc.get("blocks", []):
        items = []
        for raw in block.get("items", []):
            resolved = resolve_item(raw, ctx)
            resolved["done"] = bool(done(resolved["kind"], resolved["id"]))
            items.append(resolved)

        count = sum(1 for i in items if i["done"])
        pending = block.get("status") == "pending"
        # Un bloque sin ítems no está "completo": está pendiente. Sin esta
        # distinción B5 contaría como terminado y el camino se vería hecho
        # al 100% con un sexto del contenido sin construir.
        complete = bool(items) and count == len(items)

        if pending:
            # Fuera de todo: sin examen, sin lock, y rompe la cadena del
            # Gate A — no se puede exigir el examen de un bloque que no
            # existe (spec §6, "Bloques pending").
            locked, reason, exam_state = False, None, None
            prev = None
        else:
            locked, reason = _gate_a(prev, block["id"], exams)
            exam_state = _exam_state(block, complete, count, exams)
            prev = {"id": block["id"], "complete": complete,
                    "passed": bool(exam_state and exam_state["passed"])}

        blocks.append({
            "id": block["id"],
            "title": block["title"],
            "question": block["question"],
            "teaches": (block.get("teaches") or "").strip(),
            "note": (block.get("note") or "").strip(),
            "pending": pending,
            "items": items,
            "done": count,
            "total": len(items),
            "complete": complete,
            "exam": exam_state,
            "locked": locked,
            "reason": reason,
        })

        if not pending:
            if block["id"] in GATE_BLOCKS:
                activos.append(block["id"])
            total_done += count
            total_items += len(items)

    return {
        "blocks": blocks,
        "done": total_done,
        "total": total_items,
        "final_exam": _final_state(exams, activos),
    }


def _exam_state(block, complete, count, exams):
    """
    El estado del examen de cierre de un bloque activo, o None sin datos.

    `available` es que los estéchos del bloque estén todos hechos: no se
    rinde un examen de un bloque incompleto. La nota (`best`) viaja igual
    aunque no esté disponible — si el archivo la tiene, es real.
    """
    if exams is None:
        return None

    st = exams["exams"].get(block["id"]) or {
        "best": None, "attempts": 0, "passed": False}

    if complete:
        reason = None
    else:
        faltan = len(block.get("items") or []) - count
        reason = (i18n_msg.tr("srv.pathway.step.remain.one",
                              id=block["id"])
                  if faltan == 1
                  else i18n_msg.tr("srv.pathway.steps.remain",
                                   n=faltan, id=block["id"]))

    return {
        "best": st["best"],
        "attempts": st["attempts"],
        "passed": st["passed"],
        "available": complete,
        "reason": reason,
    }


def _gate_a(prev, block_id, exams):
    """
    Gate A: el bloque se destraba con el anterior completo y su examen
    aprobado (spec §6). Comportamiento nuevo — hoy no hay bloqueo
    secuencial entre bloques.

    `prev` es None cuando no hay anterior (B0 nunca está locked) o cuando
    el anterior era `pending` (no se le puede exigir examen a un bloque
    que no existe).
    """
    if prev is None:
        return False, None
    if not prev["complete"]:
        return True, i18n_msg.tr("srv.pathway.complete.prev", id=prev["id"])
    if not prev["passed"]:
        # Sin datos de examen (`exams=None`) también cae acá: lo que no
        # se puede verificar no se aprueba.
        return True, i18n_msg.tr("srv.pathway.pass.prev.exam", id=prev["id"])
    return False, None


def _final_state(exams, activos=None):
    """
    El examen final, o None si no hay datos de examen.

    `activos` son los ids de los bloques que gatean (los no pending).
    Un bloque pending no exige examen ni gatea a nadie (spec §6): si el
    final exigiera los 7 exámenes con uno pending, el Gate B quedaría
    cerrado para siempre — se habilita con todos los ACTIVOS aprobados.
    """
    if exams is None:
        return None

    fin = exams.get("final") or {
        "best": None, "attempts": 0, "passed": False, "distinction": False}

    exigidos = list(exam.BLOCKS) if activos is None else list(activos)
    modulos = exams.get("exams") or {}
    aprobados = sum(1 for b in exigidos
                    if (modulos.get(b) or {}).get("passed"))
    disponible = aprobados >= len(exigidos)
    return {
        **fin,
        "available": disponible,
        "reason": None if disponible
        else i18n_msg.tr("srv.pathway.pass.all.exams", n=len(exigidos)),
    }


def resume_item(mapped):
    """
    El primer ítem sin hacer: dónde retomar.

    Salta los bloques pendientes —no se puede retomar lo que no existe— y
    devuelve None si está todo hecho, para que la UI muestre el camino
    completo en vez de abrir un ítem.
    """
    for block in mapped["blocks"]:
        if block["pending"]:
            continue
        for item in block["items"]:
            if not item["done"]:
                return {"block": block["id"], **item}
    return None


def gate(mapped):
    """
    ¿Puede entrar al modo análisis? (Gate B)

    Devuelve el estado completo, no un booleano: la pantalla tiene que poder
    decir QUÉ falta. Un candado sin explicación es el mismo problema de
    onboarding con otra cara.

    Ya no cuenta ítems, cuenta NOTAS: el Gate A encadena el camino (para
    tomar el examen de B1 hay que haber terminado B1 entero), así que
    "7 exámenes >= 70% implica todos los pasos hechos". Lo que falta se
    dice en texto legible — "examen de B2 sin aprobar (mejor 50%, falta
    70%)" — y no en ids de paso que el alumno tiene que traducir.
    """
    activos = [b for b in mapped["blocks"]
               if b["id"] in GATE_BLOCKS and not b["pending"]]

    missing = []
    done = 0
    for block in activos:
        st = block.get("exam")
        if st is not None and st["passed"]:
            done += 1
        else:
            # Sin datos (`exam is None`) cuenta como sin rendir: lo que
            # no se puede verificar no se aprueba.
            missing.append(_falta(i18n_msg.tr("srv.pathway.label.exam",
                                              id=block["id"]),
                                 st and st["best"], exam.PASS_MODULE))

    fin = mapped.get("final_exam")
    if fin is not None and fin["passed"]:
        done += 1
    else:
        missing.append(_falta(i18n_msg.tr("srv.pathway.label.final"),
                              fin and fin["best"],
                              exam.PASS_FINAL))

    # 7 módulos + el final. Los `pending` no gatean ni son gateados.
    required = len(activos) + 1

    return {
        "open": done == required,
        "missing": missing,
        "required": required,
        "done": done,
        "blocks": [b["id"] for b in activos],
        "titles": [b["title"].lower() for b in activos],
        "why": i18n_msg.tr("srv.gate.why", n=len(activos)),
    }


def _falta(etiqueta, best, umbral):
    """El mensaje de `missing`: sin rendir, o sin aprobar con la nota."""
    if best is None:
        return i18n_msg.tr("srv.pathway.missing.not.taken",
                           label=etiqueta, umbral=umbral)
    return i18n_msg.tr("srv.pathway.missing.not.passed",
                       label=etiqueta, best=best, umbral=umbral)


def validate(doc=None, ctx=None):
    """
    Que todo ID del YAML exista de verdad.

    Se corre en los tests y al arrancar el server. Un bloque que referencia un
    ejercicio borrado tiene que fallar al cargar, no al hacer clic: el camino
    es la puerta de entrada del simulador, y una puerta que se rompe a mitad
    de camino es el fallo de onboarding de la v1 otra vez.

    Devuelve la lista de problemas; vacía significa que está sano.
    """
    doc = doc if doc is not None else load_blocks()
    ctx = ctx if ctx is not None else context()
    problems = []

    seen = {}
    for block in doc.get("blocks", []):
        if not block.get("items") and block.get("status") != "pending":
            problems.append(
                f"El bloque {block['id']} no tiene ítems y no está marcado "
                f"como pending")

        for raw in block.get("items", []):
            try:
                resolve_item(raw, ctx)
            except ValueError as e:
                problems.append(str(e))
                continue

            key = (raw["kind"], raw["id"])
            if key in seen:
                problems.append(
                    f"{raw['id']} aparece en {seen[key]} y en {block['id']}; "
                    f"un ítem repetido se cuenta dos veces en el avance")
            else:
                seen[key] = block["id"]

    # Un ejercicio que existe pero que ningún bloque usa es invisible en el
    # camino: se puede llegar por el puente de errores, pero nadie lo
    # encuentra navegando.
    used = {i for (kind, i) in seen if kind == "exercise"}
    for eid in track.all_ids(ctx["exercises"]):
        if eid not in used:
            problems.append(
                f"El ejercicio {eid} no está en ningún bloque: existe pero no "
                f"se puede llegar desde el camino")

    # Mismo espejo para los ejercicios Sigma (B6): write/fix/decision
    # que existen en sigma-exercises.yaml sin paso en el camino.
    used_sigma = {i for (kind, i) in seen
                  if kind in ("rule", "decision")}
    for ex in ctx["sigma"]["exercises"]:
        if ex["id"] not in used_sigma:
            problems.append(
                f"El ejercicio Sigma {ex['id']} no está en ningún bloque: "
                f"existe pero no se puede llegar desde el camino")

    return problems
