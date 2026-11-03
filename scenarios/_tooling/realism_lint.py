"""
Lint de realismo de datos — verifica paridad de fidelidad entre ruido y
cadena de ataque sin exponer contenido de events.yaml/noise.yaml.

Reglas de ruido (R1,R3,R4,R5,R6,R7,R8,R9,R10) corren SOLO sobre
noise.yaml: movimiento lateral/afinidad anómala es exactamente la señal
que events.yaml debe poder tener. Reglas de paridad (R2 es de ruido
también; R11 vive en noise_generator companion, Tarea 4) comparan
agregados, nunca listan contenido.

spec: docs/superpowers/specs/2026-10-19-realismo-datos-threat-hunting-design.md §4.3-4.4
"""
import re
from collections import defaultdict, Counter

PRODUCTIVITY_BASENAMES = {"winword.exe", "excel.exe", "outlook.exe", "chrome.exe", "powerpnt.exe"}
SERVICE_ACCOUNTS_EXEMPT = {"svc_backup", "svc_inventory", "t.admin"}

R2_THRESHOLDS = {"winword.exe": 0.25, "excel.exe": 0.25, "chrome.exe": 0.50, "outlook.exe": 0.80}


def _is_bare_placeholder(cmdline):
    if not cmdline:
        return True
    stripped = cmdline.strip('"').strip()
    return "programa.exe" in stripped.lower() or len(stripped) < 10


def _app_basename(image):
    # Mismo criterio que engine/renderer/render.basename(), duplicado a
    # propósito: una línea no amerita acoplar scenarios/_tooling a
    # engine/renderer (R-05 — rutas Linux con '/' agrupaban mal).
    return image.replace("/", "\\").rsplit("\\", 1)[-1].lower() if image else ""


def _is_linux_host(host, host_os):
    return bool(host_os) and host_os.get(host) == "linux"


HEX_VALUE_RE = re.compile(r"^0x[0-9a-f]+$")

# Los dos tipos Kerberos de SC-003 (4769 y 4768) — ninguno tiene forma de
# proceso. Encontrado por el reviewer final: la primera versión solo
# excluía kerberos_service_ticket, dejando kerberos_tgt_request (4768,
# también de esta ronda, D-T2) sujeto a las mismas reglas de proceso.
KERBEROS_TYPES = {"kerberos_service_ticket", "kerberos_tgt_request"}

# Los 3 tipos M365/Entra de SC-004 — tampoco tienen forma de proceso: sin
# host, sin process/parent, sin hashes (confirmado contra render_event,
# Task 5 de este plan: host_required: false). Mismo criterio que
# KERBEROS_TYPES. Corrido un batch sintético de 20 cloud_signin contra
# lint_noise tal como estaba (Task 6, Step 2 del plan) — no hipótesis:
# R1 los marcaba como "cmdline placeholder" (sin 'process', cmdline=""
# cuenta como placeholder) y R9 contaba su ausencia de SHA256 contra la
# completitud. A diferencia de Kerberos, no tienen reglas de formato
# propias acá (ninguna regla KRB-L1/L2-equivalente se pidió para esta
# ronda). Paridad de completitud de sus propios campos (ej.
# user_principal_name/ip_address) entre ruido y cadena: CLOUD-R11 en
# lint_events, mismo mecanismo que KRB-R11 (deuda técnica del motor
# M365/Entra, pendiente cerrado en CLAUDE.md).
CLOUD_TYPES = {"cloud_signin", "cloud_signin_noninteractive", "mailbox_audit"}


def _kerberos_format_violations(kerberos_events, label=None):
    """KRB-L1 y KRB-L2. `label` reemplaza el id en el mensaje cuando el
    evento es de la cadena (lint_events no nombra eventos de events.yaml,
    trampa #16/#17)."""
    violations = []
    for e in kerberos_events:
        who = label or e.get("id", "?")
        # KRB-L1: el tipo de cifrado tiene que ser un string hex ("0x17"),
        # nunca un int — PyYAML convierte un literal hex SIN comillas a
        # entero al leer el YAML (ej. 0x17 -> 23), lo que rompe cualquier
        # query que compare contra el string real.
        for field in ("ticket_encryption_type", "status"):
            value = e.get(field)
            if field == "status" and value is None:
                continue
            if not isinstance(value, str) or not HEX_VALUE_RE.match(value.lower()):
                detail = "" if label else f", no {value!r}"
                violations.append(
                    f"KRB-L1: {who} {field} tiene que ser un string hex "
                    f"como \"0x17\"{detail}"
                )
        # KRB-L2: ServiceName es sAMAccountName ("svc_sql", "HOST$",
        # "krbtgt") o, en un fallo, el SPN pedido — NUNCA "cuenta@REALM".
        # Con el sufijo, `not(ServiceName endswith "$")` y el
        # `ServiceName|endswith: '$'` de Sigma dejan de excluir las
        # cuentas de máquina sin avisar (bug real, commit bc351d3).
        if e.get("type") == "kerberos_service_ticket":
            svc = e.get("service_account")
            if not isinstance(svc, str) or "@" in svc:
                detail = "" if label else f": {svc!r}"
                violations.append(
                    f"KRB-L2: {who} service_account no puede llevar @REALM "
                    f"(ni faltar){detail}"
                )
    return violations


