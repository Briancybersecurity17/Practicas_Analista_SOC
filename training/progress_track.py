"""
Progreso de la pista de entrenamiento.

QUÉ GUARDA Y POR QUÉ
────────────────────
Un intento por ejercicio no alcanza. Lo que importa para enseñar es:

  · si lo resolvió, y en cuántos intentos
  · si pidió la respuesta (S3) — legítimo, pero es dato
  · qué errores cometió, porque el puente (`engine/bridge`) manda al
    ejercicio que corresponde según el error

LA REGLA DE DESBLOQUEO (SPEC-v2 §8, v2.1)
─────────────────────────────────────────
"Nadie debería ver una alerta antes de poder responderla."

El modo "analizar alertas" se desbloquea al terminar T0 y T1. No T2: el
pivoteo es el umbral de L2 y se practica, pero no hace falta para empezar a
investigar un caso.

Y según la opción B confirmada: **no hay examen de entrada**. T0 son
4 preguntas de opción múltiple; alguien que ya sabe las pasa en dos minutos.
No se le cobra un examen a quien ya sabe, pero tampoco se le tira una alerta
a quien no.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# i18n_msg vive en engine/ (spec i18n Fase 3).
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

import i18n_msg  # noqa: E402  (tr() de los mensajes, spec i18n Fase 3)

# El perfil sale de lab.config.yaml. El default coincide con el que usa el
# resto del proyecto.
DEFAULT_PROFILE = "brian"

# Ejercicios que hay que resolver para abrir el modo de análisis.
GATE_LEVELS = ("T0", "T1")


def now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Progress:
    """
    Estado de la pista, persistido en progress/<perfil>/training.json.

    Un archivo por perfil, no uno por ejercicio: el progreso se lee entero
    en cada pantalla (para pintar el mapa de la pista) y se escribe de a un
    ejercicio.
    """

    def __init__(self, profile=DEFAULT_PROFILE, base=None):
        self.profile = profile
        self.base = Path(base) if base else ROOT / "progress" / profile
        self.data = self._load()

    @property
    def path(self):
        """
        progress/<perfil>/training.json — o `training-<perfil>.json` cuando
        el directorio NO identifica al perfil.

        Por qué la distinción: `base` puede venir dado (el servidor pasa
        `progress/brian/`, y los tests un sandbox temporal). Si el
        directorio ya termina en el nombre del perfil, agregarlo al archivo
        lo repetiría. Si no —un sandbox compartido—, omitirlo haría que dos
        perfiles escriban el MISMO archivo: el segundo heredaría los
        ejercicios del primero y, con ellos, la puerta abierta al modo
        análisis sin haber resuelto nada.
        """
        if self.base.name == self.profile:
            return self.base / "training.json"
        return self.base / f"training-{self.profile}.json"

    def _load(self):
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            data = {"profile": self.profile, "started": now(), "exercises": {}}
        data.setdefault("exercises", {})
        # Los bloques (v2.1) agregaron ítems que no son ejercicios: fichas de
        # lectura y pasos de criterio. `setdefault` en vez de migración porque
        # un archivo de la v2.0 tiene que seguir cargando sin tocarlo — el
        # progreso del usuario es el dato que más caro sale perder.
        data.setdefault("cards", {})
        data.setdefault("judgment", {})
        return data

    def save(self):
        self.base.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, indent=2, ensure_ascii=False),
            encoding="utf-8")

    # ── Registro ───────────────────────────────────────────────────────

    def entry(self, exercise_id):
        return self.data["exercises"].setdefault(exercise_id, {
            "attempts": 0,
            "solved": False,
            "solved_at": None,
            "revealed": False,
            "first_try": False,
        })

    def record_attempt(self, exercise_id, ok):
        """
        Un intento. `first_try` solo cuenta si acertó sin haber pedido la
        respuesta antes: resolver después de ver S3 no es resolverlo solo.
        """
        e = self.entry(exercise_id)
        e["attempts"] += 1
        if ok and not e["solved"]:
            e["solved"] = True
            e["solved_at"] = now()
            e["first_try"] = e["attempts"] == 1 and not e["revealed"]
        self.save()
        return e

    def record_reveal(self, exercise_id):
        """Pidió la respuesta. Se registra antes de mostrarla."""
        e = self.entry(exercise_id)
        e["revealed"] = True
        e.setdefault("revealed_at", now())
        self.save()
        return e

    # ── Bloques: fichas y criterio (v2.1, SPEC-v2 §3.2) ────────────────
    #
    # Una ficha de lectura y un drill de criterio no se "resuelven" como un
    # ejercicio: una se lee, el otro se puntúa. Pero el mapa del camino
    # necesita una sola pregunta —¿este paso está hecho?— así que cada tipo
    # define qué significa "hecho" y `done()` las unifica.

    def record_card(self, card_id):
        """
        Leyó una ficha.

        Una ficha se marca al abrirla, no hay nada que verificar. Lo que SÍ se
        guarda es cuántas veces volvió: una ficha que se relee cuatro veces es
        una ficha mal escrita, y eso es dato de diseño.
        """
        c = self.data["cards"].setdefault(card_id, {"reads": 0, "first_at": None})
        c["reads"] += 1
        if not c["first_at"]:
            c["first_at"] = now()
        self.save()
        return c

    def record_judgment(self, item_id, score, maximum, detail=None):
        """
        Un paso de criterio resuelto: un drill de la matriz o un caso de
        escalado.

        Se guarda el mejor puntaje, no el último. Razón: un drill de criterio
        se puede repetir, y repetir hasta entender es exactamente lo que
        queremos que haga. Si el último intento sobrescribiera, volver a
        intentarlo tendría un costo, y eso desalienta justo lo que conviene.
        """
        j = self.data["judgment"].setdefault(item_id, {
            "attempts": 0,
            "best": 0,
            "max": maximum,
            "passed": False,
            "passed_at": None,
        })
        j["attempts"] += 1
        j["max"] = maximum
        if score > j["best"]:
            j["best"] = score
            j["detail"] = detail or {}
        elif score == j["best"] and detail and not j.get("detail"):
            # Progreso de antes de guardar la respuesta: un intento con la
            # misma nota la repone, para que el paso pueda reabrirse con ella.
            j["detail"] = detail

        # El umbral: 60% del puntaje del ejercicio. No es una nota, es la
        # línea entre "lo entendió" y "acertó de casualidad" — por debajo, el
        # paso sigue abierto y el camino no avanza.
        threshold = maximum * 0.6
        if j["best"] >= threshold:
            if not j["passed"]:
                j["passed_at"] = now()
            j["passed"] = True

        self.save()

        # `passed_now` es de ESTE intento; `passed` es el acumulado del paso.
        # La distinción no es cosmética: sin ella, quien acierta un drill y
        # después lo repite mal ve "aprobado" sobre una respuesta equivocada,
        # porque el paso sigue aprobado por el intento anterior. El mapa del
        # camino mira `passed`; la pantalla del intento mira `passed_now`.
        return dict(j, passed_now=score >= threshold)

    def done(self, kind, item_id):
        """
        ¿Este paso del camino está hecho? La pregunta que hace `block_map`.

        Cada tipo de ítem responde a su manera, y la diferencia es
        intencional: una ficha se lee, un ejercicio se resuelve, un paso de
        criterio se aprueba.
        """
        if kind == "card":
            return bool(self.data["cards"].get(item_id, {}).get("first_at"))
        if kind == "exercise":
            return self.is_solved(item_id)
        return bool(self.data["judgment"].get(item_id, {}).get("passed"))

    def judgment_state(self, item_id):
        return self.data["judgment"].get(item_id, {})

    def card_state(self, card_id):
        return self.data["cards"].get(card_id, {})

    # ── Lectura ────────────────────────────────────────────────────────

    def solved_ids(self):
        return {k for k, v in self.data["exercises"].items() if v.get("solved")}

    def is_solved(self, exercise_id):
        return bool(self.data["exercises"].get(exercise_id, {}).get("solved"))

    def map_for(self, exercise_ids_by_level):
        """
        El mapa de la pista para pintar en pantalla.

        Cada ejercicio con su estado, y cada nivel con su avance. Es lo que
        convierte una lista de ejercicios en un camino: ves dónde estás.
        """
        out = {"levels": [], "solved": 0, "total": 0}

        for level, ids in exercise_ids_by_level:
            items = []
            for eid in ids:
                e = self.data["exercises"].get(eid, {})
                items.append({
                    "id": eid,
                    "solved": bool(e.get("solved")),
                    "attempts": e.get("attempts", 0),
                    "revealed": bool(e.get("revealed")),
                    "first_try": bool(e.get("first_try")),
                })
            done = sum(1 for i in items if i["solved"])
            out["levels"].append({
                "level": level,
                "items": items,
                "solved": done,
                "total": len(items),
                "complete": done == len(items) and bool(items),
            })
            out["solved"] += done
            out["total"] += len(items)

        return out

    def resume_id(self, ordered_ids):
        """
        El primer ejercicio sin resolver: donde retomar.

        Si están todos resueltos devuelve None, y la UI muestra la pista
        completa en vez de abrir un ejercicio.
        """
        for eid in ordered_ids:
            if not self.is_solved(eid):
                return eid
        return None

    # ── La puerta ──────────────────────────────────────────────────────

    def gate(self, exercise_ids_by_level):
        """
        ¿Puede entrar al modo de análisis?

        Devuelve el estado completo, no un booleano: la UI tiene que poder
        decir *qué falta*, no solo que está cerrado. Un candado sin
        explicación es el mismo problema de onboarding con otra cara.
        """
        by_level = dict(exercise_ids_by_level)
        missing = []
        for level in GATE_LEVELS:
            for eid in by_level.get(level, []):
                if not self.is_solved(eid):
                    missing.append(eid)

        required = sum(len(by_level.get(l, [])) for l in GATE_LEVELS)
        return {
            "open": not missing,
            "missing": missing,
            "required": required,
            "done": required - len(missing),
            "levels": list(GATE_LEVELS),
            "why": i18n_msg.tr("srv.gate.why.levels",
                               levels=" y ".join(GATE_LEVELS)),
        }
