"""
Genera el dataset de SC-004 (robo de sesión AiTM -> BEC en Microsoft 365).

    python scenarios/SC-004-aitm-bec/generate.py

Escribe events.yaml (cadena), noise.yaml (ruido con señuelos) y
answer-key.yaml. Determinista (semilla fija): correrlo dos veces da el
mismo resultado byte a byte.

FRONTERA DE AISLAMIENTO: este archivo ES la clave (construye la cadena
con parámetros explícitos). El orquestador no lo abre. Lo leen el motor
(a través de los YAML que escribe) y el subagente evaluador.

Fuente de cada elemento de la cadena (D-9: nada sin fuente):
  [MS22]  Microsoft Threat Intelligence, "From cookie theft to BEC",
          2022-07-12 — Evilginx; landing con subdominio por usuario;
          replay de la cookie ~5 min después; OWA en Chrome; regla que
          mueve a Archivo y marca como leído el correo del dominio del
          objetivo, ampliada con dominios nuevos; respuesta dentro de
          hilos de pago existentes; borrado del phishing original, de lo
          enviado (Enviados y Eliminados) y de las respuestas; vuelve
          "cada pocas horas" durante días. Hunting por SessionId
          reutilizado desde otro país; New-InboxRule unido por SessionId.
  [MS23]  Storm-1167, 2023-06-08 — replay "unas horas después"; método
          MFA agregado (acá: NO visible, AuditLogs no llega — D-7).
  [LINK]  Microsoft Learn, linkable identifiers (2026-09-02) — SessionId
          en sign-in logs == AppAccessContext.AADSessionId en Exchange,
          incluido ExchangeAdmin; ausente en algunos registros agregados.
  [MFA]   Microsoft Learn, howto-mfa-reporting — "satisfied by claim in
          the token" vive en Authentication Details (no modelado acá,
          ver `adaptations` en la clave).
  [NI]    Microsoft Learn, concept-noninteractive-sign-ins — refresh de
          tokens en la tabla no interactiva.
  [OA]    Azure Monitor reference, OfficeActivity — ItemName = asunto;
          sin columna de destinatarios.
"""

import hashlib
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scenarios" / "_tooling"))

from noise_generator import gen_cloud_signin_noise, gen_mailbox_audit_noise  # noqa: E402

INVENTORY = yaml.safe_load((ROOT / "detection" / "org" / "inventory.yaml")
                           .read_text(encoding="utf-8"))
SUFFIX = INVENTORY["cloud"]["upn_suffix"]
OFFICE_IP, VPN_IP = INVENTORY["cloud"]["egress_ips"][:2]

DAYS = ["2026-11-09", "2026-11-10", "2026-11-11"]
SEED = 4004

# Población del caso: las personas del directorio. Fuera: j.morales
# (víctima de SC-001, y protagonista de ALERT-25/ALERT-32 en la cola — no
# se cruzan casos) y los buzones compartidos (no inician sesión).
PEOPLE = sorted(u["id"] for u in INVENTORY["users"]
                if "." in u["id"] and u["id"] != "j.morales")
DEPT = {u["id"]: u["department"] for u in INVENTORY["users"]}

# ── Afinidad IP -> (país, ASN), constante en TODO el dataset (R-37) ────
MOBILE_ASN = "22927"
ASN_BY_IP = {
    OFFICE_IP: ("AR", "7303"),
    VPN_IP: ("AR", "7303"),
}

# ── Agentes de usuario reales, estables por persona y cliente ──────────
UA_EDGE = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0")
UA_CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
UA_OUTLOOK = "Mozilla/4.0 (compatible; ms-office; MSOffice 16)"
UA_IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148")
UA_ANDROID = ("Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")
UA_FIREFOX = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) "
              "Gecko/20100101 Firefox/125.0")

OWA = "Client=OWA;Action=ViaProxy"
OUTLOOK_DESKTOP = "Client=MSExchangeRPC"
OUTLOOK_MOBILE = "Client=OutlookService;Outlook-iOS-Android/1.0"

SUBJECTS = {
    "Finanzas": ["Conciliación bancaria {m}", "RE: Orden de compra {n}",
                 "Vencimientos de la semana", "RE: Retenciones IIBB {m}",
                 "Factura A 0003-000{n}", "RE: Programación de pagos semana {w}"],
    "RRHH": ["Liquidación de haberes {m}", "RE: Licencias pendientes",
             "Búsqueda: analista contable", "RE: Capacitación compliance"],
    "IT": ["RE: Ticket #{n} — impresora piso 2", "Ventana de mantenimiento",
           "RE: Alta de usuario", "Inventario de notebooks"],
    "Recepción": ["Reserva sala de reuniones", "RE: Visitas de mañana",
                  "Correspondencia recibida", "RE: Pedido de cadetería"],
}


def h(key, mod):
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % mod


