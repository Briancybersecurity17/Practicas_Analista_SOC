"""
Corpus benigno Linux de ACME: 7 días de actividad normal de SRV-01
(Debian 12, nginx + php-fpm 8.2, Craft CMS). R-29.

Contra esto se miden los falsos positivos de una regla para un servidor
web Linux. Contiene a propósito lo que da FP en la vida real:
  · php-fpm8.2 -> sh -c "/usr/sbin/sendmail -t -i" (mail() de PHP usa
    popen, verificado R-22)
  · cron -> sh -c "php .../craft queue/run" (worker de cola periódico)
  · php-fpm escribiendo .php (plantillas compiladas de Craft) y archivos
    en el docroot (cpresources tras un deploy)
  · composer escribiendo vendor/composer/autoload_classmap.php (martes)
  · sesiones SSH de IT, certbot y apt saliente

Una regla "php-fpm lanza un shell" que da 0 FP contra acme-7d (Windows)
no dice nada: ese corpus no tiene el señuelo correcto.

    python benign-corpus/acme-linux-7d/generate.py
"""

import hashlib
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
rng = random.Random(7102)

START = datetime(2026, 10, 12, tzinfo=timezone.utc)   # lunes, 7 días
DAYS = 7
HOST = "SRV-01"
SRV_IP = "172.16.17.10"
PHPFPM, SH, BASH = "/usr/sbin/php-fpm8.2", "/bin/sh", "/bin/bash"
CRON, SSHD, SYSTEMD, PHP = "/usr/sbin/cron", "/usr/sbin/sshd", "/usr/lib/systemd/systemd", "/usr/bin/php"
UB = "/usr/bin/"
CRON_PID, SSHD_PID = 611, 652
WORKERS = [301102, 301107, 301115, 301121, 301130]
_used = {1, CRON_PID, SSHD_PID, *WORKERS}

events = []


def pid_at(dt):
    pid = 320000 + int((dt - START).total_seconds() * 0.9) + rng.randint(0, 40)
    while pid in _used:
        pid += 1
    _used.add(pid)
    return pid


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(label):
    return hashlib.sha256(label.encode()).hexdigest()


def proc(dt, user, pimg, ppid, img, cmd):
    e = {"ts": iso(dt), "type": "process_creation", "host": HOST, "user": user,
         "parent": {"image": pimg, "pid": ppid},
         "process": {"image": img, "pid": pid_at(dt), "cmdline": cmd},
         "noise": True}
    events.append(e)
    return e


def fcreate(dt, user, img, pid, path):
    events.append({"ts": iso(dt), "type": "file_create", "host": HOST,
                   "user": user, "process": {"image": img, "pid": pid},
                   "file": {"path": path, "name": path.rsplit("/", 1)[-1]},
                   "hashes": {"sha256": sha(iso(dt) + path)}, "noise": True})


def net(dt, img, pid, direction, dst_ip, dst_port, hostname=None, src_ip=None,
        user=None):
    e = {"ts": iso(dt), "type": "network_connection", "host": HOST}
    if user:
        e["user"] = user
    e.update({"process": {"image": img, "pid": pid},
              "dst": {"ip": dst_ip, "port": dst_port}, "protocol": "tcp",
              "direction": direction, "noise": True})
    if hostname:
        e["dst"]["hostname"] = hostname
    if src_ip:
        e["src"] = {"ip": src_ip, "port": rng.randint(49152, 65535)}
    events.append(e)


def at(d, h=None, m=None, s=None):
    return START + timedelta(days=d, hours=h if h is not None else rng.randint(0, 23),
                             minutes=m if m is not None else rng.randint(0, 59),
                             seconds=s if s is not None else rng.randint(0, 59))


IT_CMDS = ["tail -f /var/log/nginx/access.log", "systemctl status nginx",
           "systemctl status php8.2-fpm", "journalctl -u nginx -n 50",
           "df -h /var/www", "ls -la /var/www/craft/web",
           "tail -n 200 /var/log/nginx/error.log", "systemctl list-timers"]

