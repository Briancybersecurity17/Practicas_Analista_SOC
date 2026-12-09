"""
Cliente HTTP mínimo hacia los proveedores de IA del profesor (puerto del
patrón de `ai_config.py` del proyecto Comunidad Dojo de Brian -- repo
aparte, reescrito acá, no compartido). Los tres candidatos del spec
(§11.2) exponen el mismo dialecto /v1/chat/completions OpenAI-compatible:

  - Groq:       https://api.groq.com/openai/v1
  - Gemini:     https://generativelanguage.googleapis.com/v1beta/openai
  - OpenRouter: https://openrouter.ai/api/v1

y desde el sub-proyecto A (spec 2026-12-08-proveedor-anthropic-por-
area-design.md) entra Anthropic con dialecto PROPIO /v1/messages:

  - Anthropic:  https://api.anthropic.com   (dialect "anthropic")

Anthropic es de pago: NO entra a `FALLBACK_ORDER` -- sólo se usa cuando
el usuario lo elige explícitamente en Opciones (preferencia por área:
`sanitize_ai_pref` + `chat_with_fallback(preference=…)`).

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
    "anthropic": {
        "base_url": "https://api.anthropic.com",
        # Oficiales (skill claude-api, tabla cacheada 2026-11-03). El
        # default es Opus 5.5 -- la recomendación visible en la UI; el
        # usuario elige otro modelo en Opciones (spec §6).
        "model": "claude-opus-5-5",
        "dialect": "anthropic",
    },
}

# Whitelist de la preferencia por área (spec §3/§6): los 4 modelos del
# selector de Opciones con su effort default documentado. Clave = id
# oficial de Anthropic; valor = effort por default del modelo (no se
# manda desde acá: si el usuario no elige, se omite output_config y la
# API usa exactamente ese default).
ANTHROPIC_MODELS = {
    "claude-opus-5-5": "medium",
    "claude-sonnet-5-5": "high",
    "claude-sonnet-5": "high",
    "claude-haiku-5-5": "medium",
}

# output_config.effort (GA, sin beta header): low..max.
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")

ANTHROPIC_VERSION = "2023-06-01"

# Tope de salida: cap, no gasto (el gasto es lo que el modelo genera).
# 4096 cubre informes largos sin acercarse al máximo de salida de
# ningún modelo de la lista.
ANTHROPIC_MAX_TOKENS = 4096

_USER_AGENT = "Mozilla/5.0 (compatible; soc-sim-teacher/1.0)"


def sanitize_ai_pref(raw):
    """
    Whitlist server-side de la preferencia por área (spec §3). Devuelve
    `None` (auto = orden gratuito actual) o un dict normalizado con
    SÓLO claves conocidas. Nunca lanza: una preferencia inválida se
    degrada a default, no devuelve error al alumno (regla "nunca
    rompe"). `model`/`effort` sólo aplican a anthropic.
    """
    if not isinstance(raw, dict):
        return None
    provider = raw.get("provider")
    # `not in` sobre claves no-string podría tirar TypeError con un
    # provider no-hashable (lista/dict) -- "nunca lanza" es la regla.
    if not isinstance(provider, str) or provider not in PROVIDERS:
        return None
    out = {"provider": provider}
    if provider == "anthropic":
        model = raw.get("model")
        if model in ANTHROPIC_MODELS:
            out["model"] = model
        effort = raw.get("effort")
        if effort in EFFORT_LEVELS:
            out["effort"] = effort
    return out


def chat(provider, api_key, messages, model=None, effort=None,
         retries=2, timeout=30):
    """
    Devuelve (texto, error). Nunca levanta excepción -- el llamador
    siempre recibe una respuesta o un motivo legible, nunca un
    traceback. Reintenta ante 429 respetando Retry-After si el
    proveedor lo manda (mismo mecanismo que `ai_config.py`).

    `effort` sólo lo consume el dialecto anthropic (output_config);
    los dialectos OpenAI-compatible lo ignoran.
    """
    if provider not in PROVIDERS:
        return None, f"proveedor desconocido: {provider!r}"
    cfg = PROVIDERS[provider]
    dialect = cfg.get("dialect", "openai")
    resolved_model = model or cfg["model"]

    if dialect == "anthropic":
        # POST /v1/messages: el system NO es un rol de la lista -- va
        # en su propio campo, y `messages` queda sólo con turnos.
        url = cfg["base_url"].rstrip("/") + "/v1/messages"
        system_text = "\n\n".join(
            str(m.get("content", "")) for m in messages
            if m.get("role") == "system")
        convo = [m for m in messages if m.get("role") != "system"]
        abody = {"model": resolved_model,
                 "max_tokens": ANTHROPIC_MAX_TOKENS,
                 "messages": convo}
        if system_text:
            # B3 (spec 2026-12-08-eficiencia… §6): system como lista de
            # bloques con un único breakpoint de caché al final -- el
            # system entero queda como prefijo cacheable (TTL 5 min).
            # Sólo el dialecto anthropic; messages NUNCA lleva marker
            # (la ventana deslizante de 6 turnos lo invalidaría).
            abody["system"] = [
                {"type": "text", "text": system_text,
                 "cache_control": {"type": "ephemeral"}}]
        # effort va DENTRO de output_config (GA, sin beta header). Un
        # valor fuera de la whitelist se omite y manda el default del
        # modelo -- nunca se manda basura al proveedor.
        if effort in EFFORT_LEVELS:
            abody["output_config"] = {"effort": effort}
        # NUNCA temperature/top_p/top_k: 400 en todos los modelos
        # desde 2026-10-21 (skill claude-api).
        body = json.dumps(abody).encode("utf-8")
        # La key viaja sólo en x-api-key, hacia https, nunca en la URL
        # ni en un log (spec §11). Sin Authorization: Bearer -- el
        # dialecto OpenAI no aplica acá.
        headers = {"Content-Type": "application/json",
                   "x-api-key": api_key,
                   "anthropic-version": ANTHROPIC_VERSION,
                   "User-Agent": _USER_AGENT}
    else:
        url = cfg["base_url"].rstrip("/") + "/chat/completions"
        body = json.dumps({
            "model": resolved_model,
            "messages": messages,
        }).encode("utf-8")
        # El User-Agent default de urllib ("Python-urllib/3.x") lo
        # bloquea el Cloudflare que está adelante de la API de Groq
        # (HTTP 403 "error code: 1010", confirmado en vivo) -- no es
        # un bloqueo de la key ni del proveedor en sí.
        headers = {"Content-Type": "application/json",
                   "Authorization": f"Bearer {api_key}",
                   "User-Agent": _USER_AGENT}

    last_error = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            url, data=body,
            headers=headers,
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
                if dialect == "anthropic":
                    # `content` es una lista de bloques (text,
                    # thinking, …), no un string como en OpenAI.
                    text = "".join(
                        b.get("text", "") for b in data["content"]
                        if b.get("type") == "text")
                else:
                    text = data["choices"][0]["message"]["content"]
                return text, None
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            last_error = f"HTTP {e.code}: {raw[:400]}"
            if e.code in (429, 503) and attempt < retries:
                wait = e.headers.get("Retry-After")
                try:
                    sleep_for = float(wait) if wait else 2 ** attempt
                except ValueError:
                    # `Retry-After` también puede venir como fecha HTTP
                    # (RFC 7231), no solo segundos -- no vale la pena
                    # parsearla, el backoff exponencial ya cubre el caso.
                    sleep_for = 2 ** attempt
                time.sleep(min(sleep_for, 30))
                continue
            break
        except urllib.error.URLError as e:
            last_error = f"error de red: {e.reason}"
            break
        except (TimeoutError, OSError) as e:
            # Hallazgo de la revisión final del branch (2026-11-04): un
            # proveedor que tarda más que `timeout` en responder puede
            # levantar un `TimeoutError` crudo sin envolverlo en
            # `URLError` (confirmado en vivo, Python 3.11) -- sin este
            # except, eso se propagaba hasta `chat_with_fallback` y
            # cortaba la cadena de fallback en el primer proveedor lento.
            last_error = f"timeout/error de conexión: {e}"
            break
        except (KeyError, IndexError, TypeError, ValueError,
                AttributeError, json.JSONDecodeError) as e:
            # Un 200 con un body que no tiene la forma esperada (ej. un
            # error de proveedor servido con status 200, o un `content`
            # anthropic que no es lista de bloques) no debe tirar para
            # arriba -- es un fallo de ESE proveedor, no un bug acá.
            last_error = f"respuesta inesperada del proveedor: {type(e).__name__}: {e}"
            break
    return None, last_error


# Orden del spec §11.2: Groq primario (free tier más generoso), Gemini
# secundario (calidad), OpenRouter terciario/colchón (agrega decenas de
# modelos gratis bajo una sola key).
FALLBACK_ORDER = ("groq", "gemini", "openrouter")


def chat_with_fallback(credentials, messages, order=FALLBACK_ORDER,
                        model=None, retries=2, timeout=30, _call=chat,
                        preference=None):
    """
    Prueba cada proveedor de `order` en secuencia y devuelve la primera
    respuesta que funcione: (texto, proveedor_usado, errores). Un
    proveedor sin key en `credentials` se saltea sin llamar a la red.
    `errores` es {proveedor: motivo} de cada intento que NO funcionó --
    para loguear/depurar, nunca para mostrarle a un alumno el detalle
    interno de qué proveedor falló.

    `_call` es inyectable (default: `chat`) para poder testear el orden
    y el short-circuit sin red real -- ver `test_teacher_client.py`.

    `preference` (sub-proyecto A, spec §8): preferencia por área. Pasa
    por `sanitize_ai_pref` igual que en los endpoints (defensa en
    profundidad -- un valor crudo nunca llega acá a menos que alguien
    lo pase directo). Si trae proveedor, ese pasa PRIMERO en la orden
    (aunque no esté en `FALLBACK_ORDER` -- anthropic no lo está, es de
    pago) y su model/effort aplican SÓLO a él: mandarle "claude-…" a
    Groq sería un 404 en cadena. El resto de la cadena conserva sus
    defaults. `preference=None` (auto) = comportamiento histórico.
    """
    preference = sanitize_ai_pref(preference)
    errors = {}
    eff_order = tuple(order)
    if preference:
        p = preference["provider"]
        eff_order = (p,) + tuple(x for x in eff_order if x != p)
    for provider in eff_order:
        key = credentials.get(provider)
        if not key:
            errors[provider] = "sin key configurada"
            continue
        p_model = model
        p_effort = None
        if preference and provider == preference["provider"]:
            p_model = preference.get("model") or model
            p_effort = preference.get("effort")
        call_kw = {"model": p_model, "retries": retries, "timeout": timeout}
        if p_effort is not None:
            # Sólo cuando hay effort: los `_call` inyectados de los
            # tests viejos no lo esperan, y ningún dialecto OpenAI lo
            # usa -- effort es exclusivo del dialecto anthropic.
            call_kw["effort"] = p_effort
        text, error = _call(provider, key, messages, **call_kw)
        if text is not None:
            return text, provider, errors
        errors[provider] = error
    return None, None, errors
