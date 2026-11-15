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

LOS TRES FILTROS (muro en engine/test_urlhaus.py)
─────────────────────────────────────────────────
El feed es de terceros y el snapshot se sirve por HTTP dentro de la
consola, así que nada del caso activo puede entrar:
  1) todo valor que ya está en iocs.yaml se descarta (los 3 IOCs del
     caso viven ahí, y además evita duplicar la lista curada);
  2) todo valor que aparece en un archivo de scenarios/ se descarta
     (IP/host de un dataset de caso -> sin pivote no diseñado);
  3) todo texto con un token de caso se descarta (value, tags,
     signature, reference).
Y la Auth-Key: solo en la env var URLHAUS_AUTH_KEY, solo en el header
de la petición -- nunca se imprime, nunca se escribe en el snapshot.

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


def _clean(text):
    """None si el texto trae un token de caso -- no entra al snapshot."""
    if not isinstance(text, str):
        return None
    low = text.lower()
    if any(tok in low for tok in CASE_TOKENS):
        return None
    return text


def build_snapshot(urls_data, payloads_data, fetched_at=None,
                   limit=DEFAULT_LIMIT, forbidden_texts=None):
    """
    Puro: dos respuestas de la API -> dict {meta, indicators}. Sin red,
    sin escritura (los tests lo llaman con fixtures). Ver docstring del
    módulo para el porqué de cada filtro.
    """
    if fetched_at is None:
        fetched_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    if forbidden_texts is None:
        forbidden_texts = scenario_texts()

    curated = {threat_intel.normalize(i["value"])
               for i in threat_intel.load_iocs()}

    def blocked(value):
        norm = threat_intel.normalize(value)
        if not norm or norm in curated:
            return True
        if any(norm in text for text in forbidden_texts):
            return True
        return _clean(value) is None

    indicators = []
    seen = set()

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

    for row in (payloads_data or {}).get("payloads") or []:
        if len(indicators) >= limit:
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

    return {
        "meta": {
            "feed": "urlhaus",
            "provider": "abuse.ch",
            "fetched_at": fetched_at,
            "endpoints": list(ENDPOINTS),
            "count": len(indicators),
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


def ingest(auth_key=None, opener=None, out_file=None, limit=DEFAULT_LIMIT):
    """
    2 GET a la API de urlhaus -> snapshot en disco. Devuelve un resumen
    {indicators, urls, payloads, file} y lo imprime SIN la clave.

    `opener` es inyectable para los tests (la suite no toca la red).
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
        with open_fn(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        status = data.get("query_status") if isinstance(data, dict) else None
        if status != "ok":
            raise IngestError(f"urlhaus respondió {path}: {status!r}")
        return data

    urls_data = fetch(ENDPOINTS[0])
    payloads_data = fetch(ENDPOINTS[1])
    built = build_snapshot(urls_data, payloads_data, limit=limit)

    target = Path(out_file) if out_file else threat_intel.SNAPSHOT_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_render(built), encoding="utf-8")

    summary = {
        "indicators": len(built["indicators"]),
        "urls": len(urls_data.get("urls") or []),
        "payloads": len(payloads_data.get("payloads") or []),
        "file": str(target),
    }
    # Nunca la clave: solo conteos y destino.
    print(f"urlhaus: {summary['indicators']} indicadores "
          f"({summary['urls']} urls / {summary['payloads']} payloads) "
          f"-> {target.name}")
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