def lint_noise(events, host_os=None):
    violations = []

    # SC-003: las reglas de proceso (R1-R10) asumen forma de
    # process_creation (parent/process/cmdline/pid) — un evento Kerberos
    # no tiene nada de eso, y sin excluirlo R1 lo marca como "cmdline
    # placeholder" y R9 lo cuenta contra la completitud de SHA256. Se
    # excluye por tipo, no se exige un "type" explícito (trampa de
    # compatibilidad: fixtures viejos de este archivo no siempre lo
    # traen, y deben seguir tratándose como proceso).
    kerberos_events = [e for e in events if e.get("type") in KERBEROS_TYPES]
    events = [e for e in events if e.get("type") not in KERBEROS_TYPES]

    # SC-004: cloud_signin/cloud_signin_noninteractive/mailbox_audit
    # tampoco tienen forma de proceso (ver comentario de CLOUD_TYPES) —
    # se excluyen antes de que R1/R2/R3/R4/R5/R6/R8/R9/R10 los traten
    # como process_creation.
    events = [e for e in events if e.get("type") not in CLOUD_TYPES]

    # KRB-L1: el tipo de cifrado tiene que ser un string hex ("0x17"),
    # nunca un int — PyYAML convierte un literal hex SIN comillas a
    # entero al leer el YAML (ej. 0x17 -> 23), lo que rompe cualquier
    # query que compare contra el string real.
    violations.extend(_kerberos_format_violations(kerberos_events))

    # R1: ningún cmdline sin ruta/placeholder
    for e in events:
        cmdline = e.get("process", {}).get("cmdline", "")
        if _is_bare_placeholder(cmdline):
            violations.append(f"R1: {e.get('id', '?')} tiene cmdline placeholder")

    # R2: valor dominante por aplicación no debe superar el umbral.
    # Un cron legítimo (ej. worker de cola) repite su cmdline cada
    # minuto de forma realista — esa repetición ES el señuelo, no un
    # defecto de ruido (spec SC-002 §3.5 D2). Se excluye del cálculo.
    # Dos exenciones más (hallado en el review final):
    #   - sendmail: PHP mail() siempre invoca -t -i salvo sendmail_path
    #     custom (verificado contra la doc de PHP) — la uniformidad es
    #     el dato real, no falta de variedad del generador.
    #   - php (fuera de los eventos de cron, es decir composer): un
    #     deploy real es "los martes" (spec SC-002 §3.1), 1-2 veces por
    #     día — con tan pocas muestras, el umbral de 50% de R2 no mide
    #     nada significativo aunque el generador SÍ tenga variedad de
    #     cmdlines (es un problema de tamaño de muestra, no de
    #     degeneración del generador, que es lo que R2 busca detectar).
    FIXED_INVOCATION_BASENAMES = {"sendmail", "php"}
    by_app = defaultdict(list)
    for e in events:
        if _app_basename(e.get("parent", {}).get("image", "")) == "cron":
            continue
        app = _app_basename(e.get("process", {}).get("image", ""))
        if app in FIXED_INVOCATION_BASENAMES:
            continue
        cmdline = e.get("process", {}).get("cmdline", "")
        if app:
            by_app[app].append(cmdline)
    for app, cmdlines in by_app.items():
        if len(cmdlines) < 3:
            continue
        counts = Counter(cmdlines)
        top_ratio = counts.most_common(1)[0][1] / len(cmdlines)
        threshold = R2_THRESHOLDS.get(app, 0.5)
        if top_ratio > threshold:
            violations.append(
                f"R2: {app} tiene un cmdline dominante por encima del umbral ({threshold:.0%})"
            )

    # R3/R4: PIDs de explorer.exe por (host, usuario) no deberían superar 2
    explorer_pids = defaultdict(set)
    for e in events:
        parent_image = e.get("parent", {}).get("image", "")
        if _app_basename(parent_image) == "explorer.exe":
            key = (e.get("host"), e.get("user"))
            pid = e.get("parent", {}).get("pid")
            if pid is not None:
                explorer_pids[key].add(pid)
    for key, pids in explorer_pids.items():
        if len(pids) > 2:
            violations.append(f"R3: sesión {key} acumula {len(pids)} PIDs de explorer.exe")

    # R5: (host, pid) de process no debería repetirse con distinta imagen el mismo día
    host_pid_image = defaultdict(set)
    for e in events:
        pid = e.get("process", {}).get("pid")
        if pid is not None:
            key = (e.get("host"), pid)
            host_pid_image[key].add(_app_basename(e.get("process", {}).get("image", "")))
    for key, images in host_pid_image.items():
        if len(images) > 1:
            violations.append(f"R5: (host,pid) {key} reutilizado por {len(images)} imágenes distintas")

    # R6: todo PID es múltiplo de 4 — rasgo de Windows (R-04), no aplica
    # a un host Linux cuando se declara host_os.
    for e in events:
        if _is_linux_host(e.get("host"), host_os):
            continue
        for role in ("parent", "process"):
            pid = e.get(role, {}).get("pid")
            if pid is not None and pid % 4 != 0:
                violations.append(f"R6: {e.get('id', '?')} PID de {role} no múltiplo de 4 ({pid})")

    # R7: afinidad usuario->host >=90% en <=2 hosts, exento personal de servicio
    by_user_hosts = defaultdict(list)
    for e in events:
        user = e.get("user", "")
        name = user.split("\\")[-1] if user else ""
        if name and name not in SERVICE_ACCOUNTS_EXEMPT:
            by_user_hosts[user].append(e.get("host"))
    for user, host_list in by_user_hosts.items():
        if len(host_list) < 3:
            continue
        counts = Counter(host_list)
        top2 = sum(c for _, c in counts.most_common(2))
        ratio = top2 / len(host_list)
        if ratio < 0.9:
            violations.append(f"R7: {user} dispersa actividad (afinidad {ratio:.0%} < 90%)")

    # R8: apps de productividad no deberían estar en SRV-*
    for e in events:
        host = e.get("host", "")
        app = _app_basename(e.get("process", {}).get("image", ""))
        if host.startswith("SRV-") and app in PRODUCTIVITY_BASENAMES:
            violations.append(f"R8: {app} presente en servidor {host}")

    # R9: completitud de SHA256 >=90% en eventos con hash esperable
    # (process_creation). Sysmon for Linux emite "-" (verificado contra
    # Splunk Research, R-06) — un host Linux no entra al denominador.
    r9_events = [e for e in events if not _is_linux_host(e.get("host"), host_os)]
    with_hash = sum(1 for e in r9_events if e.get("hashes", {}).get("sha256"))
    if r9_events and with_hash / len(r9_events) < 0.9:
        violations.append(f"R9: completitud de SHA256 {with_hash}/{len(r9_events)} por debajo de 90%")

    # R10: un hash no debería compartirse entre basenames distintos
    hash_to_apps = defaultdict(set)
    for e in events:
        h = e.get("hashes", {}).get("sha256")
        if h:
            hash_to_apps[h].add(_app_basename(e.get("process", {}).get("image", "")))
    for h, apps in hash_to_apps.items():
        if len(apps) > 1:
            violations.append(f"R10: hash compartido entre aplicaciones distintas ({len(apps)})")

    return violations