for d in range(DAYS):
    # worker de cola: cron -> sh -c (dash hace exec de php)
    t = START + timedelta(days=d)
    while t < START + timedelta(days=d + 1):
        proc(t + timedelta(seconds=rng.randint(0, 1)), "www-data", CRON, CRON_PID,
             SH, 'sh -c "php /var/www/craft/craft queue/run"')
        t += timedelta(minutes=10)
    weekday = d < 5
    # mail() de la intranet RRHH
    for _ in range(rng.randint(10, 18) if weekday else rng.randint(0, 2)):
        proc(at(d, rng.randint(8, 17)), "www-data", PHPFPM, rng.choice(WORKERS),
             SH, 'sh -c "/usr/sbin/sendmail -t -i"')
    # plantillas compiladas y sesiones
    for _ in range(rng.randint(5, 10)):
        name = "%040x" % rng.getrandbits(160)
        fcreate(at(d), "www-data", PHPFPM, rng.choice(WORKERS),
                f"/var/www/craft/storage/runtime/compiled_templates/{name[:2]}/{name}.php")
    for _ in range(rng.randint(15, 30)):
        sess = "".join(rng.choices("abcdefghijklmnopqrstuv0123456789", k=26))
        fcreate(at(d), "www-data", PHPFPM, rng.choice(WORKERS),
                f"/var/lib/php/sessions/sess_{sess}")
    for hh in (4, 16):
        net(at(d, hh), PHPFPM, rng.choice(WORKERS), "outbound", "104.26.6.142",
            443, "api.craftcms.com", user="www-data")
    # certbot + apt
    t = at(d, rng.choice([3, 15]))
    c = proc(t, "root", SYSTEMD, 1, UB + "certbot", "/usr/bin/certbot -q renew")
    net(t + timedelta(seconds=2), UB + "certbot", c["process"]["pid"], "outbound",
        "172.65.32.248", 443, "acme-v02.api.letsencrypt.org", user="root")
    for cmd, hh in (("/usr/bin/apt-get update", rng.randint(1, 5)),
                    ("/usr/bin/apt-get upgrade -y", 6)):
        t = at(d, hh)
        proc(t, "root", SH, pid_at(t - timedelta(seconds=3)), UB + "apt-get", cmd)
        if "update" in cmd:
            net(t + timedelta(seconds=1), "/usr/lib/apt/methods/http",
                pid_at(t + timedelta(seconds=1)), "outbound", "151.101.2.132",
                80, "deb.debian.org", user="_apt")
    # sesiones SSH de IT (días hábiles)
    for _ in range(rng.randint(1, 3) if weekday else 0):
        t = at(d, rng.randint(9, 16))
        net(t, SSHD, SSHD_PID, "inbound", SRV_IP, 22, src_ip="172.16.20.14")
        bash = pid_at(t + timedelta(seconds=2))
        for cmd in rng.sample(IT_CMDS, k=rng.randint(2, 4)):
            t += timedelta(seconds=rng.randint(20, 240))
            proc(t, "deploy", BASH, bash, UB + cmd.split()[0], cmd)
    # deploy de los martes (d=1): composer + cpresources
    if d == 1:
        t = at(d, 10, 12, 40)
        net(t, SSHD, SSHD_PID, "inbound", SRV_IP, 22, src_ip="172.16.20.14")
        bash = pid_at(t + timedelta(seconds=2))
        proc(t + timedelta(seconds=30), "deploy", BASH, bash, UB + "git",
             "git -C /var/www/craft pull --ff-only")
        c = proc(t + timedelta(seconds=70), "deploy", BASH, bash, PHP,
                 "php /usr/local/bin/composer install --no-dev --optimize-autoloader")
        for k, f in enumerate(["autoload_classmap.php", "autoload_psr4.php",
                               "autoload_real.php", "autoload_static.php"]):
            fcreate(t + timedelta(seconds=80 + k), "deploy", PHP,
                    c["process"]["pid"], f"/var/www/craft/vendor/composer/{f}")
        proc(t + timedelta(seconds=200), "deploy", BASH, bash, UB + "sudo",
             "sudo systemctl reload php8.2-fpm")
        bundle = "%08x" % rng.getrandbits(32)
        for k, f in enumerate(["css/cp.css", "js/cp.js", "images/craft.svg"]):
            fcreate(t + timedelta(seconds=560 + k), "www-data", PHPFPM,
                    rng.choice(WORKERS), f"/var/www/craft/web/cpresources/{bundle}/{f}")

events.sort(key=lambda e: e["ts"])
for n, e in enumerate(events, start=1):
    e["id"] = f"bnl-{n:05d}"
events = [{"id": e["id"], **{k: v for k, v in e.items() if k != "id"}} for e in events]

with open(HERE / "events.yaml", "w", encoding="utf-8") as f:
    f.write("""# Corpus benigno ACME Linux — 7 días de SRV-01 (R-29)
#
# 🔒 Lo lee el motor, no el orquestador.
#
# Contra esto se miden los FALSOS POSITIVOS de una regla para un servidor
# web Linux. Una regla probada solo contra el ataque siempre parece perfecta.
#
# Generado por generate.py (semilla fija). No editar a mano.

""")
    yaml.safe_dump(events, f, sort_keys=False, allow_unicode=True,
                   default_flow_style=False, width=1000)

by_type = {}
for e in events:
    by_type[e["type"]] = by_type.get(e["type"], 0) + 1
print(f"  {len(events)} eventos benignos en {DAYS} días")
for t, n in sorted(by_type.items(), key=lambda x: -x[1]):
    print(f"    {t:<22} {n:>5}")
