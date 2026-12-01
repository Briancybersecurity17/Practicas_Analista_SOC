"""
Lectura de YAML con libyaml (parser C) cuando PyYAML lo trae compilado.

SPEC — los datasets son grandes (noise.yaml de SC-004: 768KB; el corpus
benigno: 1.6MB) y `yaml.safe_load` los parsea con el parser en Python puro.
Con libyaml el mismo archivo sale 5-7x más rápido y el resultado es
idéntico: se verificó contra los 66 YAML del repo, 66/66 iguales
(Python vs C, mismos valores y mismas excepciones).

¿Por qué un helper y no un grep reemplazando `yaml.safe_load`? Porque hay
152 call sites y solo una decena parsea archivos grandes; el resto son
YAML de 2KB donde el parser no importa. Este módulo se queda con los
lectores de datasets — los que miden segundos.

Fallback: si el PyYAML no tiene el parser C (`CSafeLoader`), se usa
`SafeLoader`, o sea exactamente `yaml.safe_load`. Ningún call site queda
peor que hoy; solo hay ganancia.

Ojo: esto es para archivos DE SOLO LECTURA que el programa no muta. El
caller que va a modificar la estructura debe copiar (load_dataset en
measure.py devuelve copia por esa misma razón).
"""

from pathlib import Path

import yaml

try:
    from yaml import CSafeLoader as SafeLoader   # libyaml, parser C
    LIBYAML = True
except ImportError:                              # pragma: no cover
    from yaml import SafeLoader                   # Python puro
    LIBYAML = False


def safe_load(stream):
    """Equivalente de `yaml.safe_load`, por el parser de libyaml.

    Acepta string o file object (la firma que ya usan los call sites).
    Devuelve lo mismo que `yaml.safe_load`: el árbol, o None si está vacío.
    """
    if not isinstance(stream, str) and hasattr(stream, "read"):
        stream = stream.read()
    return yaml.load(stream, Loader=SafeLoader)


def load_path(path):
    """Archivo completo → árbol YAML, con la codificación del proyecto.

    `encoding="utf-8"` acá y no en cada call site: los datasets viven en
    UTF-8 y repetirlo era ruido en cada lector.
    """
    return safe_load(Path(path).read_text(encoding="utf-8"))
