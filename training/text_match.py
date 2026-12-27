# -*- coding: utf-8 -*-
"""
Corrección de texto libre por palabras clave: una sola semántica.

Los exámenes (exam.py) y los ejercicios mixtos (mixed.py) corrigen una
respuesta escrita contando GRUPOS de sinónimos alcanzados. Antes lo hacían
con `clave in texto` (subcadena sobre minúsculas), y eso fallaba para los dos
lados (revisión didáctica A-05, probado):

  - aprobaba respuestas que repiten el enunciado: "where project" cubría el
    grupo `where` de una pregunta que dice "¿qué diferencia hay entre
    `where` y `project`?";
  - aprobaba por azar: la clave `ir` está dentro de "dirección" y de "pedir";
  - rechazaba respuestas honestas por una tilde ("contención" no era
    "contencion"), así que cada grupo duplicaba sus claves con y sin acento.

La semántica (OLA3-BRIEF, «Semántica común de la corrección»):

  1. El apóstrofo tipográfico vale como el recto. Minúsculas y SIN acentos (`unicodedata` NFKD, se quitan las marcas):
     "contención" = "contencion".
  2. Una clave matchea si aparece AL INICIO DE UNA PALABRA del texto: `conten`
     matchea "contención" y "contener"; `ir` ya no matchea "dirección" ni
     "pedir". Una clave de varias palabras matchea como frase, también desde
     un límite de palabra.
  3. Una clave que ya aparece en el texto VISIBLE del ítem (enunciado,
     contexto, correo, log) no suma: copiar el enunciado no aprueba.

Un grupo cuyas claves están TODAS en el texto visible no lo puede alcanzar
nadie: `grupo_alcanzable` lo detecta para que el banco no declare uno así.
"""

import re
import unicodedata


def normaliza(texto):
    """Minúsculas, sin acentos ni marcas, espacios colapsados."""
    s = unicodedata.normalize("NFKD", "" if texto is None else str(texto))
    # El apóstrofo tipográfico (teclado de teléfono, texto pegado) es el mismo.
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def contiene(texto_normalizado, clave):
    """
    ¿La clave aparece al inicio de una palabra de `texto_normalizado`?

    El texto ya viene normalizado (`normaliza`); la clave se normaliza acá,
    así que una lista de sinónimos puede escribirse con o sin tilde. El
    límite de palabra es "lo anterior no es letra ni dígito": el guion bajo
    separa (`max_fp` contiene `fp`).
    """
    k = normaliza(clave)
    if not k:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(k), texto_normalizado) \
        is not None


def grupos_alcanzados(respuesta, grupos, visible="", otros=None,
                      otro_visible=""):
    """
    `(cantidad, faltaron)`: cuántos grupos de sinónimos alcanzó la respuesta
    y los índices (en el orden de `grupos`) de los que no.

    `visible` es el texto que el alumno ya tenía a la vista (enunciado,
    contexto, correo, log): una clave que aparece ahí no cuenta, aunque la
    respuesta la repita.

    `otros` son los mismos grupos en el otro idioma, por posición: se aceptan
    también sus claves, contrastadas contra `otro_visible`.
    """
    texto = normaliza(respuesta)
    visto = normaliza(visible)
    otro_visto = normaliza(otro_visible)
    if not otros or len(otros) != len(grupos or []):
        otros = [[] for _ in grupos or []]
    faltaron = []
    for i, grupo in enumerate(grupos or []):
        alcanzado = any(
            contiene(texto, k) and not contiene(visto, k) for k in grupo)
        alcanzado = alcanzado or any(
            contiene(texto, k) and not contiene(otro_visto, k)
            and not contiene(visto, k)   # tampoco si está en el que ve
            for k in otros[i] if k not in grupo)
        if not alcanzado:
            faltaron.append(i)
    return len(grupos or []) - len(faltaron), faltaron


def grupo_alcanzable(grupo, visible=""):
    """¿Queda al menos una clave del grupo que NO está en el texto visible?"""
    visto = normaliza(visible)
    return any(not contiene(visto, k) for k in grupo)


# ── Confusiones ──────────────────────────────────────────────────────
# Contar grupos premia vocabulario: «where filtra una columna» tiene las
# palabras y el concepto al revés. Una confusión declarada en el ítem
# (`confusions: [{when: [grupo, ...], says: "..."}]`) matchea si TODOS sus
# grupos aparecen en la MISMA oración, y esa oración no está negada. Acá no
# corre la exclusión por texto visible: se mira qué se afirmó.

# El punto corta sólo si no sigue una letra o un dígito (`.iso`, `cmd.exe`).
_ORACION = re.compile(r"[;:?!\n]+|\.(?![A-Za-z0-9])")
_NEGACION = re.compile(
    r"(?<![a-z0-9])(?:no|nunca|ni|jamas|tampoco|not|never|cannot)(?![a-z0-9])"
    r"|n['\u2019]t(?![a-z0-9])")
_ADORNOS = re.compile("[`*\"'«»“”‘’]")


def _oraciones_afirmadas(respuesta):
    for trozo in _ORACION.split("" if respuesta is None else str(respuesta)):
        frase = normaliza(trozo)
        if frase and not _NEGACION.search(frase):
            yield normaliza(_ADORNOS.sub("", frase))


def confusiones(respuesta, declaradas, otras=None):
    """
    Los `says` de las confusiones declaradas que la respuesta afirma.

    `otras` son las mismas confusiones en el otro idioma, por posición: sus
    claves se suman a las del grupo (como en `grupos_alcanzados`).
    """
    declaradas = declaradas or []
    if not otras or len(otras) != len(declaradas):
        otras = [{}] * len(declaradas)
    frases = list(_oraciones_afirmadas(respuesta))
    salida = []
    for conf, otra in zip(declaradas, otras):
        grupos = [list(g) for g in conf.get("when") or []]
        extra = (otra or {}).get("when") or []
        if len(extra) == len(grupos):
            grupos = [g + list(x) for g, x in zip(grupos, extra)]
        if grupos and any(all(any(contiene(f, _ADORNOS.sub("", k)) for k in g)
                              for g in grupos)
                          for f in frases):
            salida.append(str(conf.get("says") or "").strip())
    return salida


def problemas_confusiones(iid, declaradas, model=""):
    """
    Lo que está mal escrito en las confusiones de un ítem. Si la propia
    respuesta de referencia cae en una, la confusión castiga lo correcto.
    """
    if declaradas is None:
        return []
    if not isinstance(declaradas, list):
        return [f"{iid}: confusions tiene que ser una lista"]
    for conf in declaradas:
        grupos = conf.get("when") if isinstance(conf, dict) else None
        if (not isinstance(grupos, list) or not grupos
                or not all(isinstance(g, list) and g
                           and all(isinstance(k, str) and k.strip() for k in g)
                           for g in grupos)
                or not str(conf.get("says") or "").strip()):
            return [f"{iid}: cada confusion necesita when (grupos de claves) "
                    f"y says"]
    if confusiones(model, declaradas):
        return [f"{iid}: el model cae en una confusion declarada"]
    return []
