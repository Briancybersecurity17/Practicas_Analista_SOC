"""
SC-003 — generador del dataset: cadena (events.yaml) + ruido con
señuelos (noise.yaml) del log de Seguridad del DC (SRV-02).

🔒 SELLADO (SPEC §4.2, CLAUDE.md): este archivo construye la cadena de
ataque y los señuelos con parámetros explícitos — leerlo equivale a leer
la clave. Lo lee el motor (vía los YAML que produce), no el orquestador.

    python scenarios/SC-003-kerberoasting/generate.py

`build_day()` también lo usa benign-corpus/acme-dc-7d/generate.py: el
corpus benigno tiene que ser el MISMO DC en días sin ataque, con la
misma política de cifrado por cuenta, para que la línea base sea real.

Formato de campos (verificado contra Microsoft Learn y
ultimatewindowssecurity.com, eventos 4768/4769):
  · 4769 requester  = "cuenta@ACME.LOCAL" (Account Name con realm)
  · 4768 requester  = "cuenta" (sin realm)
  · service_account = sAMAccountName SIN realm si el ticket sale
                      ("svc_x", "HOST$", "krbtgt"); el SPN pedido si
                      falla (0xE + tipo 0xffffffff)
  · src.ip          = "::ffff:<IPv4>" (Client Address real)
  · todo hex como string, timestamps a segundo exacto (K-12)
"""

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scenarios" / "_tooling"))

from noise_generator import gen_kerberos_noise  # noqa: E402
from realism_lint import lint_events, lint_noise  # noqa: E402

REALM = "ACME.LOCAL"
DC = "SRV-02"
AES, RC4, FAIL_ETYPE = "0x12", "0x17", "0xffffffff"
OK, ETYPE_NOTSUPP = "0x0", "0xE"
CASE_DAY = "2026-10-27"
SEED = 3003

INVENTORY = yaml.safe_load(
    (ROOT / "detection" / "org" / "inventory.yaml").read_text(encoding="utf-8"))
HOST_IP = {h["id"]: f"::ffff:{h['ip']}" for h in INVENTORY["hosts"]}
SRV03_IP = HOST_IP["SRV-03"]

# (persona, host, T0 del logon matinal el día del caso)
PERSONS = [
    ("c.ibarra",   "REC-PC-01",  "07:52:14"),
    ("m.quiroga",  "REC-PC-02",  "08:02:11"),
    ("s.lucero",   "REC-PC-03",  "08:31:40"),
    ("g.sosa",     "FIN-PC-02",  "08:10:05"),
    ("v.acosta",   "FIN-PC-05",  "08:47:22"),
    ("l.benitez",  "FIN-PC-09",  "08:05:51"),
    ("e.medina",   "FIN-PC-12",  "09:02:37"),
    ("p.herrera",  "RRHH-PC-01", "08:15:09"),
    ("j.navarro",  "RRHH-PC-04", "08:58:44"),
    ("n.ferreyra", "IT-PC-01",   "07:45:30"),
    ("d.romero",   "IT-PC-02",   "08:20:18"),
    ("r.vidal",    "IT-PC-04",   "08:39:03"),
]
PEOPLE = [p for p, _, _ in PERSONS]
PERSON_HOST = {p: h for p, h, _ in PERSONS}
PERSON_T0 = {p: t for p, _, t in PERSONS}
PERSON_IP = {p: HOST_IP[h] for p, h, _ in PERSONS}
FIN = ["g.sosa", "v.acosta", "l.benitez", "e.medina"]
RRHH = ["p.herrera", "j.navarro"]

# Piso de máquinas: WKSTN-01..14 de gen_kerberos_noise -> hosts reales
# (el generador usa nombres e IPs sintéticos, hallazgo H-1).
FLOOR_HOSTS = ["REC-PC-01", "REC-PC-02", "REC-PC-03", "FIN-PC-02",
               "FIN-PC-05", "FIN-PC-07", "FIN-PC-09", "FIN-PC-12",
               "RRHH-PC-01", "RRHH-PC-04", "IT-PC-01", "IT-PC-02",
               "IT-PC-03", "IT-PC-04"]

# ── La cadena ─────────────────────────────────────────────────────────
VICTIM = "m.quiroga"


def _chain_evt(n, hms, service, etype, status, step):
    return {"id": f"evt-{n:04d}", "ts": f"{CASE_DAY}T{hms}Z",
            "type": "kerberos_service_ticket", "host": DC,
            "requester": f"{VICTIM}@{REALM}", "service_account": service,
            "src.ip": PERSON_IP[VICTIM], "ticket_encryption_type": etype,
            "status": status, "attck": ["T1558.003"], "chain_step": step}


