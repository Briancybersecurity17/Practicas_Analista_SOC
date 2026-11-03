"""
Generador de ruido con paridad de fidelidad para escenarios.

Produce eventos process_creation neutrales (schema/event-types.yaml)
con la misma calidad de campo que una cadena de ataque curada a mano:
cmdlines reales, PID de sesión estable, afinidad usuario->host,
procesos de productividad ausentes de servidores.

No lee scenarios/*/events.yaml ni noise.yaml ni generate.py — funciones
puras, sin dependencia del dataset. spec: docs/superpowers/specs/
2026-10-19-realismo-datos-threat-hunting-design.md §4.
"""
from pathlib import Path
from collections import defaultdict
import hashlib
import yaml

ROOT = Path(__file__).resolve().parent
TEMPLATES_PATH = ROOT / "cmdline_templates.yaml"
LINUX_TEMPLATES_PATH = ROOT / "linux_cmdline_templates.yaml"

# Nunca debe aparecer como clave en un evento generado (SPEC §4.2.3)
ANSWER_KEY_FIELDS = {"attck", "noise", "chain_step"}

PRODUCTIVITY_APPS = {
    "outlook": ("OUTLOOK.EXE", r"C:\Program Files\Microsoft Office\Root\Office16\OUTLOOK.EXE"),
    "winword": ("WINWORD.EXE", r"C:\Program Files\Microsoft Office\Root\Office16\WINWORD.EXE"),
    "excel": ("EXCEL.EXE", r"C:\Program Files\Microsoft Office\Root\Office16\EXCEL.EXE"),
    "chrome": ("chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
}

EXPLORER_IMAGE = r"C:\Windows\explorer.exe"
SERVICE_ACCOUNTS_EXEMPT_FROM_AFFINITY = {"svc_backup", "svc_inventory", "t.admin"}


def _load_templates():
    return yaml.safe_load(TEMPLATES_PATH.read_text(encoding="utf-8"))


def _load_linux_templates():
    return yaml.safe_load(LINUX_TEMPLATES_PATH.read_text(encoding="utf-8"))


def _gen_linux_pid(rng, used_pids):
    """PIDs sin paso de 4 — ese patrón es un rasgo de Windows (R-04),
    no de Linux."""
    while True:
        pid = rng.randrange(1000, 50000)
        if pid not in used_pids:
            used_pids.add(pid)
            return pid


def _stable_hash_pool():
    """2 hashes por aplicación, deterministas por nombre — nunca
    compartidos entre basenames (R10)."""
    pool = {}
    for app in PRODUCTIVITY_APPS:
        pool[app] = [
            hashlib.sha256(f"{app}-v1".encode()).hexdigest(),
            hashlib.sha256(f"{app}-v2".encode()).hexdigest(),
        ]
    return pool


_HASH_POOL = _stable_hash_pool()


def _is_service_account(user):
    name = user.split("\\")[-1]
    return name in SERVICE_ACCOUNTS_EXEMPT_FROM_AFFINITY


def _assign_affinity(rng, hosts, users):
    """Cada persona (no exenta) recibe como máximo 2 hosts fijos (R7:
    afinidad >=90% en <=2 hosts). Con más workstations que personas,
    los hosts sobrantes no reciben ruido de productividad ese día —
    preferible a diluir la afinidad por persona (Review Focus #4)."""
    servers = [h for h in hosts if h.startswith("SRV-")]
    workstations = [h for h in hosts if h not in servers]
    people = [u for u in users if not _is_service_account(u)]

    affinity = defaultdict(list)
    pool = list(workstations)
    rng.shuffle(pool)
    i = 0
    while pool and any(len(affinity[p]) < 2 for p in people):
        person = people[i % len(people)]
        if len(affinity[person]) < 2:
            affinity[person].append(pool.pop())
        i += 1
    return affinity, servers


def _gen_session_pid(rng, used_pids):
    while True:
        pid = rng.randrange(1000, 50000, 4)
        if pid not in used_pids:
            used_pids.add(pid)
            return pid


def gen_process_noise(rng, hosts, users, day):
    """Genera eventos process_creation de ruido para un día.

    rng: random.Random (determinista en tests).
    hosts: lista de hostnames.
    users: lista de cuentas DOMINIO\\usuario.
    day: fecha ISO "YYYY-MM-DD".

    Devuelve list[dict], cada dict un evento neutral sin 'noise' (el
    llamador lo agrega, ver generate.py).
    """
    templates = _load_templates()
    affinity, servers = _assign_affinity(rng, hosts, users)

    used_pids = set()
    session_pid_by_host_user = {}
    events = []
    evt_counter = 1

    for person, their_hosts in affinity.items():
        for host in their_hosts:
            key = (host, person)
            if key not in session_pid_by_host_user:
                session_pid_by_host_user[key] = _gen_session_pid(rng, used_pids)
            explorer_pid = session_pid_by_host_user[key]

            n_events = rng.randint(8, 18)
            for _ in range(n_events):
                app = rng.choice(list(PRODUCTIVITY_APPS.keys()))
                basename, fullpath = PRODUCTIVITY_APPS[app]
                app_templates = templates["templates"][app]
                tpl = rng.choices(
                    [t["cmdline"] for t in app_templates],
                    weights=[t["weight"] for t in app_templates],
                    k=1,
                )[0]
                cmdline = tpl.format(
                    user=person.split("\\")[-1],
                    cache="".join(rng.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", k=8)),
                    doc=rng.choice(["Reporte", "Minuta", "Plan", "Presupuesto", "Notas"]),
                    libro=rng.choice(["Presupuesto_2026", "Cierre_Marzo", "Inventario"]),
                    depto=rng.choice(["Finanzas", "RRHH", "IT"]),
                    mes=rng.choice(["Enero", "Febrero", "Marzo"]),
                    dominio_benigno="intranet.acme.local",
                    ruta="portal",
                    n=rng.randint(1, 999),
                    h=f"{rng.randrange(16**8):08x},{rng.randrange(16**8):08x}",
                    b64="".join(rng.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789", k=16)),
                )
                parent_choices = templates["parent_affinity"][app]
                parent_name = rng.choice(parent_choices)
                if parent_name == "explorer.exe":
                    parent_image, parent_pid = EXPLORER_IMAGE, explorer_pid
                else:
                    parent_image = PRODUCTIVITY_APPS.get(
                        parent_name.lower().replace(".exe", ""), (None, fullpath)
                    )[1] if parent_name.upper() != "SVCHOST.EXE" else r"C:\Windows\System32\svchost.exe"
                    parent_pid = _gen_session_pid(rng, used_pids)

                hour = rng.randint(7, 19)
                minute = rng.randint(0, 59)
                second = rng.randint(0, 59)
                event = {
                    "id": f"evt-noise-{evt_counter:04d}",
                    "ts": f"{day}T{hour:02d}:{minute:02d}:{second:02d}Z",
                    "type": "process_creation",
                    "host": host,
                    "user": person,
                    "parent": {"image": parent_image, "pid": parent_pid},
                    "process": {
                        "image": fullpath,
                        "pid": _gen_session_pid(rng, used_pids),
                        "cmdline": cmdline,
                    },
                    "integrity": "Medium",
                }
                if rng.random() < 0.97:  # >=90% de completitud (R9) con margen para pools chicos
                    event["hashes"] = {"sha256": rng.choice(_HASH_POOL[app])}
                events.append(event)
                evt_counter += 1

    return events


def gen_linux_server_noise(rng, hosts, day):
    """Genera eventos process_creation de ruido para servidores Linux
    (nginx+php-fpm) en un día.

    rng: random.Random (determinista en tests).
    hosts: lista de hostnames (servidores Linux, ej. ["SRV-01"]).
    day: fecha ISO "YYYY-MM-DD".

    A diferencia de gen_process_noise: sin afinidad usuario↔host (un
    servidor no tiene "dueño"), sin PID múltiplo de 4 (rasgo Windows,
    R-04), y 24/7 en vez de 07-19 (un servidor público no cierra de
    noche, y cron corre fuera de horario laboral — R-04/R-15).
    Devuelve list[dict], cada dict un evento neutral sin 'noise' (el
    llamador lo agrega, igual que gen_process_noise).
    """
    if not hosts:
        return []

    templates = _load_linux_templates()
    apps = list(templates["templates"].keys())
    app_weights = [templates["app_weights"][a] for a in apps]

    used_pids = set()
    events = []
    evt_counter = 1

    for host in hosts:
        # PID estable por proceso padre de sesión larga (cron, sshd) —
        # mismo principio que session_pid_by_host_user en
        # gen_process_noise: un demonio no cambia de PID entre eventos
        # del mismo día (hallado en el review final).
        daemon_pid = {
            "/usr/sbin/cron": _gen_linux_pid(rng, used_pids),
            "/usr/sbin/sshd": _gen_linux_pid(rng, used_pids),
        }

        n_events = rng.randint(40, 70)  # suficiente volumen para que R2 no dispare por azar con pocas muestras
        for _ in range(n_events):
            app = rng.choices(apps, weights=app_weights, k=1)[0]
            app_templates = templates["templates"][app]
            cmdline = rng.choices(
                [t["cmdline"] for t in app_templates],
                weights=[t["weight"] for t in app_templates],
                k=1,
            )[0]
            parent_image = templates["parent_images"][app]
            process_image = templates["process_images"][app]
            parent_pid = daemon_pid.get(parent_image, _gen_linux_pid(rng, used_pids))

            hour = rng.randint(0, 23)   # 24/7, no 07-19 (R-04/R-15)
            minute = rng.randint(0, 59)
            second = rng.randint(0, 59)
            events.append({
                "id": f"evt-noise-linux-{evt_counter:04d}",
                "ts": f"{day}T{hour:02d}:{minute:02d}:{second:02d}Z",
                "type": "process_creation",
                "host": host,
                "user": templates["users"][app],
                "parent": {"image": parent_image, "pid": parent_pid},
                "process": {
                    "image": process_image,
                    "pid": _gen_linux_pid(rng, used_pids),
                    "cmdline": cmdline,
                },
                # Sysmon for Linux no reporta integrity ni hash (R-06,
                # verificado contra Splunk Research) — se omiten, no se
                # inventan.
            })
            evt_counter += 1

    return events


KERBEROS_DOMAIN = "ACME.LOCAL"
_SYNTHETIC_WORKSTATIONS = [f"WKSTN-{i:02d}" for i in range(1, 15)]


def gen_kerberos_noise(rng, hosts, users, service_accounts, day, cipher_policy=None):
    """Genera eventos kerberos_service_ticket (4769) de ruido para un
    Domain Controller.

    rng: random.Random (determinista en tests).
    hosts: DC(s) donde se registra el log (ej. ["SRV-02"]).
    users: cuentas humanas — requesters legítimos, baja tasa de tickets.
    service_accounts: cuentas de servicio reales con SPN.
    day: fecha ISO "YYYY-MM-DD".
    cipher_policy: dict opcional {cuenta_de_servicio: "0x17"|"0x12"|...}
      — política de cifrado ESTABLE por cuenta para todo el día (D-T4:
      el downgrade se enseña por cambio de línea base, no por un campo
      que lo declare). Las cuentas no listadas usan AES ("0x12"), el
      default real desde el endurecimiento de RC4 (D-T1).

    Devuelve list[dict], cada dict un evento neutral sin 'noise' (el
    llamador lo agrega, igual que los demás gen_*).
    """
    if not hosts:
        return []

    cipher_policy = cipher_policy or {}
    events = []
    evt_counter = 1
    ip_by_requester = {}

    def ip_for(requester):
        # Afinidad requester -> IP (trampa #16, hallado por el reviewer
        # final): si la cadena sellada trae src.ip y el ruido no, la
        # sola presencia de la columna delata el ataque. Cada requester
        # pide SIEMPRE desde la misma IP, como en un AD real.
        if requester not in ip_by_requester:
            ip_by_requester[requester] = f"::ffff:10.10.{rng.randint(6, 9)}.{rng.randint(2, 254)}"
        return ip_by_requester[requester]

    def add_event(requester, service_account, cipher, event_type="kerberos_service_ticket"):
        nonlocal evt_counter
        hour, minute, second = rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)
        event = {
            "id": f"evt-noise-krb-{evt_counter:04d}",
            "ts": f"{day}T{hour:02d}:{minute:02d}:{second:02d}Z",
            "type": event_type,
            "host": rng.choice(hosts),
            "requester": requester,
            "ticket_encryption_type": cipher,
            "status": "0x0",
            "src.ip": ip_for(requester),
        }
        if event_type == "kerberos_service_ticket":
            event["service_account"] = service_account
        events.append(event)
        evt_counter += 1

    # Mayoría: cuentas de máquina pidiendo tickets de servicio (al DC o
    # entre sí) y renovaciones de krbtgt — el piso de tráfico "aburrido"
    # real de cualquier DC. Siempre AES: las cuentas de máquina no
    # tienen la excepción legacy habilitada.
    for _ in range(rng.randint(60, 90)):
        workstation = rng.choice(_SYNTHETIC_WORKSTATIONS)
        add_event(
            requester=f"{workstation}$@{KERBEROS_DOMAIN}",
            # ServiceName NUNCA lleva sufijo @REALM (sAMAccountName-style
            # real: "krbtgt", "HOST$") -- con el sufijo, el filtro
            # canónico `endswith "$"` nunca matchea, y la exclusión de
            # cuentas de máquina queda rota en silencio (hallado por
            # soc-mentor escribiendo el contenido sellado de SC-003).
            service_account=rng.choice([f"{workstation}$", "krbtgt"]),
            cipher="0x12",
        )

    # Minoría: cuentas de servicio reales pedidas por cuentas humanas,
    # cada cuenta de servicio con su política de cifrado estable.
    if service_accounts:
        for _ in range(rng.randint(5, 10)):
            account = rng.choice(service_accounts)
            requester = rng.choice(users) if users else "it-admin"
            add_event(
                requester=f"{requester}@{KERBEROS_DOMAIN}",
                service_account=account,  # sin sufijo @REALM, ver nota arriba
                cipher=cipher_policy.get(account, "0x12"),
            )

    # TGT (4768, D-T2): solo ruido, nunca parte de la cadena. Una
    # renovación por persona es realista (logon matinal); alcanza para
    # que el filtro por EventID no sea trivial (K-22: la presencia/
    # ausencia del TGT del atacante es decisión del contenido sellado,
    # no de este generador).
    for user in users:
        add_event(
            requester=f"{user}@{KERBEROS_DOMAIN}",
            service_account=None,
            cipher="0x12",
            event_type="kerberos_tgt_request",
        )

    return events


M365_CLIENT_APPS = [
    "Browser", "Mobile Apps and Desktop clients", "Exchange ActiveSync", "Other clients",
]

M365_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edg/123.0.0.0",
]

M365_APPS = [
    "Office 365 Exchange Online", "Microsoft Teams", "SharePoint Online", "Skype for Business Online",
]

M365_HOME_COUNTRY = "AR"  # ACME es acme.example (detection/org/inventory.yaml) -- mismo criterio
# que KERBEROS_DOMAIN: constante del módulo, no parámetro, porque ningún
# llamador hoy necesita otro país.

_DEFAULT_IP_POOL = [f"203.0.113.{n}" for n in range(10, 30)]


def _hash_unit(key, salt):
    """Float determinista en [0, 1) a partir de key+salt -- selección
    estable SIN depender del estado de un rng compartido (bloqueante
    SC-004: gen_cloud_signin_noise y gen_mailbox_audit_noise se llaman
    por separado, a veces con instancias de rng distintas, y antes cada
    una armaba su propio perfil consumiendo el rng en un orden distinto
    -- la IP de buzón quedaba desconectada de la IP de sign-in de la
    misma persona)."""
    digest = hashlib.sha256(f"{key}|{salt}".encode()).hexdigest()
    return int(digest[:8], 16) / 0x100000000


def _build_cloud_profile(users, egress_ips):
    """Perfil usuario->(IP, user-agent) estable, determinista por
    usuario: cada persona tiene una IP de oficina fija, user-agent fijo
    (mismo dispositivo/navegador todos los días -- antes se elegía al
    azar por evento) y, para la mitad de las personas, una segunda IP
    estable (remoto/celular) -- nunca N IPs/UAs al azar por evento.
    gen_cloud_signin_noise y gen_mailbox_audit_noise llaman a esta misma
    función con el mismo pool de egress_ips para que la IP de buzón de
    una persona coincida con su IP de sign-in."""
    pool = list(egress_ips) if egress_ips else list(_DEFAULT_IP_POOL)
    profile = {}
    for user in users:
        idx = min(int(_hash_unit(user, "ip-primary") * len(pool)), len(pool) - 1)
        primary = pool[idx]
        secondary = None
        if _hash_unit(user, "ip-has-secondary") < 0.5:
            octet = int(_hash_unit(user, "ip-secondary-octet") * 253) + 2
            secondary = f"198.51.100.{octet}"
            if secondary == primary:
                secondary = f"198.51.100.{(octet % 253) + 2}"
        ua_idx = min(int(_hash_unit(user, "user-agent") * len(M365_USER_AGENTS)), len(M365_USER_AGENTS) - 1)
        profile[user] = {"primary": primary, "secondary": secondary, "ua": M365_USER_AGENTS[ua_idx]}
    return profile


def gen_cloud_signin_noise(rng, users, upn_suffix, egress_ips, day):
    """Genera eventos cloud_signin / cloud_signin_noninteractive de
    ruido para Entra ID (Azure AD) en un día.

    rng: random.Random (determinista en tests).
    users: cuentas humanas, SIN sufijo (ej. "j.perez") -- se les agrega
      upn_suffix para formar user_principal_name.
    upn_suffix: dominio de UPN (ej. "acme365.onmicrosoft.com").
    egress_ips: IPs de egreso corporativas (oficina/VPN) -- pool desde
      el que se asigna la IP "de oficina" de cada persona.
    day: fecha ISO "YYYY-MM-DD".

    Sin host (cloud_signin no tiene host_required, SPEC schema/
    event-types.yaml). Cada persona tiene varias "sesiones" en el día:
    un login interactivo que abre la sesión (session_id nuevo) seguido
    de varios refrescos no interactivos que REUSAN ese mismo session_id
    y la misma IP -- el tráfico real de un tenant M365 (training/
    toy-datasets/oficina-m365.yaml, sess-legit-2 se reusa igual).
    Devuelve list[dict] neutral, sin 'noise' (el llamador lo agrega,
    igual que los demás gen_*).
    """
    if not users:
        return []

    profile = _build_cloud_profile(users, egress_ips)
    events = []
    evt_counter = 1

    for user in users:
        upn = f"{user}@{upn_suffix}"
        prof = profile[user]
        n_sessions = rng.randint(2, 5)
        for session_n in range(n_sessions):
            use_secondary = bool(prof["secondary"]) and rng.random() < 0.25
            ip = prof["secondary"] if use_secondary else prof["primary"]
            session_id = f"sess-{hashlib.sha256(f'{user}-{day}-{session_n}'.encode()).hexdigest()[:12]}"
            # Horario laboral desde la IP de oficina; el acceso remoto
            # (celular/VPN) no respeta ese horario (R-04/R-15, mismo
            # principio que gen_linux_server_noise para 24/7).
            hour = rng.randint(0, 23) if use_secondary else rng.randint(7, 19)
            minute, second = rng.randint(0, 59), rng.randint(0, 59)

            def make_event(event_type, interactive):
                nonlocal evt_counter
                event = {
                    "id": f"evt-noise-cloud-{evt_counter:04d}",
                    "ts": f"{day}T{hour:02d}:{minute:02d}:{second:02d}Z",
                    "type": event_type,
                    "user_principal_name": upn,
                    "ip_address": ip,
                    "user_agent": prof["ua"],
                    "client_app_used": rng.choice(M365_CLIENT_APPS),
                    "app_display_name": rng.choice(M365_APPS),
                    "result_type": "0",
                    "conditional_access_status": rng.choice(["success", "notApplied"]),
                    "session_id": session_id,
                    "location_country": M365_HOME_COUNTRY,
                }
                if interactive:
                    event["is_interactive"] = "true"
                events.append(event)
                evt_counter += 1

            make_event("cloud_signin", interactive=True)
            for _ in range(rng.randint(2, 6)):
                minute = (minute + rng.randint(1, 20)) % 60
                make_event("cloud_signin_noninteractive", interactive=False)

    return events


MAILBOX_OPERATIONS = [
    ("MailItemsAccessed", 50),
    ("Send", 20),
    ("FolderBind", 10),
    ("SoftDelete", 8),
    ("MoveToDeletedItems", 5),
    ("UpdateInboxRules", 4),
    ("New-InboxRule", 3),
]

MAILBOX_CLIENTS = [
    "Client=OWA;Action=ViaProxy",
    "Client=OutlookService;",
    "Client=REST;Client=RestSystem;",
    "Microsoft.Exchange.WebServices;Microsoft Office/16.0",
]


def gen_mailbox_audit_noise(rng, users, upn_suffix, egress_ips, day):
    """Genera eventos mailbox_audit de ruido para Exchange Online en un
    día.

    rng: random.Random (determinista en tests).
    users: cuentas humanas, SIN sufijo (ej. "j.perez").
    upn_suffix: dominio de UPN (ej. "acme365.onmicrosoft.com").
    egress_ips: el MISMO pool que se le pasa a gen_cloud_signin_noise --
      client_ip usa el perfil usuario->IP compartido (_build_cloud_
      profile) para que el buzón de una persona se acceda desde la
      misma IP que su sign-in (bloqueante SC-004: antes cada función
      armaba su propio perfil con pools distintos y quedaban
      desconectadas).
    day: fecha ISO "YYYY-MM-DD".

    Mayoría MailItemsAccessed/Send (uso rutinario del buzón); minoría
    con reglas (UpdateInboxRules/New-InboxRule) -- una persona real
    también crea una regla de vacaciones de vez en cuando, así que la
    sola PRESENCIA de ese tipo de operación en el ruido no delata nada
    (mismo principio que las cuentas de servicio reales como minoría en
    gen_kerberos_noise). Sin host (mailbox_audit no tiene host_required).
    Devuelve list[dict] neutral, sin 'noise'.
    """
    if not users:
        return []

    profile = _build_cloud_profile(users, egress_ips)
    operations = [op for op, _ in MAILBOX_OPERATIONS]
    weights = [w for _, w in MAILBOX_OPERATIONS]

    events = []
    evt_counter = 1
    for user in users:
        upn = f"{user}@{upn_suffix}"
        prof = profile[user]
        n_events = rng.randint(15, 30)
        for _ in range(n_events):
            op = rng.choices(operations, weights=weights, k=1)[0]
            use_secondary = bool(prof["secondary"]) and rng.random() < 0.25
            ip = prof["secondary"] if use_secondary else prof["primary"]
            hour = rng.randint(0, 23) if use_secondary else rng.randint(7, 19)
            minute, second = rng.randint(0, 59), rng.randint(0, 59)
            # Puerto efímero -- distinto por request, pero la IP es la
            # misma de la persona (R-07, ya verificado en el renderer:
            # ClientIP se guarda "IP:puerto" sin parsear).
            port = rng.randint(1024, 65535)

            events.append({
                "id": f"evt-noise-mbx-{evt_counter:04d}",
                "ts": f"{day}T{hour:02d}:{minute:02d}:{second:02d}Z",
                "type": "mailbox_audit",
                "operation": op,
                "user_id": upn,
                "mailbox_owner_upn": upn,
                "client_ip": f"{ip}:{port}",
                "client_info_string": rng.choice(MAILBOX_CLIENTS),
            })
            evt_counter += 1

    return events
