"""
Corpus benigno del DC de ACME: 7 días del log de Seguridad de SRV-02
(4768/4769), SIN ataque. K-09 del diseño de SC-003.

Contra esto se miden los falsos positivos de una regla Kerberos. Es el
mismo DC que el del caso, con la misma política de cifrado por cuenta
(la construcción de cada día sale de build_day() del generador de
SC-003), así que contiene lo que da FP en la vida real:
  · una cuenta de servicio con RC4 habilitado por una excepción legacy,
    pedida por todo el mundo todos los días
  · ráfagas de logon matinal (cuentas de máquina en 1-2 s)
  · un cliente legacy con fallos de cifrado periódicos
  · una revisión manual de cifrado de IT (un solo día)
  · fines de semana con solo máquinas y servicios

Una regla de Kerberoasting que da 0 FP contra acme-7d (endpoints, sin un
solo 4769) no dice nada: ese corpus no tiene el señuelo correcto.

    python benign-corpus/acme-dc-7d/generate.py
"""

import importlib.util
import random
from datetime import date, timedelta
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

_spec = importlib.util.spec_from_file_location(
    "sc003_generate", ROOT / "scenarios" / "SC-003-kerberoasting" / "generate.py")
sc003 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc003)

rng = random.Random(7303)
START = date(2026, 10, 20)       # martes
DAYS = 7                         # hasta el lunes 26, el día antes del caso
AUDIT = {date(2026, 10, 22): "15:32:11"}

events = []
for k in range(DAYS):
    day = START + timedelta(days=k)
    weekend = day.weekday() >= 5
    events.extend(sc003.build_day(rng, day.isoformat(), weekend=weekend,
                                  audit_start=AUDIT.get(day)))

events.sort(key=sc003._sort_key)
events = [{"id": f"bdc-{n:05d}", **e} for n, e in enumerate(events, start=1)]

problems = sc003.lint_noise(events)
if problems:
    raise SystemExit("Lint de realismo:\n  · " + "\n  · ".join(problems))

with open(HERE / "events.yaml", "w", encoding="utf-8") as f:
    f.write("""# Corpus benigno ACME DC — 7 días del log de Seguridad de SRV-02 (K-09)
#
# 🔒 Lo lee el motor, no el orquestador.
#
# Contra esto se miden los FALSOS POSITIVOS de una regla Kerberos. Una
# regla probada solo contra el ataque siempre parece perfecta.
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
    print(f"    {t:<24} {n:>5}")
