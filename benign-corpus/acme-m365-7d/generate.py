"""
Corpus benigno acme-m365-7d: 7 días de Entra ID + Exchange Online de ACME,
SIN ataque (semana anterior a SC-004). Contra esto se miden los falsos
positivos de una regla del caso (SPEC §10.2).

    python benign-corpus/acme-m365-7d/generate.py

FRONTERA DE AISLAMIENTO: el corpus se diseña a propósito con señuelos
parecidos al ataque real — razonar sobre ellos revela la clave. El
orquestador no lo abre (CLAUDE.md).

Reusa la normalización de sign-ins/buzón del generador de SC-004 (misma
población, mismas IPs y user-agents por persona, mismo horario), para que
una regla mida contra la MISMA organización. Solo tipos cloud: la regla
de referencia del caso es de auditoría de buzón.

Señuelos (R-29, R-30): reglas de bandeja legítimas creadas desde OWA
(New-InboxRule/Set-InboxRule) y desde Outlook de escritorio
(UpdateInboxRules); reenvío externo cubierto por la política del entorno;
reglas que mueven a "Archivo" sin marcar como leído y reglas que marcan
como leído hacia otras carpetas; viaje al exterior con riesgo bajo; VPN;
sesiones que cambian de IP.
"""

import hashlib
import importlib.util
import random
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

_spec = importlib.util.spec_from_file_location(
    "sc004_generate", ROOT / "scenarios" / "SC-004-aitm-bec" / "generate.py")
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)

DAYS = [f"2026-11-0{d}" for d in range(2, 9)]   # lun 2 .. dom 8
WEEKEND = {"2026-11-07", "2026-11-08"}
SEED = 7004

TRIP_IP = "203.0.113.90"                         # hotel en Santiago (s.lucero)
G.ASN_BY_IP[TRIP_IP] = ("CL", "7418")


def trip_hook(rng, sid, ip, kind):
    return TRIP_IP, "mobile"


def main():
    rng = random.Random(SEED)
    overrides = {("s.lucero", "2026-11-04"): trip_hook,
                 ("s.lucero", "2026-11-05"): trip_hook}
    signins, sessions = G.build_sessions(rng, G.PEOPLE, DAYS, overrides)

    # Fin de semana: casi nadie trabaja.
    dropped = {s["session"] for s in sessions
               if s["day"] in WEEKEND and G.h(s["session"] + "|wk", 100) >= 15}
    signins = [e for e in signins if e["session_id"] not in dropped]
    sessions = [s for s in sessions if s["session"] not in dropped]
    mailbox = G.build_mailbox(rng, G.PEOPLE, DAYS, sessions)

    first_trip = sorted((e for e in signins if e["ip_address"] == TRIP_IP
                         and e["type"] == "cloud_signin"), key=lambda e: e["ts"])
    if first_trip:
        first_trip[0]["risk_event_types_v2"] = '["unfamiliarFeatures"]'
        first_trip[0]["risk_level_during_signin"] = "low"

    def rule(user, day, op, params, name):
        cands = [s for s in sessions if s["user"] == user and s["day"] == day
                 and s["kind"] != "mobile"] or [s for s in sessions if s["user"] == user]
        s = sorted(cands, key=lambda x: x["start"])[0]
        client = G.OWA if op in ("New-InboxRule", "Set-InboxRule") else G.OUTLOOK_DESKTOP
        t = s["start"] + timedelta(minutes=rng.randint(3, 25))
        mailbox.append(G.mailbox_event(
            rng, user, op, s, t, params=params,
            object_id=f"{user}@{G.SUFFIX}\\{name}", client=client, aggregated_drop=False))

    rule("e.medina", "2026-11-03", "New-InboxRule",
         ["Reenvío estudio contable", "comprobantes", "contabilidad@estudioruiz.example", "True"],
         "Reenvío estudio contable")
    rule("j.navarro", "2026-11-03", "New-InboxRule",
         ["Postulaciones", "CV", "Postulaciones", "True"], "Postulaciones")
    rule("g.sosa", "2026-11-04", "UpdateInboxRules",
         ["Bancos", "bna.com.ar", "Bancos", "True"], "Bancos")
    rule("r.vidal", "2026-11-04", "New-InboxRule",
         ["Notificaciones Azure", "azure-noreply@microsoft.com", "Notificaciones", "True", "True"],
         "Notificaciones Azure")
    rule("l.benitez", "2026-11-05", "Set-InboxRule",
         ["Archivo facturas pagadas", "pagada", "Archivo"], "Archivo facturas pagadas")
    rule("m.quiroga", "2026-11-05", "UpdateInboxRules",
         ["Correspondencia", "cadeteria", "Correspondencia"], "Correspondencia")
    rule("n.ferreyra", "2026-11-06", "Set-InboxRule",
         ["Alertas de monitoreo", "monitoreo@acme.example", "Alertas", "True"],
         "Alertas de monitoreo")
    rule("p.herrera", "2026-11-06", "UpdateInboxRules",
         ["Boletines", "newsletter", "Boletines"], "Boletines")

    # Dos sesiones que cambian de IP sin ataque (oficina -> celular).
    for user, day in [("v.acosta", "2026-11-03"), ("c.ibarra", "2026-11-05")]:
        s = sorted((x for x in sessions if x["user"] == user and x["day"] == day
                    and x["kind"] != "mobile"), key=lambda x: x["start"])
        if not s:
            continue
        s = s[0]
        mip = G.mobile_ip(user)
        G.ASN_BY_IP.setdefault(mip, ("AR", G.MOBILE_ASN))
        t = s["end"]
        for i in range(2):
            t += timedelta(minutes=rng.randint(15, 40))
            ev = {"id": None, "ts": G.ts_fmt(t), "type": "cloud_signin_noninteractive"}
            ev.update(G.signin_fields(
                upn=f"{user}@{G.SUFFIX}", ip=mip, ua=G.mobile_ua(user),
                app="Office 365 Exchange Online", client="Mobile Apps and Desktop clients",
                session=s["session"], interactive=False,
                key=f"corpus-move-{user}-{i}"))
            signins.append(ev)

    # d.romero de guardia desde su casa, otra vez (riesgo bajo).
    day = "2026-11-07"
    sid = "sess-" + hashlib.sha256(b"d.romero-home-corpus").hexdigest()[:12]
    t = G.ts_parse(f"{day}T02:15:40Z")
    for i in range(2):
        interactive = i == 0
        ev = {"id": None, "ts": G.ts_fmt(t),
              "type": "cloud_signin" if interactive else "cloud_signin_noninteractive"}
        ev.update(G.signin_fields(
            upn=f"d.romero@{G.SUFFIX}", ip=G.HOME_IP, ua=G.UA_FIREFOX,
            app="OfficeHome" if interactive else "Office 365 Exchange Online",
            client="Browser", session=sid, interactive=interactive, key=f"corpus-dromero-{i}",
            risk='["unfamiliarFeatures"]' if interactive else "[]",
            risk_level="low" if interactive else "none"))
        signins.append(ev)
        t += timedelta(minutes=14)

    events = [e for e in signins + mailbox if e["ts"][:10] in DAYS]
    for e in events:
        e["noise"] = True
    events = G.finalize(events, "bm365-")
    G.dump(HERE / "events.yaml", events,
           "# acme-m365-7d — corpus benigno (7 días, sin ataque). SELLADO: solo motor.\n"
           "# Generado por generate.py — no editar a mano.\n")
    print(f"corpus: {len(events)} eventos")


if __name__ == "__main__":
    main()