CHAIN = [
    # artefacto de /tgtdeleg (ticket al DC) — no puntúa (U-3)
    _chain_evt(1, "13:41:07", "SRV-02$", AES, OK, 1),
    # ticket RC4 emitido: downgrade (línea base de la cuenta = AES)
    _chain_evt(2, "13:41:08", "svc_sql", RC4, OK, 2),
    # pedidos solo-RC4 rechazados: cuentas solo-AES; ServiceName = SPN (U-1)
    _chain_evt(3, "13:41:08", "BackupSvc/srv-03.acme.local", FAIL_ETYPE, ETYPE_NOTSUPP, 2),
    _chain_evt(4, "13:41:09", "DeploySvc/srv-03.acme.local", FAIL_ETYPE, ETYPE_NOTSUPP, 2),
]
CHAIN_SECONDS = {e["ts"] for e in CHAIN}
GAP = ("12:20:00", "14:05:00")   # almuerzo de la persona comprometida

# Horarios fijos del día del caso
CASE_FIXED_FILESERVER = ["09:40:12", "10:52:31", "11:48:05", "14:06:27", "17:05:50"]
CASE_FIXED_PRINT = ["11:05:33", "16:22:48"]
CASE_DEPLOY = [("d.romero", "10:31:12"), ("d.romero", "15:08:40"),
               ("d.romero", "17:12:05"), ("r.vidal", "11:47:26")]
CASE_AUDIT = "10:14:05"
BACKUP_TIMES = ["01:00:12", "01:04:37", "01:09:51", "01:15:03"]
SERVICE_TGT = [("svc_backup", "00:58:40"), ("svc_reports$", "03:20:02"),
               ("svc_print", "05:30:15"), ("svc_erp", "06:01:44"),
               ("svc_deploy", "06:02:10")]
# svc_sql renueva su TGT cada 10 h desde su servidor (serie anclada en
# el día del caso; el corpus benigno usa la misma serie hacia atrás).
SQL_TGT_ANCHOR = datetime(2026, 10, 27, 4, 12, 7, tzinfo=timezone.utc)
SQL_TGT_CASE = ["04:12:07", "14:12:09"]
SRV03_TGT = ["02:00:31", "12:00:29"]
# Revisión de cifrado de IT: (cuenta, cifrado que recibe, segundos desde el inicio)
AUDIT_ACCOUNTS = [("svc_sql", AES, 0), ("svc_backup", AES, 8),
                  ("svc_deploy", AES, 17), ("svc_print", RC4, 25),
                  ("svc_erp", AES, 34), ("svc_reports$", AES, 42)]
SQL_USERS = [("g.sosa", 6), ("v.acosta", 6), ("l.benitez", 5), ("e.medina", 5)]
KRBTGT_RENEWERS = ["g.sosa", "l.benitez", "p.herrera", "n.ferreyra", "d.romero", "s.lucero"]


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def at(day, hms):
    return datetime.fromisoformat(f"{day}T{hms}+00:00")


def upn(person):
    return f"{person}@{REALM}"


def tgs(dt, requester, service, ip, etype=AES, status=OK):
    return {"ts": iso(dt), "type": "kerberos_service_ticket", "host": DC,
            "requester": requester, "service_account": service, "src.ip": ip,
            "ticket_encryption_type": etype, "status": status, "noise": True}


def tgt(dt, account, ip):
    return {"ts": iso(dt), "type": "kerberos_tgt_request", "host": DC,
            "requester": account, "src.ip": ip,
            "ticket_encryption_type": AES, "status": OK, "noise": True}


def roastable(service):
    return not service.endswith("$") and service != "krbtgt"


