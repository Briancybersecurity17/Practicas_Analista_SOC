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
    return image.rsplit("\\", 1)[-1].lower() if image else ""


def lint_noise(events):
    violations = []

    # R1: ningún cmdline sin ruta/placeholder
    for e in events:
        cmdline = e.get("process", {}).get("cmdline", "")
        if _is_bare_placeholder(cmdline):
            violations.append(f"R1: {e.get('id', '?')} tiene cmdline placeholder")

    # R2: valor dominante por aplicación no debe superar el umbral
    by_app = defaultdict(list)
    for e in events:
        app = _app_basename(e.get("process", {}).get("image", ""))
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

    # R6: todo PID es múltiplo de 4
    for e in events:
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

    # R9: completitud de SHA256 >=90% en eventos con hash esperable (process_creation)
    with_hash = sum(1 for e in events if e.get("hashes", {}).get("sha256"))
    if events and with_hash / len(events) < 0.9:
        violations.append(f"R9: completitud de SHA256 {with_hash}/{len(events)} por debajo de 90%")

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


def lint_events(noise_events, chain_events):
    """R1, R6, R11 — corren sobre AMBOS (noise y events), mensajes sin
    conteos absolutos de events.yaml (trampa #16/#17)."""
    violations = []

    for e in chain_events:
        cmdline = e.get("process", {}).get("cmdline", "")
        if _is_bare_placeholder(cmdline):
            violations.append("R1(events): hay un cmdline placeholder en la cadena real")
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

    for field in ("hashes.sha256", "process.pid", "parent.pid", "integrity"):
        noise_c = _completeness(noise_events, field)
        chain_c = _completeness(chain_events, field)
        if abs(noise_c - chain_c) > 0.15:
            violations.append(
                f"R11: paridad de completitud de {field} entre ruido y cadena difiere "
                f"más de 15pp — completá el campo en el lado con menos"
            )

    return violations
