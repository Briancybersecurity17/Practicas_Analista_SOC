"""
Cliente HTTP mínimo hacia los proveedores de IA del profesor (puerto del
patrón de `ai_config.py` del proyecto Comunidad Dojo de Brian -- repo
aparte, reescrito acá, no compartido). Los tres candidatos del spec
(§11.2) exponen el mismo dialecto /v1/chat/completions OpenAI-compatible:

  - Groq:       https://api.groq.com/openai/v1
  - Gemini:     https://generativelanguage.googleapis.com/v1beta/openai
  - OpenRouter: https://openrouter.ai/api/v1

`chat()` es una sola llamada a UN proveedor, con reintento ante 429/503
del MISMO proveedor (como `ai_config.py`). `chat_with_fallback()`
extiende eso a una lista ordenada: si el proveedor actual agota sus
reintentos, prueba el siguiente antes de devolver `None` -- recién acá
queda cerrado el pedido original de Brian ("si se queda sin uso
gratuito, cambiar a otro automáticamente"). Sin RAG todavía -- eso es
la pieza del profesor en sí (`engine/teacher.py`, sin empezar).

Los nombres de modelo son los que documentan terceros a nov-2026 (ningún
proveedor tiene acá una lista oficial estable) -- si alguno da 404/
"model not found", es cuestión de editar la constante, no de reescribir
nada.
"""
import json
import time
import urllib.error
import urllib.request

PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        # Confirmado en vivo contra GET /openai/v1/models (2026-11-04) --
        # el catálogo de Groq rotó por completo, "llama-3.3-70b-versatile"
        # ya no existe. gpt-oss-120b (open-weight de OpenAI, hosteado por
        # Groq) es la opción de uso general más fuerte del catálogo actual.
        "model": "openai/gpt-oss-120b",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        # "gemini-3.8-flash" y el alias "gemini-flash-latest" devolvían
        # 503 "high demand" de forma consistente en vivo (2026-11-04,
        # probable saturación del free tier en el modelo top de gama).
        # "gemini-flash-lite-latest" sí respondió -- el tier lite tiene
        # capacidad propia, separada del flash completo.
        "model": "gemini-flash-lite-latest",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        # Confirmado en vivo contra GET /api/v1/models (2026-11-04,
        # filtrando pricing.prompt == "0") -- los slugs ":free" de
        # OpenRouter rotan seguido, no vale la pena fijar un modelo
        # "mejor" sin volver a chequear esa lista. gemma-4-31b-it:free
        # dio 429 (pool compartido saturado en ese momento, no es un
        # problema de la key); este modelo grande respondió limpio.
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
    },
}


def chat(provider, api_key, messages, model=None, retries=2, timeout=30):
    """
    Devuelve (texto, error). Nunca levanta excepción -- el llamador
    siempre recibe una respuesta o un motivo legible, nunca un
    traceback. Reintenta ante 429 respetando Retry-After si el
    proveedor lo manda (mismo mecanismo que `ai_config.py`).
    """
    if provider not in PROVIDERS:
        return None, f"proveedor desconocido: {provider!r}"
    cfg = PROVIDERS[provider]
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": model or cfg["model"],
        "messages": messages,
    }).encode("utf-8")

    last_error = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url, data=body,
            # El User-Agent default de urllib ("Python-urllib/3.x") lo
            # bloquea el Cloudflare que está adelante de la API de Groq
            # (HTTP 403 "error code: 1010", confirmado en vivo) -- no es
            # un bloqueo de la key ni del proveedor en sí.
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {api_key}",
                     "User-Agent": "Mozilla/5.0 (compatible; soc-sim-teacher/1.0)"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
                return data["choices"][0]["message"]["content"], None
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            last_error = f"HTTP {e.code}: {raw[:400]}"
            if e.code in (429, 503) and attempt < retries:
                wait = e.headers.get("Retry-After")
                time.sleep(float(wait) if wait else 2 ** attempt)
                continue
            break
        except urllib.error.URLError as e:
            last_error = f"error de red: {e.reason}"
            break
    return None, last_error


# Orden del spec §11.2: Groq primario (free tier más generoso), Gemini
# secundario (calidad), OpenRouter terciario/colchón (agrega decenas de
# modelos gratis bajo una sola key).
FALLBACK_ORDER = ("groq", "gemini", "openrouter")


def chat_with_fallback(credentials, messages, order=FALLBACK_ORDER,
                        model=None, retries=2, timeout=30, _call=chat):
    """
    Prueba cada proveedor de `order` en secuencia y devuelve la primera
    respuesta que funcione: (texto, proveedor_usado, errores). Un
    proveedor sin key en `credentials` se saltea sin llamar a la red.
    `errores` es {proveedor: motivo} de cada intento que NO funcionó --
    para loguear/depurar, nunca para mostrarle a un alumno el detalle
    interno de qué proveedor falló.

    `_call` es inyectable (default: `chat`) para poder testear el orden
    y el short-circuit sin red real -- ver `test_teacher_client.py`.
    """
    errors = {}
    for provider in order:
        key = credentials.get(provider)
        if not key:
            errors[provider] = "sin key configurada"
            continue
        text, error = _call(provider, key, messages, model=model,
                             retries=retries, timeout=timeout)
        if text is not None:
            return text, provider, errors
        errors[provider] = error
    return None, None, errors
