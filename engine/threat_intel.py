"""
Threat Intel: buscador de IOCs contra una lista curada de reportes reales
(SPEC-v2.5-EDR.md §5).

POR QUÉ ESTO NO CRUZA LA FRONTERA DE AISLAMIENTO
──────────────────────────────────────────────────
edr.py y logmgmt.py consultan events.yaml/noise.yaml de un caso a través
de un QueryEngine -- por eso nunca leen el YAML directo. Este módulo no
toca ese dataset en absoluto: iocs.yaml es una lista de referencia
curada, misma categoría que event-ids.yaml o atomic-tests.yaml, no que
events.yaml/answer-key.yaml. No hay QueryEngine de por medio porque no
hay nada que proteger -- son indicadores de reportes ya públicos.

POR QUÉ SIN CACHÉ
───────────────────
9 entradas curadas + el snapshot de urlhaus (≤100), releídos en cada
búsqueda -- mismo patrón que training/track.py's load_exercises(), que
tampoco cachea. Cachear acá sería una capa de estado sin beneficio
medible para archivos de este tamaño.

DOS FEEDS, UNA PRECEDENCIA (F14)
─────────────────────────────────
`lookup()` prueba PRIMERO la lista curada y después el snapshot de
urlhaus (`feed` lo declara en el resultado). Si un indicador está en
ambas, gana la curada: es la que trae su `report` verificable y su
DATA SOURCE. El snapshot solo cubre lo que la curada no tiene.

POR QUÉ NORMALIZAR CON NOTACIÓN "DEFANGED"
──────────────────────────────────────────
Un analista de threat intel copia indicadores directo de reportes, donde
vienen deliberadamente "desarmados" para que no sean clicables por
accidente: hxxp:// en vez de http://, [.] en vez de . -- es la fuente
real de CTI-001 (hxxp://91.194.11[.]64/MSI.msi). Si la búsqueda no
desofusca antes de comparar, pegar el indicador tal como aparece en el
reporte citado da "no encontrado" sobre un indicador que SÍ está en la
lista -- el peor resultado posible de esta herramienta.
"""

import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
IOCS_FILE = ROOT / "detection" / "threat-intel" / "iocs.yaml"
# F14: segundo feed, al lado de la lista curada. Lo escribe la ingesta
# manual de engine/urlhaus.py; acá solo se lee.
SNAPSHOT_FILE = ROOT / "detection" / "threat-intel" / "urlhaus-snapshot.yaml"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

VALID_TYPES = ("ip", "domain", "hash_sha256", "filename")

_IP_RE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$")
_HASH_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_FILENAME_RE = re.compile(r"\.(dll|exe)$")


def load_iocs():
    data = yaml.safe_load(IOCS_FILE.read_text(encoding="utf-8"))
    return data or []


def load_snapshot():
    """
    Indicadores del snapshot local de urlhaus (F14), o [] si todavía
    no se corrió la ingesta. Mismo molde que load_iocs: se relee en
    cada búsqueda, sin caché.
    """
    if not SNAPSHOT_FILE.is_file():
        return []
    data = yaml.safe_load(SNAPSHOT_FILE.read_text(encoding="utf-8")) or {}
    inds = data.get("indicators") if isinstance(data, dict) else None
    if not isinstance(inds, list):
        return []
    return [i for i in inds if isinstance(i, dict) and "value" in i]


def snapshot_meta():
    """meta del snapshot (feed, fecha de traída, endpoints) o {}."""
    if not SNAPSHOT_FILE.is_file():
        return {}
    data = yaml.safe_load(SNAPSHOT_FILE.read_text(encoding="utf-8")) or {}
    meta = data.get("meta") if isinstance(data, dict) else None
    return meta if isinstance(meta, dict) else {}


def normalize(value):
    """
    Limpieza antes de comparar: strip, desofuscar notación "defanged"
    (hxxp:// -> http://, [.] -> .), y pasar a minúsculas -- el único
    campo donde el case original importaría es un hash, y los hashes ya
    son hex (sin letras con significado de mayúscula/minúscula para un
    analista).
    """
    v = value.strip()
    v = re.sub(r"(?i)hxxp", "http", v)
    v = v.replace("[.]", ".").replace("(.)", ".").replace("(dot)", ".")
    return v.lower()


def detect_type(value):
    v = value.strip()
    if not v:
        return None
    if _IP_RE.match(v):
        return "ip"
    if _HASH_SHA256_RE.match(v.lower()):
        return "hash_sha256"
    if _FILENAME_RE.search(v.lower()):
        return "filename"
    if "." in v:
        return "domain"
    return None


def _candidate_values(needle):
    """
    Variantes del needle normalizado a comparar contra cada IOC curado.

    POR QUÉ MÁS DE UNA VARIANTE
    ────────────────────────────
    Un analista real pega el observable TAL COMO aparece en el reporte --
    eso suele ser una URL completa con esquema y path
    (hxxp://91.194.11[.]64/MSI.msi), o un host con puerto
    (185.220.101.44:443, el formato que netstat/Velociraptor imprimen),
    no la IP o el dominio solos que la lista curó. Comparar solo el
    needle crudo contra `value` dejaba "no encontrado" sobre un
    indicador que SÍ está en la lista -- la propia URL completa que el
    Review Focus del plan cita como ejemplo no matcheaba (hallado en la
    revisión final de este plan). `urlparse` necesita un esquema para
    separar host de path, así que un needle sin "://" se prueba también
    con uno agregado.
    """
    candidates = {needle}
    with_scheme = needle if "://" in needle else f"http://{needle}"
    host = urlparse(with_scheme).hostname
    if host:
        candidates.add(host)
    return candidates


def lookup(value):
    needle = normalize(value)
    if not needle:
        return None
    candidates = _candidate_values(needle)
    # F14: la lista CURADA tiene precedencia -- si el indicador está en
    # iocs.yaml responde ella (trae su report verificable y su DATA
    # SOURCE); el snapshot de urlhaus solo cubre lo que la curada no
    # tiene. `feed` declara de dónde salió el match.
    for ioc in load_iocs():
        if normalize(ioc["value"]) in candidates:
            return dict(ioc, feed="curated")
    for ioc in load_snapshot():
        if normalize(ioc["value"]) in candidates:
            return dict(ioc, feed="urlhaus")
    return None


def report_url(ioc):
    """
    URL pública del informe que acompaña al IOC (F13: el DATA SOURCE
    clickeable de la tarjeta). La URL NO vive en iocs.yaml -- sale del
    `source.url` del propio reporte referenciado, así no se duplica y
    el link siempre apunta a lo que el `report` dice ser.

    Los 3 IOCs del caso no traen `report` (B) → None → la tarjeta queda
    sin link: la fuente genérica no apunta a ningún lado.

    Guard de path: el `report` se resuelve contra ROOT y tiene que
    quedar DENTRO del árbol del repo -- un path relativo que escape
    (../../etc/passwd) o uno absoluto no se abre.
    """
    report = ioc.get("report") if isinstance(ioc, dict) else None
    if not report:
        return None
    path = (ROOT / report).resolve()
    try:
        path.relative_to(ROOT)
    except ValueError:
        return None
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    source = data.get("source")
    url = source.get("url") if isinstance(source, dict) else None
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        return url
    return None
