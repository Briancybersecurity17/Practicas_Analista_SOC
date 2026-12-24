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

  1. Minúsculas y SIN acentos (`unicodedata` NFKD, se quitan las marcas):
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
