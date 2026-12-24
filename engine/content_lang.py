"""
Contenido por idioma: si la interfaz está en inglés y existe la copia
`X.en.yaml` (o `X.en.md`) al lado del original, se carga esa; si no, el
original en castellano. La copia se genera antes de jugar, así que esto
nunca hace una llamada de red.
"""

from pathlib import Path

import yaml

import i18n_msg


def _en_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.en{path.suffix}")


def content_path(path) -> Path:
    """La copia en inglés si corresponde y existe; si no, `path`."""
    path = Path(path)
    if i18n_msg.get_lang() == "en":
        en = _en_path(path)
        if en.is_file():
            return en
    return path


def load_content_yaml(path):
    """
    YAML de contenido en el idioma actual. Una copia en inglés ilegible,
    rota o vacía cae al castellano: una traducción mala nunca tumba la app. Si el
    original falta, el OSError sube igual que con `read_text`.
    """
    path = Path(path)
    elegido = content_path(path)
    if elegido != path:
        try:
            data = yaml.safe_load(elegido.read_text(encoding="utf-8"))
            # Vacía o cortada parsea sin error (None o un string suelto).
            if isinstance(data, (dict, list)) and data:
                return data
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            pass
    return yaml.safe_load(path.read_text(encoding="utf-8"))