class Day:
    """Un día de log del DC con las reglas de sorteo del caso."""

    def __init__(self, rng, day, case):
        self.rng, self.day, self.case = rng, day, case
        self.events = []
        self.minute_services = {}   # (requester, ip, minuto) -> {roasteables}

    def _rules_ok(self, e):
        if not self.case:
            return True
        if e["ts"] in CHAIN_SECONDS:
            return False
        victim = (e["requester"].split("@")[0] == VICTIM
                  or e["src.ip"] == PERSON_IP[VICTIM])
        return not (victim and GAP[0] <= e["ts"][11:19] <= GAP[1])

    def _burst_ok(self, e):
        # Ninguna cuenta junta 3 cuentas roasteables distintas en un mismo
        # minuto salvo lo que se arma a propósito (paso 1 de la
        # investigación tiene que dar un resultado exacto).
        if e["type"] != "kerberos_service_ticket" or not roastable(e["service_account"]):
            return True
        seen = self.minute_services.get((e["requester"], e["src.ip"], e["ts"][:16]), set())
        return e["service_account"] in seen or len(seen) < 2

    def add(self, e, check_burst=True):
        if not self._rules_ok(e) or (check_burst and not self._burst_ok(e)):
            return False
        self.events.append(e)
        if e["type"] == "kerberos_service_ticket" and roastable(e["service_account"]):
            key = (e["requester"], e["src.ip"], e["ts"][:16])
            self.minute_services.setdefault(key, set()).add(e["service_account"])
        return True

    def fixed(self, e):
        if not self.add(e, check_burst=False):
            raise AssertionError(f"un evento fijo choca con las reglas: {e['ts']}")

    def drawn(self, make, start, end):
        """Sortea un instante en [start, end) (HH:MM:SS) hasta que el
        evento respete las reglas — re-sorteo, nunca descarte."""
        t0 = at(self.day, start)
        span = int((at(self.day, end) - t0).total_seconds()) if end != "24:00:00" \
            else int((at(self.day, "00:00:00") + timedelta(days=1) - t0).total_seconds())
        for _ in range(1000):
            if self.add(make(t0 + timedelta(seconds=self.rng.randint(0, span - 1)))):
                return
        raise RuntimeError("no se pudo ubicar un evento sorteado")


