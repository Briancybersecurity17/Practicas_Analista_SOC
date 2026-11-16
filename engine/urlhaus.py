"""
urlhaus -> snapshot local (F14).

POR QUÉ UN SNAPSHOT Y NO UN FEED EN VIVO
─────────────────────────────────────────
La API de abuse.ch exige una Auth-Key y devuelve el feed reciente (3
días, hasta 1000 entradas por endpoint). Traerlo en vivo desde la
consola haría que Threat Intel dependiera de la red y de una clave
que NUNCA puede vivir en el navegador ni en el repo. El modelo es el
mismo que el resto del proyecto: datos congelados en un YAML
versionado (detection/threat-intel/urlhaus-snapshot.yaml), al lado de
la lista curada, y una ingesta manual cuando Brian quiera refrescarlo.

POR QUÉ DOS ENDPOINTS
────────────────────
`/v1/urls/recent/` aporta HOSTS (IP/dominio) y `/v1/payloads/recent/`
aporta HASHES SHA256. Entre los dos cubren los tres tipos que el
buscador ya entiende (ip, domain, hash_sha256) sin inventar tipos
nuevos.

POR QUÉ SOLO HOST Y HASH, NUNCA LA URL COMPLETA
────────────────────────────────────────────────
La URL de un host malicioso es el indicador más peligroso de guardar:
es literalmente el sitio envenenado. Del host alcanza para buscar y
para pivotear, y la referencia de urlhaus (una página de
urlhaus.abuse.ch, segura de abrir) lleva al detalle si hace falta.

LOS CUATRO FILTROS (muro en engine/test_urlhaus.py)
─────────────────────────────────────────────────
El feed es de terceros y el snapshot se sirve por HTTP dentro de la
consola, así que nada del caso activo puede entrar:
  1) todo valor que ya está en iocs.yaml se descarta (los 3 IOCs del
     caso viven ahí, y además evita duplicar la lista curada);
  2) todo valor que aparece en un archivo de scenarios/ se descarta
     (IP/host de un dataset de caso -> sin pivote no diseñado);
  3) todo texto con un token de caso se descarta (value, tags,
     signature, reference);
  4) el valor de una alerta `is_case: true` de training/ se descarta
     aunque el feed lo traiga (muro de ESCRITURA, no solo de archivo:
     el filtro 3 no cubre un valor "limpio" que sea la clave de
     corrección).
Y la Auth-Key: solo en la env var URLHAUS_AUTH_KEY, solo en el header
de la petición -- nunca se imprime, nunca se escribe en el snapshot.

POR QUÉ UN CUPO PROPIO PARA LOS HASHES (code review 2026-11-16)
───────────────────────────────────────────────────────────────
`limit` era compartido entre los dos loops: las URLs llenaban los 100
primero y el de payloads hacía break en su primera fila SIN evaluar
nada. El snapshot versionado quedó con CERO hashes pese a que el
header prometía "Solo HOST y HASH" (el fixture de 5 URLs no lo
atrapaba: ahí sí le tocaba turno a payloads). Ahora los hashes tienen
cupo propio (20% del límite) y los hosts ocupan lo que queda: los dos
endpoints aportan siempre que tengan datos.

POR QUÉ PINNEAR LO QUE UNA ALERTA USA
─────────────────────────────────────
Las 4 IPs de ALERT-26/27/29/30 salieron del feed de 3 días. Re-ingerir
reescribe el archivo completo y el pivote "Buscar en Threat Intel"
desde esas alertas empezaría a responder "No encontrado" en silencio.
`ingest` pasa el snapshot que va a pisar como `previous` y
build_snapshot conserva primero (y solo) lo cuyo valor aparece en una
alerta genérica de training/ (alert_values()); el resto se renueva.
Los valores de alertas `is_case: true` jamás se pinean.

Correr:  URLHAUS_AUTH_KEY=... python engine/urlhaus.py
"""

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib import request as urlrequest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import threat_intel  # noqa: E402
import yaml  # noqa: E402

API_BASE = "https://urlhaus-api.abuse.ch"
ENDPOINTS = ("/v1/urls/recent/", "/v1/payloads/recent/")
AUTH_ENV = "URLHAUS_AUTH_KEY"
DEFAULT_LIMIT = 100
# Divisor del cupo de hashes: con límite 100, 20 hashes máximo y el
# resto hosts. Ver "POR QUÉ UN CUPO PROPIO" en el docstring.
HASH_DIVISOR = 5