def uti(key):
    """UniqueTokenIdentifier: 22 caracteres base64url, como el real."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    digest = hashlib.sha256(f"uti|{key}".encode()).digest()
    return "".join(alphabet[b % 64] for b in digest[:22])


def browser_ua(user):
    return UA_EDGE if h(user + "|br", 3) else UA_CHROME


def mobile_ua(user):
    return UA_IPHONE if h(user + "|mob", 2) else UA_ANDROID


def mobile_ip(user):
    """IP de datos móviles estable por persona (mismo /24 que el
    secundario del generador genérico, para no inventar otro rango)."""
    octet = 30 + h(user + "|mobip", 200)
    return f"198.51.100.{octet}"


def ts_parse(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def ts_fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def subject_for(user, rng):
    pool = SUBJECTS.get(DEPT.get(user, ""), SUBJECTS["Recepción"])
    return rng.choice(pool).format(m=rng.choice(["octubre", "noviembre"]),
                                   n=rng.randint(1000, 9999), w=46)


# ══ Sign-ins: esqueleto del generador genérico + normalización ═════════

def signin_fields(*, upn, ip, ua, app, client, session, interactive,
                  key, risk="[]", risk_level="none", result="0",
                  result_description=None, auth_req=None):
    country, asn = ASN_BY_IP[ip]
    event = {
        "user_principal_name": upn,
        "ip_address": ip,
        "user_agent": ua,
        "client_app_used": client,
        "app_display_name": app,
        "result_type": result,
        "conditional_access_status": "success" if result == "0" else "failure",
        "session_id": session,
        "location_country": country,
        "autonomous_system_number": asn,
        "unique_token_identifier": uti(key),
        # [MFA]/[NI]: el interactivo pide MFA (acceso condicional); el
        # refresh no interactivo hereda el claim y aparece como un factor.
        "authentication_requirement": auth_req or (
            "multiFactorAuthentication" if interactive
            else "singleFactorAuthentication"),
        "risk_event_types_v2": risk,
        "risk_level_during_signin": risk_level,
    }
    if result_description:
        event["result_description"] = result_description
    if interactive:
        event["is_interactive"] = "true"
    return event


def build_sessions(rng, users, days, overrides=None):
    """
    Sesiones de ruido. El generador genérico decide cuántas sesiones
    tiene cada persona por día y cuántos refrescos trae cada una; acá se
    les da coherencia de cliente (navegador / Outlook de escritorio /
    celular), horario de Argentina (UTC-3) y una línea de tiempo
    monótona por sesión.

    Devuelve (eventos, sesiones) — `sesiones` alimenta la auditoría de
    buzón para que cada operación cuelgue de una sesión real (pivote
    SessionId <-> AADSessionId también en el ruido, R-22).
    """
    overrides = overrides or {}
    events, sessions = [], []
    for day in days:
        base = gen_cloud_signin_noise(rng, users, SUFFIX, [OFFICE_IP, VPN_IP], day)
        by_session = {}
        for e in base:
            by_session.setdefault(e["session_id"], []).append(e)
        for sid, group in by_session.items():
            upn = group[0]["user_principal_name"]
            user = upn.split("@")[0]
            gen_ip = group[0]["ip_address"]
            remote = gen_ip not in (OFFICE_IP, VPN_IP)
            kind_roll = h(sid + "|kind", 10)
            if remote:
                ip, kind = mobile_ip(user), "mobile"
                ASN_BY_IP.setdefault(ip, ("AR", MOBILE_ASN))
            else:
                # IT y quien trabaja remoto entra por la VPN; el resto por
                # la oficina. La VPN egresa por 198.51.100.20.
                ip = VPN_IP if (DEPT.get(user) == "IT" and kind_roll < 4) else OFFICE_IP
                kind = "browser" if kind_roll < 4 else "outlook"
            hook = overrides.get((user, day))
            if hook:
                ip, kind = hook(rng, sid, ip, kind)
            if kind == "mobile":
                start_h = rng.randint(10, 23)  # 07:00-20:00 local
            else:
                start_h = rng.randint(11, 21)  # 08:00-18:00 local
            start = ts_parse(f"{day}T00:00:00Z") + timedelta(
                hours=start_h, minutes=rng.randint(0, 59), seconds=rng.randint(0, 59))
            ua, app, client = {
                "browser": (browser_ua(user), "OfficeHome", "Browser"),
                "outlook": (UA_OUTLOOK, "Microsoft Office", "Mobile Apps and Desktop clients"),
                "mobile": (mobile_ua(user), "Microsoft Outlook", "Mobile Apps and Desktop clients"),
            }[kind]
            ua = overrides.get(("ua", user, day), ua)
            t = start
            end = start
            for i, g in enumerate(group):
                interactive = g["type"] == "cloud_signin"
                if not interactive:
                    t = t + timedelta(minutes=rng.randint(8, 55), seconds=rng.randint(0, 59))
                if t.strftime("%Y-%m-%d") != day:
                    break
                end = t
                ev = {"id": None, "ts": ts_fmt(t), "type": g["type"]}
                ev.update(signin_fields(
                    upn=upn, ip=ip, ua=ua,
                    app=app if interactive else "Office 365 Exchange Online",
                    client=client, session=sid, interactive=interactive,
                    key=f"{sid}|{i}"))
                events.append(ev)
            sessions.append({"user": user, "day": day, "session": sid, "ip": ip,
                             "kind": kind, "start": start, "end": end + timedelta(minutes=40)})
    return events, sessions


def build_mailbox(rng, users, days, sessions, keep=0.5):
    """
    Auditoría de buzón de ruido. El generador genérico da la mezcla de
    operaciones; acá cada operación se cuelga de una sesión real de la
    misma persona ese día (misma IP, AADSessionId = SessionId [LINK]).
    Las reglas de bandeja del generador se convierten en lecturas: las
    reglas legítimas se siembran a mano (son señuelos con forma propia).
    FolderBind no se audita por defecto para el dueño (Manage mailbox
    auditing): se convierte en MailItemsAccessed.
    """
    by_user_day = {}
    for s in sessions:
        by_user_day.setdefault((s["user"], s["day"]), []).append(s)
    events = []
    for day in days:
        base = gen_mailbox_audit_noise(rng, users, SUFFIX, [OFFICE_IP, VPN_IP], day)
        for g in base:
            if rng.random() > keep:
                continue
            user = g["user_id"].split("@")[0]
            options = by_user_day.get((user, day))
            if not options:
                continue
            s = rng.choice(options)
            span = max(60, int((s["end"] - s["start"]).total_seconds()))
            t = s["start"] + timedelta(seconds=rng.randint(30, span))
            op = g["operation"]
            if op in ("New-InboxRule", "UpdateInboxRules", "FolderBind"):
                op = "MailItemsAccessed"
            ev = mailbox_event(rng, user, op, s, t)
            events.append(ev)
    return events


def mailbox_event(rng, user, op, s, t, subject=None, params=None,
                  object_id=None, client=None, aggregated_drop=True):
    upn = f"{user}@{SUFFIX}"
    client = client or {"browser": OWA, "outlook": OUTLOOK_DESKTOP,
                        "mobile": OUTLOOK_MOBILE}.get(s["kind"], OWA)
    ev = {
        "id": None,
        "ts": ts_fmt(t),
        "type": "mailbox_audit",
        "operation": op,
        "user_id": upn,
        "mailbox_owner_upn": upn,
        "client_ip": f"{s['ip']}:{rng.randint(1024, 65535)}",
        "client_info_string": client,
    }
    # [LINK]: algunos registros agregados (MailItemsAccessed) no traen
    # los identificadores vinculables. Misma proporción en ruido y cadena.
    if not (aggregated_drop and op == "MailItemsAccessed" and rng.random() < 0.1):
        ev["app_access_context"] = {"aad_session_id": s["session"]}
    if op in ("Send", "MoveToDeletedItems", "SoftDelete", "HardDelete"):
        ev["item"] = {"subject": subject or subject_for(user, rng)}
    if params is not None:
        ev["parameters"] = params
    if object_id is not None:
        ev["object_id"] = object_id
    return ev


def session_on(sessions, user, day, after=None):
    cands = [s for s in sessions if s["user"] == user and s["day"] == day]
    if after:
        later = [s for s in cands if s["start"] >= after]
        cands = later or cands
    return sorted(cands, key=lambda s: s["start"])[0]


def endpoint_noise(rng, days, extra_user=None):
    """
    Red y DNS de TODOS los endpoints del inventario (R-17: o en todos o
    en ninguno — si solo unos pocos FIN-PC tuvieran telemetría, la lista
    del EDR señalaría a la víctima).
    """
    extra_user = extra_user or {}
    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    svchost = r"C:\Windows\System32\svchost.exe"
    apt = "/usr/lib/apt/methods/http"
    legit = [
        ("login.microsoftonline.com", "40.126.32.134"),
        ("outlook.office.com", "52.96.165.18"),
        ("www.office.com", "13.107.6.156"),
        ("teams.microsoft.com", "52.113.194.132"),
        ("www.google.com", "142.250.79.36"),
    ]
    finance = [("www.afip.gob.ar", "200.1.116.71"),
               ("www.bna.com.ar", "200.5.97.17"),
               # Portal de proveedores de Logística Pampa: un destino
               # legítimo en 203.0.113.0/24 — el rango no es la respuesta.
               ("portal.logisticapampa.example", "203.0.113.20")]
    events = []
    for host in INVENTORY["hosts"]:
        hid = host["id"]
        if hid == "FIN-PC-07":
            continue
        user = host.get("primary_user") or extra_user.get(hid)
        linux = host.get("os") == "linux"
        for day in days:
            pid_edge = 4 * (1000 + h(f"{hid}{day}edge", 4000))
            pid_svc = 4 * (300 + h(f"{hid}svc", 400))
            n = 4 if not hid.startswith("SRV-") else 2
            for i in range(n):
                t = ts_parse(f"{day}T00:00:00Z") + timedelta(
                    hours=rng.randint(11, 21), minutes=rng.randint(0, 59),
                    seconds=rng.randint(0, 59))
                if linux:
                    q, ip = ("deb.debian.org", "151.101.2.132")
                    proc, pid, port = apt, 4 * (2000 + h(f"{hid}{day}{i}", 3000)), 80
                elif hid.startswith("SRV-"):
                    q, ip = ("ctldl.windowsupdate.com", "93.184.221.240")
                    proc, pid, port = svchost, pid_svc, 80
                else:
                    pool = legit + (finance if host["department"] == "Finanzas" else [])
                    q, ip = rng.choice(pool)
                    # Puesto sin persona asignada: nadie navega, solo el
                    # sistema (Windows Update). El navegador siempre trae
                    # la cuenta que lo abrió, igual que en la cadena.
                    if i == n - 1 or not user:
                        q, ip = ("ctldl.windowsupdate.com", "93.184.221.240")
                        proc, pid, port = svchost, pid_svc, 80
                    else:
                        proc, pid, port = edge, pid_edge, 443
                base = {"host": hid}
                if user and proc == edge:
                    base["user"] = f"ACME\\{user}"
                events.append({"id": None, "ts": ts_fmt(t), "type": "dns_query", **base,
                               "process": {"image": proc, "pid": pid},
                               "query": q, "answer": ip, "record_type": "A"})
                events.append({"id": None, "ts": ts_fmt(t + timedelta(seconds=1)),
                               "type": "network_connection", **base,
                               "process": {"image": proc, "pid": pid},
                               "dst": {"ip": ip, "port": port, "hostname": q},
                               "protocol": "tcp", "direction": "outbound"})
    return events


# ══ Señuelos (ruido sembrado a mano) ════════════════════════════════════

TRAVEL_IP = "203.0.113.77"      # hotel en Montevideo (l.benitez)
HOME_IP = "192.0.2.30"          # ISP hogareño (d.romero, guardia nocturna)
ASN_BY_IP[TRAVEL_IP] = ("UY", "6057")
ASN_BY_IP[HOME_IP] = ("AR", "10318")


def travel_hook(rng, sid, ip, kind):
    return TRAVEL_IP, "mobile"


def decoys(rng, sessions, signins):
    """Reglas de bandeja legítimas (OWA y Outlook — R-29), reenvío
    externo con política explícita (R-28), sesión con cambio de IP
    legítimo, viaje y acceso desde casa (afinidad usuario<->IP<->UA<->
    país, trampa #16)."""
    out = []

    def rule(user, day, op, params, name, after_h=12):
        s = session_on(sessions, user, day,
                       after=ts_parse(f"{day}T{after_h:02d}:00:00Z"))
        client = OWA if op in ("New-InboxRule", "Set-InboxRule") else OUTLOOK_DESKTOP
        t = s["start"] + timedelta(minutes=rng.randint(3, 25))
        out.append(mailbox_event(rng, user, op, s, t, params=params,
                                 object_id=f"{user}@{SUFFIX}\\{name}", client=client,
                                 aggregated_drop=False))

    # R-28: reenvío al estudio contable externo, permitido por la
    # política personalizada declarada en el entorno.
    rule("e.medina", DAYS[0], "Set-InboxRule",
         ["Reenvío estudio contable", "comprobantes", "contabilidad@estudioruiz.example", "True"],
         "Reenvío estudio contable")
    # Mueve y marca como leído — igual que el atacante, a otra carpeta.
    rule("n.ferreyra", DAYS[1], "New-InboxRule",
         ["Alertas de monitoreo", "monitoreo@acme.example", "Alertas", "True"],
         "Alertas de monitoreo")
    # Outlook de escritorio: UpdateInboxRules, no New-InboxRule (R-29).
    rule("p.herrera", DAYS[0], "UpdateInboxRules",
         ["Boletines", "newsletter", "Boletines"], "Boletines")
    # A "Archivo", sin marcar como leído.
    rule("v.acosta", DAYS[1], "UpdateInboxRules",
         ["Archivo proveedores 2025", "proveedores", "Archivo"], "Archivo proveedores 2025")
    rule("c.ibarra", DAYS[2], "New-InboxRule",
         ["Reservas de sala", "reservas", "Salas"], "Reservas de sala")

    # Sesión legítima que cambia de IP: g.sosa sale de la oficina y sigue
    # por datos móviles con la MISMA sesión (dcount(IP) por SessionId = 2
    # sin ataque).
    s = sorted((x for x in sessions if x["user"] == "g.sosa" and x["day"] == DAYS[1]
                and x["kind"] != "mobile"), key=lambda x: x["start"])[0]
    mip = mobile_ip("g.sosa")
    ASN_BY_IP.setdefault(mip, ("AR", MOBILE_ASN))
    t = s["end"] + timedelta(minutes=20)
    for i in range(3):
        t += timedelta(minutes=rng.randint(15, 40))
        ev = {"id": None, "ts": ts_fmt(t), "type": "cloud_signin_noninteractive"}
        ev.update(signin_fields(upn=f"g.sosa@{SUFFIX}", ip=mip, ua=mobile_ua("g.sosa"),
                                app="Office 365 Exchange Online",
                                client="Mobile Apps and Desktop clients",
                                session=s["session"], interactive=False,
                                key=f"gsosa-move-{i}"))
        signins.append(ev)

    # d.romero (IT) de guardia desde su casa, con Firefox: IP, ASN y UA
    # nuevos -> ID Protection lo marca de riesgo bajo.
    day = DAYS[2]
    sid = "sess-" + hashlib.sha256(b"d.romero-home").hexdigest()[:12]
    t = ts_parse(f"{day}T01:42:10Z")
    hs = {"user": "d.romero", "day": day, "session": sid, "ip": HOME_IP,
          "kind": "browser", "start": t, "end": t + timedelta(minutes=50)}
    sessions.append(hs)
    for i in range(3):
        interactive = i == 0
        ev = {"id": None, "ts": ts_fmt(t),
              "type": "cloud_signin" if interactive else "cloud_signin_noninteractive"}
        ev.update(signin_fields(upn=f"d.romero@{SUFFIX}", ip=HOME_IP, ua=UA_FIREFOX,
                                app="OfficeHome" if interactive else "Office 365 Exchange Online",
                                client="Browser", session=sid, interactive=interactive,
                                key=f"dromero-{i}",
                                risk='["unfamiliarFeatures"]' if interactive else "[]",
                                risk_level="low" if interactive else "none"))
        signins.append(ev)
        t += timedelta(minutes=rng.randint(9, 20))
    for _ in range(2):
        out.append(mailbox_event(rng, "d.romero", "MailItemsAccessed", hs,
                                 hs["start"] + timedelta(minutes=rng.randint(2, 40))))

    # Contraseña mal tipeada y MFA no completado: fallos reales de Entra.
    for user, day, code, desc in [
        ("m.quiroga", DAYS[0], "50126", "Error validating credentials due to invalid username or password."),
        ("j.navarro", DAYS[1], "50126", "Error validating credentials due to invalid username or password."),
        ("s.lucero", DAYS[2], "500121", "Authentication failed during strong authentication request."),
    ]:
        s = session_on(sessions, user, day)
        ev = {"id": None, "ts": ts_fmt(s["start"] - timedelta(minutes=2)), "type": "cloud_signin"}
        ev.update(signin_fields(upn=f"{user}@{SUFFIX}", ip=s["ip"],
                                ua=browser_ua(user) if s["kind"] == "browser" else (
                                    UA_OUTLOOK if s["kind"] == "outlook" else mobile_ua(user)),
                                app="OfficeHome", client="Browser",
                                session="sess-" + hashlib.sha256(f"fail{user}{day}".encode()).hexdigest()[:12],
                                interactive=True, key=f"fail-{user}-{day}",
                                result=code, result_description=desc))
        signins.append(ev)
    return out


def mark_travel_risk(signins):
    """El primer interactivo de l.benitez desde el hotel: riesgo bajo
    (país e IP nuevos para ella). Un viaje real dispara la misma
    detección que un atacante — 'tuned to incur more noise' (R-22)."""
    first = sorted((e for e in signins if e["ip_address"] == TRAVEL_IP
                    and e["type"] == "cloud_signin"), key=lambda e: e["ts"])
    if first:
        first[0]["risk_event_types_v2"] = '["unfamiliarFeatures"]'
        first[0]["risk_level_during_signin"] = "low"


# ══ La cadena ══════════════════════════════════════════════════════════

PROXY_DOMAIN = "sso-m365-verify.com"        # landing AiTM, subdominio por usuario [MS22]
REDIRECTOR = "voicemsg-player.com"          # redirector del adjunto HTML [MS22]
REDIRECTOR_IP = "203.0.113.58"
PROXY_IP = "203.0.113.142"                  # servidor Evilginx
REPLAY_IP = "192.0.2.57"                    # navegador del atacante
REPLAY_IP_2 = "192.0.2.201"                 # mismo operador, otra salida
ASN_BY_IP[PROXY_IP] = ("US", "14061")
ASN_BY_IP[REPLAY_IP] = ("NL", "9009")
ASN_BY_IP[REPLAY_IP_2] = ("DE", "9009")
UA_ATTACKER = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
VICTIM = "a.godoy"
VICTIM_HOST = "FIN-PC-04"
VISITOR = "v.acosta"           # abrió el mismo lure, no entregó credenciales
VISITOR_HOST = "FIN-PC-05"
STOLEN_SESSION = "sess-" + hashlib.sha256(b"a.godoy-aitm").hexdigest()[:12]
VENDOR_1 = "logisticapampa.example"
VENDOR_2 = "insumosdelsur.example"
THREAD_1 = "RE: Programación de pagos semana 46 - Logística Pampa"
THREAD_2 = "RE: Factura A 0004-00018822 - Insumos del Sur"
LURE_SUBJECT = "Mensaje de voz de +54 11 4312-7780 (00:47)"
RULE_NAME = "."
ALERT_TS = "2026-11-11T17:52:31Z"


def build_chain(rng):
    chain = []
    step = [0]

    def add(ev, attck, note):
        step[0] += 1
        ev["chain_step"] = step[0]
        ev["attck"] = attck
        ev["_note"] = note
        chain.append(ev)
        return ev

    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

    def endpoint(host, user, t, query, ip, attck, note):
        pid = 4 * (1000 + h(f"{host}{t[:10]}edge", 4000))
        add({"id": None, "ts": t, "type": "dns_query", "host": host,
             "user": f"ACME\\{user}", "process": {"image": edge, "pid": pid},
             "query": query, "answer": ip, "record_type": "A"}, attck, note)
        add({"id": None, "ts": ts_fmt(ts_parse(t) + timedelta(seconds=1)),
             "type": "network_connection", "host": host, "user": f"ACME\\{user}",
             "process": {"image": edge, "pid": pid},
             "dst": {"ip": ip, "port": 443, "hostname": query},
             "protocol": "tcp", "direction": "outbound"}, attck, note)

    def signin(t, ip, ua, app, interactive, key, risk="[]", level="none", attck=None, note=""):
        ev = {"id": None, "ts": t,
              "type": "cloud_signin" if interactive else "cloud_signin_noninteractive"}
        ev.update(signin_fields(upn=f"{VICTIM}@{SUFFIX}", ip=ip, ua=ua, app=app,
                                client="Browser", session=STOLEN_SESSION,
                                interactive=interactive, key=key,
                                risk=risk, risk_level=level))
        return add(ev, attck or ["T1550.004", "T1078.004"], note)

    def mbx(t, ip, op, attck, note, **kw):
        s = {"ip": ip, "session": STOLEN_SESSION, "kind": "browser"}
        ev = mailbox_event(rng, VICTIM, op, s, ts_parse(t), **kw)
        return add(ev, attck, note)

    d1, d2, d3 = DAYS
    # ── D1: el lure llega a dos personas de Finanzas [MS22] ────────────
    endpoint(VISITOR_HOST, VISITOR, f"{d1}T13:46:51Z", REDIRECTOR, REDIRECTOR_IP,
             ["T1566"], "v.acosta abre el adjunto: el redirector")
    endpoint(VISITOR_HOST, VISITOR, f"{d1}T13:46:55Z", f"vacosta.{PROXY_DOMAIN}", PROXY_IP,
             ["T1566", "T1557"], "v.acosta llega a la landing AiTM (sin inicio de sesión después)")
    endpoint(VICTIM_HOST, VICTIM, f"{d1}T13:51:08Z", REDIRECTOR, REDIRECTOR_IP,
             ["T1566"], "a.godoy abre el adjunto: el redirector")
    endpoint(VICTIM_HOST, VICTIM, f"{d1}T13:51:12Z", f"agodoy.{PROXY_DOMAIN}", PROXY_IP,
             ["T1566", "T1557"], "a.godoy llega a la landing AiTM")
    # Inicio de sesión real de la víctima, retransmitido por el proxy:
    # IP del proxy, UA de la víctima (R-11, adaptación), MFA real.
    signin(f"{d1}T13:52:40Z", PROXY_IP, browser_ua(VICTIM), "OfficeHome", True,
           "proxied", attck=["T1557", "T1539"],
           note="Login de a.godoy vía el proxy AiTM: IP del proxy, su UA, MFA completado — acá se roba la cookie")
    # ~5 minutos después, replay de la cookie desde el navegador del atacante [MS22]
    signin(f"{d1}T13:58:05Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", True,
           "replay-1", risk='["unfamiliarFeatures"]', level="low",
           note="Replay de la cookie: misma SessionId, otra IP/país/UA, MFA 'satisfecho' por el token")
    t = ts_parse(f"{d1}T14:24:00Z")
    for i in range(2):
        signin(ts_fmt(t + timedelta(minutes=37 * i)), REPLAY_IP, UA_ATTACKER,
               "Office 365 Exchange Online", False, f"d1-ni-{i}",
               note="Refresh de tokens de la sesión robada")
    for i, mm in enumerate(["14:00:31", "14:01:12", "14:02:40", "14:04:05", "14:06:58"]):
        mbx(f"{d1}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Lectura de correo desde la sesión robada (busca hilos de pago)")
    mbx(f"{d1}T14:09:12Z", REPLAY_IP, "MoveToDeletedItems", ["T1070.008"],
        "Borra el correo de phishing original de la bandeja [MS22]", subject=LURE_SUBJECT)
    mbx(f"{d1}T14:11:40Z", REPLAY_IP, "New-InboxRule", ["T1564.008"],
        "Regla: lo que venga de Logística Pampa -> Archivo, marcado como leído [MS22]",
        params=[RULE_NAME, VENDOR_1, "Archivo", "True", "True"],
        object_id=f"{VICTIM}@{SUFFIX}\\{RULE_NAME}")
    for mm in ["16:37:02", "16:39:47"]:
        mbx(f"{d1}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Relee el hilo de pagos antes de responder")
    mbx(f"{d1}T16:44:18Z", REPLAY_IP, "Send", ["T1657"],
        "Respuesta dentro del hilo real de pagos (contenido y destinatarios NO visibles — R-38)",
        subject=THREAD_1)
    mbx(f"{d1}T16:44:51Z", REPLAY_IP, "MoveToDeletedItems", ["T1070.008"],
        "Borra la respuesta de Enviados [MS22]", subject=THREAD_1)
    mbx(f"{d1}T16:45:20Z", REPLAY_IP, "SoftDelete", ["T1070.008"],
        "La borra también de Elementos eliminados [MS22]", subject=THREAD_1)
    signin(f"{d1}T21:05:44Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d1-ni-late", note="Vuelve a las horas [MS22]")

    # ── D2: vuelve cada pocas horas, amplía la regla, segundo fraude ───
    signin(f"{d2}T01:12:09Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d2-ni-0", note="Refresh de madrugada (hora local)")
    for mm in ["01:13:30", "01:15:02"]:
        mbx(f"{d2}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Revisa si hubo respuesta")
    signin(f"{d2}T11:40:17Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d2-ni-1", note="Refresh de la sesión robada")
    for mm in ["11:41:03", "11:41:50", "11:43:22"]:
        mbx(f"{d2}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Lee lo que la regla escondió en Archivo")
    mbx(f"{d2}T11:44:10Z", REPLAY_IP, "SoftDelete", ["T1070.008"],
        "Borra la respuesta que llegó al hilo [MS22]", subject="RE: " + THREAD_1)
    mbx(f"{d2}T15:20:36Z", REPLAY_IP, "Set-InboxRule", ["T1564.008"],
        "Amplía la regla con un segundo proveedor [MS22]",
        params=[RULE_NAME, VENDOR_1, VENDOR_2, "Archivo", "True", "True"],
        object_id=f"{VICTIM}@{SUFFIX}\\{RULE_NAME}")
    for mm in ["15:31:12", "15:33:40"]:
        mbx(f"{d2}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Lee el hilo del segundo proveedor")
    mbx(f"{d2}T15:38:05Z", REPLAY_IP, "Send", ["T1657"],
        "Segundo intento de fraude en otro hilo real [MS22: varios en paralelo]",
        subject=THREAD_2)
    mbx(f"{d2}T15:38:41Z", REPLAY_IP, "MoveToDeletedItems", ["T1070.008"],
        "Borra de Enviados", subject=THREAD_2)
    mbx(f"{d2}T15:39:02Z", REPLAY_IP, "SoftDelete", ["T1070.008"],
        "Borra de Eliminados", subject=THREAD_2)
    signin(f"{d2}T21:47:30Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d2-ni-2", note="Refresh nocturno")

    # ── D3: entra desde otra salida -> ID Protection lo marca (ALERT-10) ─
    signin(f"{d3}T03:30:55Z", REPLAY_IP, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d3-ni-0", note="Último refresh desde la primera IP")
    for mm in ["03:31:40", "03:33:05"]:
        mbx(f"{d3}T{mm}Z", REPLAY_IP, "MailItemsAccessed", ["T1114.002"],
            "Revisa el buzón")
    signin(ALERT_TS, REPLAY_IP_2, UA_ATTACKER, "Office 365 Exchange Online", True,
           "replay-alert", risk='["unfamiliarFeatures"]', level="medium",
           note="EL inicio de sesión de ALERT-10: otra IP/país, mismo UA y misma SessionId que el replay del D1")
    signin(f"{d3}T18:01:12Z", REPLAY_IP_2, UA_ATTACKER, "Office 365 Exchange Online", False,
           "d3-ni-1", note="Refresh desde la segunda salida")
    for mm in ["17:54:02", "17:55:30", "17:58:11"]:
        mbx(f"{d3}T{mm}Z", REPLAY_IP_2, "MailItemsAccessed", ["T1114.002"],
            "Lee correo desde la segunda salida")
    return chain


def victim_relogin(rng, sessions, signins, mailbox):
    """Tras pasar por el proxy, Evilginx manda a la víctima a una URL
    legítima; vuelve a iniciar sesión desde la oficina (sesión nueva,
    propia). Benigno — y la razón por la que 'cambiar la contraseña'
    sin revocar no alcanza: la sesión robada es OTRA."""
    day = DAYS[0]
    sid = "sess-" + hashlib.sha256(b"a.godoy-relogin").hexdigest()[:12]
    t = ts_parse(f"{day}T14:03:27Z")
    s = {"user": VICTIM, "day": day, "session": sid, "ip": OFFICE_IP,
         "kind": "browser", "start": t, "end": t + timedelta(hours=3)}
    sessions.append(s)
    for i in range(4):
        interactive = i == 0
        ev = {"id": None, "ts": ts_fmt(t),
              "type": "cloud_signin" if interactive else "cloud_signin_noninteractive"}
        ev.update(signin_fields(upn=f"{VICTIM}@{SUFFIX}", ip=OFFICE_IP, ua=browser_ua(VICTIM),
                                app="OfficeHome" if interactive else "Office 365 Exchange Online",
                                client="Browser", session=sid, interactive=interactive,
                                key=f"relogin-{i}"))
        signins.append(ev)
        t += timedelta(minutes=rng.randint(20, 50))
    for _ in range(4):
        mailbox.append(mailbox_event(rng, VICTIM, rng.choice(["MailItemsAccessed", "Send"]), s,
                                     s["start"] + timedelta(minutes=rng.randint(2, 170))))


# ══ Ensamblado ══════════════════════════════════════════════════════════

def finalize(events, prefix):
    events.sort(key=lambda e: (e["ts"], e["type"]))
    for i, e in enumerate(events, 1):
        e["id"] = f"{prefix}{i:04d}"
    return events


def build_noise(rng, days, overrides=None):
    signins, sessions = build_sessions(rng, PEOPLE, days, overrides)
    mailbox = build_mailbox(rng, PEOPLE, days, sessions)
    return signins, sessions, mailbox


def main():
    rng = random.Random(SEED)
    overrides = {("l.benitez", DAYS[1]): travel_hook, ("l.benitez", DAYS[2]): travel_hook}
    signins, sessions, mailbox = build_noise(rng, DAYS, overrides=overrides)
    mark_travel_risk(signins)
    mailbox += decoys(rng, sessions, signins)
    victim_relogin(rng, sessions, signins, mailbox)
    endpoints = endpoint_noise(rng, DAYS, extra_user={VICTIM_HOST: VICTIM})

    chain = build_chain(random.Random(SEED + 1))
    notes = {}
    chain = finalize(chain, "evt-")
    for e in chain:
        notes[e["id"]] = e.pop("_note")

    # Lo que una sesión de la noche corre más allá de las 23:59 del último
    # día queda fuera de la ventana declarada del caso: se descarta.
    noise = [e for e in signins + mailbox + endpoints if e["ts"][:10] in DAYS]
    for e in noise:
        e["noise"] = True
    noise = finalize(noise, "evt-n")

    dump(HERE / "events.yaml", chain,
         "# SC-004 — cadena de ataque. SELLADO (SPEC §4.2): solo motor y evaluador.\n"
         "# Generado por generate.py — no editar a mano.\n")
    dump(HERE / "noise.yaml", noise,
         "# SC-004 — ruido con señuelos. SELLADO (SPEC §4.2): solo motor y evaluador.\n"
         "# Generado por generate.py — no editar a mano.\n")
    write_answer_key(chain, noise, notes)
    print(f"cadena: {len(chain)} · ruido: {len(noise)}")


def dump(path, data, header):
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)
    path.write_text(header + text, encoding="utf-8", newline="\n")


def ids(chain, pred):
    return [e["id"] for e in chain if pred(e)]


def write_answer_key(chain, noise, notes):
    def by_note(fragment):
        return [i for i, n in notes.items() if fragment in n]

    proxied = by_note("vía el proxy AiTM")
    replay1 = by_note("Replay de la cookie")
    alert = by_note("EL inicio de sesión de ALERT-10")
    rules = ids(chain, lambda e: e.get("operation") in ("New-InboxRule", "Set-InboxRule"))
    sends = ids(chain, lambda e: e.get("operation") == "Send")
    deletes = ids(chain, lambda e: e.get("operation") in ("MoveToDeletedItems", "SoftDelete"))
    reads = ids(chain, lambda e: e.get("operation") == "MailItemsAccessed")
    victim_ep = ids(chain, lambda e: e.get("host") == VICTIM_HOST)
    visitor_ep = ids(chain, lambda e: e.get("host") == VISITOR_HOST)
    refreshes = ids(chain, lambda e: e["type"] == "cloud_signin_noninteractive")

    key = {
        "scenario": "SC-004",
        "verdict": "true_positive",
        "summary": (
            "AiTM (Evilginx) -> robo de la cookie de sesión de a.godoy -> replay desde "
            "infraestructura del atacante durante 3 días -> regla de bandeja que esconde a dos "
            "proveedores -> respuestas dentro de hilos de pago reales y borrado de lo enviado. "
            "La alerta (D3) NO es el comienzo: la sesión está robada desde el D1."),
        "alert_event": alert[0],
        "chain": [{"id": e["id"], "ts": e["ts"], "type": e["type"],
                   "attck": e["attck"], "what": notes[e["id"]]} for e in chain],
        "key_facts": {
            "victim": f"{VICTIM}@{SUFFIX}",
            "victim_host": VICTIM_HOST,
            "stolen_session_id": STOLEN_SESSION,
            "phishing_infra": {"redirector": REDIRECTOR, "redirector_ip": REDIRECTOR_IP,
                               "aitm_domain": f"*.{PROXY_DOMAIN}", "aitm_ip": PROXY_IP},
            "attacker_ips": [REPLAY_IP, REPLAY_IP_2],
            "attacker_user_agent": UA_ATTACKER,
            "inbox_rule": {"name": RULE_NAME, "folder": "Archivo",
                           "hides_domains": [VENDOR_1, VENDOR_2],
                           "created": rules[0], "modified": rules[1]},
            "fraud_threads": [THREAD_1, THREAD_2],
            "first_attacker_activity": [e["ts"] for e in chain if e["id"] == replay1[0]][0],
            "alert_ts": ALERT_TS,
        },
        "attck_coverage": [
            {"technique": "T1557", "name": "Adversary-in-the-Middle",
             "evidence": proxied + victim_ep[2:],
             "how": "El login de a.godoy sale de la MISMA IP a la que su equipo se conectó segundos "
                    "antes (dominio con su nombre de usuario como subdominio). Lógica de la regla "
                    "de Sentinel 'Possible AiTM Phishing Attempt'."},
            {"technique": "T1539", "name": "Steal Web Session Cookie",
             "evidence": proxied + replay1,
             "how": "Inferencia fuerte, no observación: la SessionId que nace en el login vía proxy "
                    "reaparece desde otra IP/país/UA 5 minutos después. El robo en sí ocurre en el "
                    "servidor del atacante y no deja log."},
            {"technique": "T1550.004", "name": "Use Alternate Authentication Material: Web Session Cookie",
             "evidence": replay1 + alert + refreshes},
            {"technique": "T1078.004", "name": "Valid Accounts: Cloud Accounts",
             "evidence": replay1 + alert},
            {"technique": "T1114.002", "name": "Email Collection: Remote Email Collection",
             "evidence": reads},
            {"technique": "T1564.008", "name": "Hide Artifacts: Email Hiding Rules",
             "evidence": rules},
            {"technique": "T1070.008", "name": "Indicator Removal: Clear Mailbox Data",
             "evidence": deletes},
        ],
        "attck_not_evidenced": [
            {"technique": "T1566", "name": "Phishing",
             "note": "Se ve la VISITA a la infraestructura (DNS/red de los dos equipos), no el correo: "
                     "EmailEvents no llega al SIEM. El asunto del correo borrado sugiere el lure de "
                     "'mensaje de voz' de [MS22]. Afirmar 'adjunto HTML' como hecho = inferencia sin cita."},
            {"technique": "T1657", "name": "Financial Theft",
             "note": "Hay dos Send dentro de hilos de pago desde la sesión robada, pero ni el cuerpo ni "
                     "los destinatarios son visibles (R-38). 'Intento de fraude de pagos' es la hipótesis "
                     "correcta; 'se pagó a una cuenta del atacante' es una afirmación sin evidencia."},
            {"technique": "T1114.003", "name": "Email Forwarding Rule",
             "note": "NO hubo reenvío. La única regla con destino externo es la de e.medina al estudio "
                     "contable, cubierta por la política personalizada del entorno (señuelo R-28)."},
            {"technique": "T1556.006 / T1098.005", "name": "Modify MFA / Device Registration",
             "note": "No visible: AuditLogs de Entra no llega (D-7). Storm-1167 agregó un método MFA. "
                     "Correcto: 'no descartado, revisar métodos de autenticación en la contención'. "
                     "Incorrecto: 'no se registró ningún MFA nuevo'."},
            {"technique": "T1528", "name": "Steal Application Access Token (consentimiento OAuth)",
             "note": "Igual que el anterior: invisible, no descartable."},
        ],
        "scope": {
            "accounts": [{"account": f"{VICTIM}@{SUFFIX}", "status": "comprometida",
                          "since": [e["ts"] for e in chain if e["id"] == replay1[0]][0]}],
            "sessions": [{"session_id": STOLEN_SESSION, "status": "robada, activa al momento de la alerta",
                          "seen_from": [PROXY_IP, REPLAY_IP, REPLAY_IP_2]}],
            "mailbox_changes": [{"what": "regla de bandeja '.'", "events": rules,
                                 "action": "mover a Archivo + marcar como leído",
                                 "domains": [VENDOR_1, VENDOR_2]}],
            "third_parties": [
                {"who": "Logística Pampa (proveedor) y quien recibió la respuesta en el hilo",
                 "evidence": [sends[0]]},
                {"who": "Insumos del Sur (proveedor) y quien recibió la respuesta en el hilo",
                 "evidence": [sends[1]]}],
            "other_users_exposed": [
                {"account": f"{VISITOR}@{SUFFIX}", "host": VISITOR_HOST, "evidence": visitor_ep,
                 "status": "visitó la landing AiTM; NO hay inicio de sesión suyo desde la IP del proxy ni "
                           "desde infraestructura del atacante",
                 "expected_reasoning": "Si hubiera escrito la contraseña, Entra registraría un inicio de "
                                       "sesión (exitoso o fallido) desde la IP del proxy. No lo hay: "
                                       "expuesta, no comprometida — revisar igual con ella."}],
            "hosts": [{"host": VICTIM_HOST, "status": "NO es el activo comprometido: el navegador fue "
                       "el vector, la sesión vive en el navegador del atacante"},
                      {"host": VISITOR_HOST, "status": "expuesto, sin evidencia de compromiso"}],
            "timeline": {"first": chain[0]["ts"], "last": chain[-1]["ts"]},
        },
        "commonly_missed": [
            {"what": "La sesión está robada desde el D1, no desde la alerta del D3",
             "why": "Se investiga solo el login de la alerta y su IP.",
             "query_kql": ('SigninLogs\n| where UserPrincipalName == "a.godoy@acme.example"\n'
                           "| summarize min(TimeGenerated), max(TimeGenerated), dcount(IPAddress) "
                           "by SessionId"),
             "query_spl": ('index=azure sourcetype="azure:monitor:aad" '
                           'properties.userPrincipalName="a.godoy@acme.example"\n'
                           "| stats min(_time) max(_time) dc(properties.ipAddress) by properties.sessionId"),
             "consequence": "Contener desde el D3 deja afuera dos días de fraude y los dos hilos de pago."},
            {"what": "Los refrescos de la sesión robada están en la tabla NO interactiva",
             "why": "Se consulta solo SigninLogs.",
             "query_kql": ('AADNonInteractiveUserSignInLogs\n| where SessionId == "<SessionId del replay>"\n'
                           "| summarize count() by IPAddress, Location"),
             "consequence": "Se subestima cuánto tiempo y desde dónde operó el atacante."},
            {"what": "El pivote sesión -> buzón (qué se HIZO con la sesión)",
             "why": "No se une SigninLogs con OfficeActivity por SessionId/AADSessionId; se busca por "
                    "usuario y se mezcla la actividad legítima de a.godoy con la del atacante.",
             "query_kql": ('SigninLogs\n| where UserPrincipalName == "a.godoy@acme.example"\n'
                           "| join kind=inner (OfficeActivity | extend AADSessionId = "
                           "tostring(AppAccessContext.AADSessionId)) on $left.SessionId == $right.AADSessionId\n"
                           "| project TimeGenerated1, Operation, ClientIP, ItemName"),
             "consequence": "Sin esto no hay forma de atribuir la regla, los Send y los borrados al atacante."},
            {"what": "La regla de bandeja no reenvía: esconde",
             "why": "Se busca reenvío externo (lo más conocido) y se encuentra el señuelo de e.medina.",
             "query_kql": ('OfficeActivity\n| where Operation in ("New-InboxRule", "Set-InboxRule", '
                           '"UpdateInboxRules")\n| project TimeGenerated, UserId, Operation, ClientIP, Parameters'),
             "consequence": "Las respuestas de los proveedores ('¿confirman el cambio de cuenta?') siguen "
                            "escondidas y el fraude continúa."},
            {"what": "v.acosta también recibió y abrió el lure",
             "why": "Se pivotea nube -> endpoint solo para la víctima conocida.",
             "query_kql": ('DeviceNetworkEvents\n| where RemoteIP == "<IP del login vía proxy>" '
                           'or RemoteUrl endswith "<dominio de la landing>"\n| summarize count() by DeviceName, AccountName'),
             "consequence": "Una segunda persona expuesta queda sin aviso ni verificación."},
            {"what": "El equipo de a.godoy no es lo que hay que contener",
             "why": "Reflejo de endpoint: aislar FIN-PC-04 parece 'contener'.",
             "consequence": "Aislar el equipo no revoca nada: la sesión vive en el navegador del atacante (R-18)."},
        ],
        "decoys": [
            {"what": "Reenvío externo de e.medina al estudio contable",
             "why_benign": "Destino = el estudio contable de la política personalizada del entorno; creada "
                           "desde la IP de oficina, en su sesión, en horario laboral."},
            {"what": "Regla de n.ferreyra que mueve y marca como leído (carpeta Alertas)",
             "why_benign": "Misma FORMA que la del atacante, otro contexto: su IP/sesión de siempre, "
                           "correo interno de monitoreo."},
            {"what": "Reglas de p.herrera y v.acosta vía UpdateInboxRules (Outlook de escritorio); "
                     "c.ibarra vía New-InboxRule (OWA)",
             "why_benign": "Rutina. Enseñan que la regla legítima existe en las dos formas (R-29)."},
            {"what": "l.benitez desde Uruguay (riesgo bajo, unfamiliarFeatures)",
             "why_benign": "Viaje: UA de su propio celular, sesiones nuevas propias, sin reglas ni borrados. "
                           "Misma detección que el atacante — por eso la detección sola no decide."},
            {"what": "d.romero desde un ISP hogareño con Firefox (riesgo bajo)",
             "why_benign": "Guardia de IT, en Argentina, su propia sesión; solo lee correo."},
            {"what": "g.sosa: una sesión con dos IPs",
             "why_benign": "Oficina -> datos móviles del mismo país, mismo ASN de operador local. "
                           "dcount(IPAddress) by SessionId > 1 no alcanza: hay que mirar país/ASN/UA."},
            {"what": "a.godoy vuelve a iniciar sesión desde la oficina a los minutos del login vía proxy",
             "why_benign": "Es ella, sesión NUEVA y propia (la landing la mandó a otra URL). Prueba de que "
                           "la sesión robada es otra: cambiar la contraseña sin revocar no corta al atacante."},
            {"what": "Fallos de inicio de sesión (50126, 500121) de m.quiroga, j.navarro, s.lucero",
             "why_benign": "Tipeos y MFA no completado, desde sus IPs habituales."},
            {"what": "Conexiones al portal de proveedores en 203.0.113.0/24",
             "why_benign": "Destino legítimo en el mismo /24 que la infraestructura AiTM: el rango no es la respuesta."},
        ],
        "expected_decisions": {
            "verdict": "Verdadero positivo — compromiso de cuenta cloud con sesión robada (AiTM) y actividad de BEC.",
            "containment": [
                {"action": "Revocar sesiones/refresh tokens de a.godoy (Revoke-MgUserSignInSession o "
                           "'Revoke sessions' en Entra)", "priority": 1,
                 "why": "Es lo que corta la sesión robada. El token theft playbook lo pone primero."},
                {"action": "Restablecer la contraseña", "priority": 2,
                 "why": "Necesario pero NO suficiente solo: 'Password resets alone are insufficient' (2026)."},
                {"action": "Eliminar la regla de bandeja '.'", "priority": 3},
                {"action": "Revisar métodos MFA y consentimientos OAuth de la cuenta (no visibles en el SIEM)",
                 "priority": 4},
                {"action": "Bloquear las IPs del atacante / acceso condicional por ubicación o dispositivo "
                           "compatible", "priority": 5},
                {"action": "Avisar a Tesorería y a los dos proveedores por un canal fuera del correo "
                           "(teléfono conocido) y frenar pagos con cambio de cuenta", "priority": 1,
                 "why": "La ventana de recuperación bancaria es de horas/días (R-39)."},
                {"action": "Hablar con v.acosta y verificar que no ingresó credenciales", "priority": 6},
            ],
            "containment_errors": [
                "Aislar FIN-PC-04 como contención principal (no revoca la sesión — R-18). Aislarlo además "
                "de revocar no es grave; aislarlo EN VEZ de revocar es contención incompleta.",
                "Solo cambiar la contraseña.",
                "Afirmar que no hubo cambios de MFA/OAuth (no visibles).",
            ],
            "escalation": {
                "escalate": True,
                "to": "IR + Finanzas/Legal",
                "triggers": [
                    "Actividad del atacante confirmada y en curso (la sesión seguía activa al momento de la alerta)",
                    "Impacto en terceros externos: correos enviados en hilos de pago a/sobre proveedores",
                    "Posible pérdida financiera con ventana de recuperación corta (fuera de la autoridad de L2)",
                    "Telemetría faltante que solo IR puede completar (cuerpo/destinatarios de los Send, "
                    "AuditLogs de Entra)",
                ],
                "not_triggers": [
                    "La severidad 'Alta' de la alerta por sí sola",
                    "No conocer el kit de phishing exacto",
                    "Los inicios de sesión de riesgo de l.benitez/d.romero (señuelos)",
                ],
            },
        },
        "gaps_expected_in_report": [
            "Cuerpo y destinatarios de los dos Send (no hay columna en OfficeActivity — pedir message trace/eDiscovery)",
            "AuditLogs de Entra: métodos MFA agregados, consentimientos OAuth, registro de dispositivos",
            "EmailEvents: el correo de phishing original y a quién más llegó",
            "Qué buscó el atacante (SearchQueryInitiated no se audita por defecto)",
        ],
        "adaptations": [
            {"id": "R-08", "decision": "El replay que abre OWA queda como inicio de sesión INTERACTIVO en "
             "SigninLogs; los refrescos posteriores en AADNonInteractiveUserSignInLogs, siempre con la misma "
             "SessionId.", "source": "MS22 (consulta de hunting 1: SessionId del login de OfficeHome "
             "reutilizada después desde otro país) + Microsoft Learn concept-noninteractive-sign-ins "
             "(refresh de tokens = no interactivo). La partición exacta interactivo/no interactivo del "
             "PRIMER replay no está confirmada en fuente primaria: adaptación."},
            {"id": "R-09", "decision": "AADSessionId presente también en New-InboxRule/Set-InboxRule "
             "(ExchangeAdmin), ausente en ~10% de MailItemsAccessed (agregados), en ruido y cadena por igual.",
             "source": "Microsoft Learn, linkable identifiers (ejemplo con Set-Mailbox + RecordType "
             "ExchangeAdmin; nota sobre registros agregados) + MS22 consulta 3 (New-InboxRule unido por SessionId)."},
            {"id": "R-10", "decision": "'MFA requirement satisfied by claim in the token' vive en "
             "AuthenticationDetails (authenticationStepResultDetail / authenticationMethod 'Previously "
             "satisfied'), no en Status. El motor no modela AuthenticationDetails: no hay columna para ese "
             "texto en el dataset. Tampoco discriminaría: todo refresh legítimo lo trae.",
             "source": "Microsoft Learn howto-mfa-reporting; Graph authenticationDetail resource."},
            {"id": "R-11", "decision": "El login vía proxy lleva la IP del proxy y el UA REAL de la víctima "
             "(un proxy inverso retransmite los encabezados del navegador). El replay lleva el UA del atacante.",
             "source": "No confirmado en fuente primaria (MS22 describe el proxy retransmitiendo el tráfico en "
             "ambos sentidos, sin hablar del UA; algunos kits lo alteran). Adaptación documentada."},
            {"id": "R-38", "decision": "Asunto en ItemName (KQL) / Item.Subject (SPL). Sin destinatarios.",
             "source": "Azure Monitor reference OfficeActivity (ItemName; sin columna de destinatarios); "
             "Office 365 Management Activity API (ExchangeItem.Subject; recipientList existe en la API pero "
             "no como columna de OfficeActivity). La clave NO exige nombrar destinatarios."},
            {"id": "R-14", "decision": "Sufijo UPN acme.example (RFC 2606).",
             "source": "acme.com.ar está registrado y resuelve A/NS/MX reales (verificado 2026-11-03)."},
            {"id": "R-31", "decision": "Ventana de 3 días (en MS22 el atacante operó varios días más)."},
            {"id": "R-15", "decision": "Volumen no interactivo muestreado: en un tenant real es órdenes de "
             "magnitud mayor."},
            {"id": "folder", "decision": "La carpeta de destino es 'Archivo' (nombre localizado en un buzón en "
             "español), no 'Archive'."},
        ],
        "debrief_takeaways": [
            "MFA no protege contra AiTM: el atacante no adivina nada, retransmite el login real y se queda "
            "con la cookie que ya trae el claim de MFA (Microsoft, 2022).",
            "La alerta marca un momento, no el comienzo: la SessionId te lleva al primer uso.",
            "SessionId <-> AppAccessContext.AADSessionId es el puente entre 'quién entró' y 'qué hizo' "
            "(Microsoft Learn, linkable identifiers).",
            "Cambiar la contraseña no cierra una sesión ya emitida: hay que revocar ('Password resets "
            "alone are insufficient', Microsoft, 2026).",
            "Lo que no llega al SIEM (AuditLogs, cuerpo del correo) queda sin ver, no descartado.",
        ],
    }
    dump(HERE / "answer-key.yaml", key,
         "# SC-004 — clave de corrección. SELLADO: solo el subagente evaluador.\n"
         "# Generado por generate.py — no editar a mano.\n")


if __name__ == "__main__":
    main()