def build_day(rng, day, *, case=False, weekend=False, audit_start=None):
    """Un día del log de Seguridad de SRV-02, SIN la cadena.

    case: reglas del día del caso (segundos de la cadena exclusivos,
      almuerzo de la persona comprometida) y sus horarios fijos.
    weekend: solo máquinas y servicios, sin personas.
    audit_start: "HH:MM:SS" de la revisión de cifrado de IT, o None.
    """
    d = Day(rng, day, case)

    def jit(s):
        return timedelta(0) if case else timedelta(seconds=rng.randint(-s, s))

    # P9 backup nocturno: SRV-03$ pide svc_backup
    for hms in BACKUP_TIMES:
        d.fixed(tgs(at(day, hms) + jit(20), f"SRV-03$@{REALM}", "svc_backup", SRV03_IP))
    # P10 TGT de las cuentas de servicio, desde su servidor
    for account, hms in SERVICE_TGT:
        d.fixed(tgt(at(day, hms) + jit(60), account, SRV03_IP))
    if case:
        for hms in SQL_TGT_CASE:
            d.fixed(tgt(at(day, hms), "svc_sql", SRV03_IP))
    else:
        start = at(day, "00:00:00")
        end = start + timedelta(days=1)
        t = SQL_TGT_ANCHOR
        while t >= start:
            t -= timedelta(hours=10)
        while t < end:
            if t >= start:
                d.fixed(tgt(t + timedelta(seconds=rng.randint(0, 4)), "svc_sql", SRV03_IP))
            t += timedelta(hours=10)
    # P11 TGT del file server
    for hms in SRV03_TGT:
        d.fixed(tgt(at(day, hms) + jit(30), "SRV-03$", SRV03_IP))

    # P0 piso de máquinas: gen_kerberos_noise post-procesado a hosts reales
    floor = gen_kerberos_noise(rng, [DC], [], [], day)
    if weekend:
        floor = floor[: len(floor) // 2]
    for e in floor:
        host = FLOOR_HOSTS[int(e["requester"].split("-")[1][:2]) - 1]
        svc = "krbtgt" if e["service_account"] == "krbtgt" else f"{host}$"
        ev = tgs(datetime.fromisoformat(e["ts"].replace("Z", "+00:00")),
                 f"{host}$@{REALM}", svc, HOST_IP[host],
                 e["ticket_encryption_type"], e["status"])
        if not d.add(ev):
            d.drawn(lambda dt, h=host, s=svc: tgs(dt, f"{h}$@{REALM}", s, HOST_IP[h]),
                    "00:00:00", "24:00:00")

    if weekend:
        return d.events

    # P11 TGT de las estaciones al arrancar
    for host in FLOOR_HOSTS:
        d.drawn(lambda dt, h=host: tgt(dt, f"{h}$", HOST_IP[h]), "07:00:00", "07:45:00")

    # P1 logon matinal: 4768 + 3 TGS de cuentas de máquina en 1-2 s
    for person in PEOPLE:
        if case:
            t0 = at(day, PERSON_T0[person])
        else:
            t0 = at(day, "07:40:00") + timedelta(seconds=rng.randint(0, 90 * 60))
        ip = PERSON_IP[person]
        d.fixed(tgt(t0, person, ip))
        d.fixed(tgs(t0 + timedelta(seconds=1), upn(person), f"{PERSON_HOST[person]}$", ip))
        d.fixed(tgs(t0 + timedelta(seconds=1), upn(person), "SRV-02$", ip))
        d.fixed(tgs(t0 + timedelta(seconds=2), upn(person), "SRV-03$", ip))

    # P12 revisión de cifrado de IT
    if audit_start:
        t0 = at(day, audit_start)
        for account, etype, offset in AUDIT_ACCOUNTS:
            d.fixed(tgs(t0 + timedelta(seconds=offset), upn("n.ferreyra"), account,
                        PERSON_IP["n.ferreyra"], etype))

    # P7b cliente legacy del ERP: solo-RC4 contra una cuenta solo-AES -> 0xE
    for k in range(18):
        t = at(day, "09:00:00") + timedelta(minutes=30 * k, seconds=rng.randint(5, 40))
        d.fixed(tgs(t, upn("l.benitez"), "HTTP/erp.acme.local", PERSON_IP["l.benitez"],
                    FAIL_ETYPE, ETYPE_NOTSUPP))

    # Fijos del día del caso
    if case:
        for hms in CASE_FIXED_FILESERVER:
            d.fixed(tgs(at(day, hms), upn(VICTIM), "SRV-03$", PERSON_IP[VICTIM]))
        for hms in CASE_FIXED_PRINT:
            d.fixed(tgs(at(day, hms), upn(VICTIM), "svc_print", PERSON_IP[VICTIM], RC4))
        for person, hms in CASE_DEPLOY:
            d.fixed(tgs(at(day, hms), upn(person), "svc_deploy", PERSON_IP[person]))

    def person_tgs(person, service, etype=AES):
        return lambda dt: tgs(dt, upn(person), service, PERSON_IP[person], etype)

    # P2 acceso al file server
    for person in PEOPLE:
        if case and person == VICTIM:
            continue
        for _ in range(5):
            d.drawn(person_tgs(person, "SRV-03$"), "09:00:00", "18:00:00")
    # P3 renovación (krbtgt)
    for person in KRBTGT_RENEWERS:
        d.drawn(person_tgs(person, "krbtgt"), "12:00:00", "18:00:00")
    # P4 impresión: svc_print siempre RC4 (excepción legacy)
    for person in PEOPLE:
        if case and person == VICTIM:
            continue
        for _ in range(2):
            d.drawn(person_tgs(person, "svc_print", RC4), "09:00:00", "18:00:00")
    # P5 SQL del ERP
    for person, n in SQL_USERS:
        for _ in range(n):
            d.drawn(person_tgs(person, "svc_sql"), "09:00:00", "18:00:00")
    # P6 reportes (gMSA)
    for person in FIN + FIN + RRHH:
        d.drawn(person_tgs(person, "svc_reports$"), "09:00:00", "18:00:00")
    # P7a ERP normal
    for person in ("g.sosa", "v.acosta", "e.medina"):
        for _ in range(2):
            d.drawn(person_tgs(person, "svc_erp"), "09:00:00", "18:00:00")
    # P8 deploy (días que no son el del caso: mismo volumen, al azar)
    if not case:
        for person, _ in CASE_DEPLOY:
            d.drawn(person_tgs(person, "svc_deploy"), "09:00:00", "18:00:00")

    return d.events


def _sort_key(e):
    return (e["ts"], e["type"], e["requester"], e.get("service_account", ""))


def write_yaml(path, header, events):
    with open(path, "w", encoding="utf-8") as f:
        f.write(header)
        yaml.safe_dump(events, f, sort_keys=False, allow_unicode=True,
                       default_flow_style=False, width=1000)


def main():
    rng = random.Random(SEED)
    noise = sorted(build_day(rng, CASE_DAY, case=True, audit_start=CASE_AUDIT),
                   key=_sort_key)
    noise = [{"id": f"evt-noise-krb-{n:04d}", **e} for n, e in enumerate(noise, start=1)]

    violations = lint_noise(noise) + lint_events(noise, CHAIN)
    if violations:
        print("Lint de realismo:")
        for v in violations:
            print(f"  · {v}")
        sys.exit(1)

    write_yaml(HERE / "events.yaml",
               "# SC-003 — cadena real. 🔒 Lo lee el motor, no el orquestador.\n"
               "# Generado por generate.py. No editar a mano.\n\n", CHAIN)
    write_yaml(HERE / "noise.yaml",
               "# SC-003 — ruido del DC (con señuelos). 🔒 Lo lee el motor, no el\n"
               "# orquestador. Generado por generate.py (semilla fija). No editar a mano.\n\n",
               noise)
    print(f"  {len(CHAIN)} eventos de cadena, {len(noise)} de ruido — lint limpio")


if __name__ == "__main__":
    main()