# Copia INDEPENDIENTE de los tokens de caso (ver engine/test_urlhaus.py:
# el muro no importa esta lista, porque si quedara vacía por un bug el
# muro pasaría solo).
CASE_TOKENS = ("sc-00", "scenarios/", "macro", "cadena", "generate",
               "factura", "wsupdate", "winword")

_SOURCE = "URLhaus (abuse.ch) — snapshot local del feed reciente"
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")

# Caché de scenarios/: se lee una vez por proceso (la ingesta es un
# proceso corto; los tests llaman build_snapshot más de una vez).
_scenario_texts = None


class IngestError(RuntimeError):
    """La ingesta no pudo completarse (sin key, red caída, feed raro)."""


def scenario_texts():
    """Textos de scenarios/ -- el filtro anti-pivote, leídos una vez."""
    global _scenario_texts
    if _scenario_texts is None:
        texts = []
        for path in (ROOT / "scenarios").rglob("*"):
            if not path.is_file() or path.stat().st_size >= 5_000_000:
                continue
            try:
                texts.append(path.read_text(encoding="utf-8",
                                            errors="ignore"))
            except OSError:
                continue
        _scenario_texts = texts
    return _scenario_texts


def alert_values(only_case=False):
    """
    Valores de alertas de training/ para los filtros de la ingesta.

    only_case=False (default): alertas GENÉRICAS -> las anclas del
    pinning (lo que una re-ingesta no puede borrar). only_case=True:
    alertas `is_case: true` -> prohibidos en el snapshot aunque el
    feed los traiga (filtro 4 del módulo; complementa los tokens de
    caso para un valor "limpio" que sea la clave de corrección).

    Un YAML chico leído por llamada (una vez por ingesta): sin caché
    que stallear. Si el archivo no se puede leer (o no está en UTF-8),
    devuelve vacío -- un training/ roto no puede tumbar la ingesta.
    ValueError cubre UnicodeDecodeError (subclase): main() solo
    captura IngestError, un traceback crudo no es accionable.
    """
    try:
        data = yaml.safe_load(
            (ROOT / "training" / "monitoring-alerts.yaml").read_text(
                encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return set()
    out = set()
    for alert in (data or {}).get("alerts") or []:
        if not isinstance(alert, dict):
            continue
        if bool(alert.get("is_case")) != only_case:
            continue
        for value in alert.values():
            if isinstance(value, str) and value.strip():
                out.add(threat_intel.normalize(value))
    return out


def _clean(text):
    """None si el texto trae un token de caso -- no entra al snapshot."""
    if not isinstance(text, str):
        return None
    low = text.lower()
    if any(tok in low for tok in CASE_TOKENS):
        return None
    return text


def build_snapshot(urls_data, payloads_data, fetched_at=None,
                   limit=DEFAULT_LIMIT, forbidden_texts=None,
                   previous=None):
    """
    Puro: dos respuestas de la API -> dict {meta, indicators}. Sin red,
    sin escritura (los tests lo llaman con fixtures). Ver docstring del
    módulo: los cuatro filtros, el cupo propio de hashes y el pinning
    (`previous` es el snapshot que se reemplaza -- de ahí salen las
    anclas que sobreviven a la re-ingesta).
    """
    if fetched_at is None:
        fetched_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    if forbidden_texts is None:
        forbidden_texts = scenario_texts()

    curated = {threat_intel.normalize(i["value"])
               for i in threat_intel.load_iocs()}
    # Filtro 4 (siempre activo, aunque forbidden_texts venga vacío):
    # valores de alertas is_case: true, prohibidos en el snapshot.
    case_block = alert_values(only_case=True)

    def blocked(value):
        norm = threat_intel.normalize(value)
        if not norm or norm in curated:
            return True
        if norm in case_block:
            return True
        if any(norm in text for text in forbidden_texts):
            return True
        return _clean(value) is None

    indicators = []
    seen = set()

    # 1) PINNING: primero las anclas -- lo que una alerta genérica de
    # training/ referencia y ya estaba en el snapshot anterior. Sin
    # esto, re-ingerir borra las IPs con las que ALERT-26/27/29/30
    # pivotean (ver "POR QUÉ PINNEAR" en el docstring del módulo).
    if isinstance(previous, dict) and limit > 0:
        anchors = alert_values()
        for ind in previous.get("indicators") or []:
            if len(indicators) >= limit:
                break
            if not isinstance(ind, dict):
                continue
            value = ind.get("value")
            if not isinstance(value, str):
                continue
            norm = threat_intel.normalize(value)
            if not norm or norm not in anchors:
                continue
            # Las mismas paredes que al escribir: lo curado, los
            # datasets de caso, los tokens y las alertas case mandan
            # sobre cualquier ancla.
            if blocked(value):
                continue
            itype = threat_intel.detect_type(value)
            if itype not in ("ip", "domain", "hash_sha256"):
                continue
            if norm in seen:
                continue
            entry = dict(ind)
            entry["value"] = value.strip()
            entry["type"] = itype
            entry.setdefault("source", _SOURCE)
            seen.add(norm)
            indicators.append(entry)

    n_pinned = len(indicators)

    # 2) HASHES con cupo propio (20% del límite): las URLs no se lo
    # pueden comer. Van antes que los hosts para saber el hueco real.
    hash_quota = min(max(1, limit // HASH_DIVISOR), limit - n_pinned)
    for row in (payloads_data or {}).get("payloads") or []:
        if len(indicators) >= n_pinned + hash_quota:
            break
        sha = row.get("sha256_hash")
        if not isinstance(sha, str) or not _HASH_RE.match(sha.lower()):
            continue
        if blocked(sha):
            continue
        norm = threat_intel.normalize(sha)
        if norm in seen:
            continue
        entry = {"value": sha.lower(), "type": "hash_sha256",
                 "source": _SOURCE}
        sig = row.get("signature")
        if _clean(sig):
            entry["signature"] = sig
        ref = row.get("urlhaus_link")
        if _clean(ref):
            entry["reference"] = ref
        added = row.get("firstseen")
        if _clean(added):
            entry["first_seen"] = added
        seen.add(norm)
        indicators.append(entry)

    # 3) HOSTS con el hueco que dejaron anclas + hashes.
    for row in (urls_data or {}).get("urls") or []:
        if len(indicators) >= limit:
            break
        host = row.get("host")
        if not isinstance(host, str) or not host.strip():
            continue
        itype = threat_intel.detect_type(host)
        if itype not in ("ip", "domain") or blocked(host):
            continue
        norm = threat_intel.normalize(host)
        if norm in seen:
            continue
        entry = {"value": host.strip(), "type": itype, "source": _SOURCE}
        tags = [t for t in (row.get("tags") or []) if _clean(t)]
        if tags:
            entry["tags"] = tags
        ref = row.get("urlhaus_reference")
        if _clean(ref):
            entry["reference"] = ref
        status = row.get("url_status")
        if _clean(status):
            entry["status"] = status
        added = row.get("date_added")
        if _clean(added):
            entry["first_seen"] = added
        seen.add(norm)
        indicators.append(entry)

    return {
        "meta": {
            "feed": "urlhaus",
            "provider": "abuse.ch",
            "fetched_at": fetched_at,
            "endpoints": list(ENDPOINTS),
            "count": len(indicators),
            "pinned": n_pinned,
        },
        "indicators": indicators,
    }


def _render(built):
    """Header documentado + YAML. El header NO puede traer tokens de
    caso: el muro de test_urlhaus.py barre el archivo completo."""
    header = (
        "# Snapshot local de urlhaus (F14) -- lo genera engine/urlhaus.py\n"
        "# contra la API publica de abuse.ch (2 GET: /v1/urls/recent/ +\n"
        "# /v1/payloads/recent/, header Auth-Key). La Auth-Key NUNCA vive\n"
        "# en este archivo ni en el repo: solo en la env var\n"
        "# URLHAUS_AUTH_KEY al momento de ingerir.\n"
        "#\n"
        "# Solo HOST y HASH del feed reciente, nunca la URL maliciosa\n"
        "# completa: la unica URL del archivo es la referencia de urlhaus\n"
        "# (pagina segura de abrir). La lista curada (iocs.yaml) tiene\n"
        "# precedencia en threat_intel.lookup.\n"
        "# Los indicadores que una alerta de training/ referencia se\n"
        "# conservan entre ingestas (pinning) -- ver engine/urlhaus.py.\n"
        "#\n"
        "# Muro en engine/test_urlhaus.py: ningun token de caso en el\n"
        "# archivo, ningun valor de iocs.yaml duplicado y ningun indicador\n"
        "# que viva en un dataset de caso.\n"
        "\n"
    )
    body = yaml.safe_dump(built, allow_unicode=True, sort_keys=False,
                          default_flow_style=False, width=100)
    return header + body


def _default_opener(req, timeout=30):
    return urlrequest.urlopen(req, timeout=timeout)


def _load_previous(target):
    """
    Snapshot que va a ser reemplazado: de ahí salen las anclas del
    pinning. Ausente o corrupto -> {} (se ingesta como fresco, sin
    anclas): un YAML roto viejo no puede frenar una re-ingesta.
    ValueError cubre UnicodeDecodeError (subclase): un archivo en otra
    codificación no puede tumbar ingest con un traceback crudo.
    """
    try:
        data = yaml.safe_load(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


def ingest(auth_key=None, opener=None, out_file=None, limit=DEFAULT_LIMIT):
    """
    2 GET a la API de urlhaus -> snapshot en disco. Devuelve un resumen
    {indicators, urls, payloads, pinned, file} y lo imprime SIN la
    clave.

    `opener` es inyectable para los tests (la suite no toca la red).
    Todo lo que pueda fallar de la red o del feed sale como
    IngestError -- red caída (URLError), respuesta que no es JSON (una
    página HTML de error) y un feed sin ningún indicador: main() lo
    imprime limpio y el snapshot existente queda como estaba.
    """
    key = auth_key if auth_key is not None else os.environ.get(AUTH_ENV, "")
    if not (key or "").strip():
        raise IngestError(
            f"Falta la Auth-Key de urlhaus: exportá {AUTH_ENV} antes de "
            "ingerir (nunca se guarda en el repo).")

    open_fn = opener or _default_opener

    def fetch(path):
        req = urlrequest.Request(API_BASE + path,
                                 headers={"Auth-Key": key.strip()})
        try:
            with open_fn(req, timeout=30) as resp:
                raw = resp.read()
        except OSError as e:
            # URLError (red caída, DNS, timeout) es subclase de OSError.
            raise IngestError(
                f"No se pudo contactar a urlhaus ({path}): {e}") from e
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            # abuse.ch a veces devuelve una página HTML de error.
            raise IngestError(
                f"urlhaus devolvió algo que no es JSON ({path}).") from e
        status = data.get("query_status") if isinstance(data, dict) else None
        if status != "ok":
            raise IngestError(f"urlhaus respondió {path}: {status!r}")
        return data

    urls_data = fetch(ENDPOINTS[0])
    payloads_data = fetch(ENDPOINTS[1])

    target = Path(out_file) if out_file else threat_intel.SNAPSHOT_FILE
    # Pinning: las anclas salen del archivo que vamos a pisar.
    built = build_snapshot(urls_data, payloads_data, limit=limit,
                           previous=_load_previous(target))
    # Guard por indicadores FRESCOS, no por total: un feed sin filas
    # PERO con anclas pineadas devolvería un resultado no vacío (solo
    # las 4 anclas) y pisaría el snapshot bueno por el hueco real.
    fresh = built["meta"]["count"] - built["meta"]["pinned"]
    if fresh <= 0:
        raise IngestError(
            "La ingesta no trajo indicadores nuevos (¿feed caído o todo "
            "filtrado?); no se pisa el snapshot existente.")

    target.parent.mkdir(parents=True, exist_ok=True)
    # Escritura atómica: un Ctrl+C a mitad de write_text dejaba el YAML
    # a medio escribir = snapshot corrupto para el browse.
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(_render(built), encoding="utf-8")
    os.replace(tmp, target)

    summary = {
        "indicators": len(built["indicators"]),
        "urls": len(urls_data.get("urls") or []),
        "payloads": len(payloads_data.get("payloads") or []),
        "pinned": built["meta"]["pinned"],
        "file": str(target),
    }
    # Nunca la clave: solo conteos y destino.
    print(f"urlhaus: {summary['indicators']} indicadores "
          f"({summary['urls']} urls / {summary['payloads']} payloads, "
          f"{summary['pinned']} pineados) -> {target.name}")
    return summary


def main():
    try:
        ingest()
    except IngestError as e:
        print(f"  [ERROR] {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