def lint_events(noise_events, chain_events, host_os=None):
    """R1, R6, R11 — corren sobre AMBOS (noise y events), mensajes sin
    conteos absolutos de events.yaml (trampa #16/#17)."""
    violations = []

    # SC-003: los eventos Kerberos no tienen forma de proceso (mismo
    # criterio que lint_noise). Se separan y se lintean con sus propias
    # reglas: formato (KRB-L1/L2) en la cadena, y paridad de completitud
    # de sus campos opcionales (KRB-R11) — la sola presencia de src.ip o
    # status en la cadena y no en el ruido delataría el ataque (#16).
    krb_chain = [e for e in chain_events if e.get("type") in KERBEROS_TYPES]
    krb_noise = [e for e in noise_events if e.get("type") in KERBEROS_TYPES]
    chain_events = [e for e in chain_events if e.get("type") not in KERBEROS_TYPES]
    noise_events = [e for e in noise_events if e.get("type") not in KERBEROS_TYPES]

    # SC-004: mismo criterio — cloud_signin/cloud_signin_noninteractive/
    # mailbox_audit no tienen forma de proceso. Sin excluirlos, R1(events)
    # marca "cmdline placeholder" en una cadena real cloud, y R11 infla la
    # diferencia de completitud de process.pid/parent.pid/hashes.sha256
    # cuando el ruido mezcla eventos cloud con eventos de endpoint
    # (confirmado con un batch sintético mixto, Task 6 Step 2).
    cloud_chain = [e for e in chain_events if e.get("type") in CLOUD_TYPES]
    cloud_noise = [e for e in noise_events if e.get("type") in CLOUD_TYPES]
    chain_events = [e for e in chain_events if e.get("type") not in CLOUD_TYPES]
    noise_events = [e for e in noise_events if e.get("type") not in CLOUD_TYPES]

    if krb_chain:
        violations.extend(sorted(set(
            _kerberos_format_violations(krb_chain, label="(cadena real)"))))
        for etype in KERBEROS_TYPES:
            c = [e for e in krb_chain if e.get("type") == etype]
            n = [e for e in krb_noise if e.get("type") == etype]
            if not c:
                continue
            if not n:
                violations.append(
                    f"KRB-R11: la cadena tiene {etype} pero el ruido no — "
                    f"el tipo de evento solo ya delata el ataque")
                continue
            fields = set().union(*(e.keys() for e in c + n)) - {
                "id", "attck", "noise", "chain_step"}
            for field in sorted(fields):
                cc = sum(1 for e in c if e.get(field) not in (None, "")) / len(c)
                nc = sum(1 for e in n if e.get(field) not in (None, "")) / len(n)
                if abs(cc - nc) > 0.15:
                    violations.append(
                        f"KRB-R11: paridad de completitud de {field} en {etype} "
                        f"entre ruido y cadena difiere más de 15pp")

    # CLOUD-R11 (deuda técnica del motor M365/Entra, cerrada en
    # CLAUDE.md): mismo mecanismo que KRB-R11 — paridad de completitud
    # de los campos propios de cloud_signin/cloud_signin_noninteractive/
    # mailbox_audit (session_id, location_country, user_agent...) entre
    # ruido y cadena, sin listar valores (trampa #16/#17).
    if cloud_chain:
        for etype in CLOUD_TYPES:
            c = [e for e in cloud_chain if e.get("type") == etype]
            n = [e for e in cloud_noise if e.get("type") == etype]
            if not c:
                continue
            if not n:
                violations.append(
                    f"CLOUD-R11: la cadena tiene {etype} pero el ruido no — "
                    f"el tipo de evento solo ya delata el ataque")
                continue
            fields = set().union(*(e.keys() for e in c + n)) - {
                "id", "attck", "noise", "chain_step"}
            for field in sorted(fields):
                cc = sum(1 for e in c if e.get(field) not in (None, "")) / len(c)
                nc = sum(1 for e in n if e.get(field) not in (None, "")) / len(n)
                if abs(cc - nc) > 0.15:
                    violations.append(
                        f"CLOUD-R11: paridad de completitud de {field} en {etype} "
                        f"entre ruido y cadena difiere más de 15pp")

    for e in chain_events:
        cmdline = e.get("process", {}).get("cmdline", "")
        if _is_bare_placeholder(cmdline):
            violations.append("R1(events): hay un cmdline placeholder en la cadena real")
        if _is_linux_host(e.get("host"), host_os):
            continue  # R6: PID%4 es rasgo de Windows, no aplica a Linux
        for role in ("parent", "process"):
            pid = e.get(role, {}).get("pid")
            if pid is not None and pid % 4 != 0:
                violations.append(f"R6(events): hay un PID de {role} no múltiplo de 4 en la cadena real")

    def _completeness(events, field_path):
        if not events:
            return 0.0
        count = 0
        for e in events:
            node = e
            for part in field_path.split("."):
                node = node.get(part, {}) if isinstance(node, dict) else {}
            if node not in ({}, None, ""):
                count += 1
        return count / len(events)

    # hashes.sha256 e integrity no existen en Sysmon for Linux (R-06) —
    # un host Linux entraría siempre en 0, inflando la diferencia sin
    # que sea un defecto real de paridad.
    os_sensitive_fields = {"hashes.sha256", "integrity"}
    for field in ("hashes.sha256", "process.pid", "parent.pid", "integrity"):
        if field in os_sensitive_fields:
            noise_for_field = [e for e in noise_events if not _is_linux_host(e.get("host"), host_os)]
            chain_for_field = [e for e in chain_events if not _is_linux_host(e.get("host"), host_os)]
        else:
            noise_for_field, chain_for_field = noise_events, chain_events
        noise_c = _completeness(noise_for_field, field)
        chain_c = _completeness(chain_for_field, field)
        if abs(noise_c - chain_c) > 0.15:
            violations.append(
                f"R11: paridad de completitud de {field} entre ruido y cadena difiere "
                f"más de 15pp — completá el campo en el lado con menos"
            )

    return violations
