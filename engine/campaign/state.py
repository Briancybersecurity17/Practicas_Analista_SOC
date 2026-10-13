"""
Estado de una campaña (SPEC §5.2).

Lo que persiste entre turnos: qué activos y credenciales tiene el adversario,
qué contuviste, qué persistencia sigue viva, y qué detectaste de lo que pasó.

La decisión central: el adversario **reacciona a lo que contuviste**. Si
aislás el host pero no rotás las credenciales, vuelve por ahí. Esa es la
lección que ningún caso independiente puede enseñar.

AISLAMIENTO (§4.2): este módulo maneja estado de campaña, no la clave de los
escenarios. Lo que el orquestador puede ver de acá es lo que el analista ya
sabe — nunca lo que el adversario hizo sin ser detectado.
"""

import json
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

import yaml


@dataclass
class CampaignState:
    campaign_id: str
    adversary: str
    scenario_family: str
    turn: int = 1
    status: str = "active"          # active | won | lost

    # Lo que el adversario consiguió
    hosts_held: list = field(default_factory=list)
    accounts_held: list = field(default_factory=list)
    persistence: list = field(default_factory=list)
    c2_channels: list = field(default_factory=list)

    # Lo que el analista hizo
    hosts_contained: list = field(default_factory=list)
    accounts_contained: list = field(default_factory=list)
    persistence_removed: list = field(default_factory=list)
    c2_blocked: list = field(default_factory=list)

    # Lo que el analista vio — la diferencia con lo real es la lección
    detected_hosts: list = field(default_factory=list)
    detected_accounts: list = field(default_factory=list)

    history: list = field(default_factory=list)
    started: str = ""

    # ── Lo que el adversario sigue teniendo ───────────────────────────

    def active_hosts(self):
        return [h for h in self.hosts_held if h not in self.hosts_contained]

    def active_accounts(self):
        return [a for a in self.accounts_held if a not in self.accounts_contained]

    def active_persistence(self):
        return [p for p in self.persistence if p not in self.persistence_removed]

    def active_c2(self):
        return [c for c in self.c2_channels if c not in self.c2_blocked]

    def has_access(self):
        """
        ¿Le queda algún camino de vuelta?

        No alcanza con "algo sin contener". Un host aislado con persistencia
        adentro no le sirve: no puede llegar. Lo que vale es:
          · una cuenta viva (entra desde cualquier lado), o
          · un host vivo (sigue adentro), o
          · persistencia en un host que NO está aislado
        """
        if self.active_accounts():
            return True
        if self.active_hosts():
            return True
        for p in self.active_persistence():
            host = p.split(":")[0].strip() if ":" in p else ""
            if host and host not in self.hosts_contained:
                return True
        return False

    # ── Lo que el analista NO vio ─────────────────────────────────────

    def missed_hosts(self):
        return [h for h in self.hosts_held if h not in self.detected_hosts]

    def missed_accounts(self):
        return [a for a in self.accounts_held if a not in self.detected_accounts]

    # ── Persistencia ──────────────────────────────────────────────────

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8")

    @classmethod
    def load(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def new(cls, campaign_id, adversary, family):
        return cls(
            campaign_id=campaign_id, adversary=adversary,
            scenario_family=family,
            started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )


def normalize(text):
    return " ".join(str(text).lower().split())


def parse_containment(text, state, adversary_spec):
    """
    Lee en texto libre qué contuvo el analista.

    No es NLP: busca verbos de contención conocidos cerca de nombres de
    activos conocidos. El analista escribe en su informe "aislé WS-FIN-07",
    y eso tiene que contar.
    """
    verbs = adversary_spec["containment_verbs"]
    found = {"hosts": [], "accounts": [], "persistence": [], "c2": []}
    lowered = normalize(text)

    # Partir en oraciones sin romper nombres como "j.morales" o
    # "cdn.inv-acme.net": solo cuenta como fin de oración un punto seguido
    # de espacio o de fin de texto.
    sentences = [s.strip() for s in re.split(r"\.(?=\s|$)", lowered) if s.strip()]

    def mentioned_with_verb(forms, verb_list, generic=()):
        """
        ¿Alguna forma del activo aparece junto a un verbo de contención?

        `forms` es una lista: un host se escribe de una sola manera, pero una
        cuenta puede ser "ACME\\svc_backup" o "svc_backup", y una referencia
        de C2 puede ser el dominio o la IP.

        Dos caminos:
          · el activo y el verbo en la misma oración
          · un genérico ("aislé el host") cuando el activo ya se nombró en
            otra parte del texto — así se escriben los informes reales
        """
        if isinstance(forms, str):
            forms = [forms]
        forms = [normalize(f) for f in forms if f]
        present = [f for f in forms if f in lowered]

        for sentence in sentences:
            if any(f in sentence for f in present) and any(
                    v in sentence for v in verb_list):
                return True

        # Genérico: "roté las credenciales", "aislé el host". Vale solo
        # cuando hay un único activo de ese tipo en juego — si hay dos, el
        # analista tiene que decir cuál.
        for sentence in sentences:
            if any(v in sentence for v in verb_list) and any(
                    g in sentence for g in generic):
                return True
        return False

    # Si hay un solo host en juego, "el host" se refiere a ese
    host_generics = ("el host", "la maquina", "la máquina", "el equipo",
                     "el endpoint", "la workstation", "la laptop")
    for host in state.hosts_held:
        only_one = len([h for h in state.hosts_held
                        if normalize(h) in lowered]) == 1
        if mentioned_with_verb(host, verbs["host"],
                               host_generics if only_one else ()):
            found["hosts"].append(host)

    # Las cuentas se escriben de las dos formas: "ACME\svc_backup" o solo
    # "svc_backup". Hay que probar ambas — el nombre corto es el habitual.
    # El genérico ("roté las credenciales") solo vale si hay UNA cuenta en
    # juego. Con dos, el analista tiene que decir cuál — y esa ambigüedad
    # es justamente lo que el modo campaña entrena.
    acct_generics = ("la cuenta", "el usuario", "las credenciales",
                     "la credencial")
    for account in state.accounts_held:
        forms = [account, account.split("\\")[-1]]
        generic = acct_generics if len(state.accounts_held) == 1 else ()
        if mentioned_with_verb(forms, verbs["account"], generic):
            found["accounts"].append(account)

    # Los verbos de persistencia ("elimin", "borr") son genéricos, así que
    # hay que exigir que nombre QUÉ eliminó: "eliminé la cuenta" no cuenta
    # como erradicar persistencia.
    persist_objects = ("persistencia", "run key", "runkey", "clave de registro",
                       "tarea programada", "scheduled task", "autorun",
                       "wsupdate", "autoarranque")
    for p in state.persistence:
        for sentence in sentences:
            has_verb = any(v in sentence for v in verbs["persistence"])
            has_object = any(o in sentence for o in persist_objects)
            if has_verb and has_object:
                found["persistence"].append(p)
                break

    # El C2 se guarda como "dominio (ip)" pero se escribe de cualquiera de
    # las dos formas, o con un genérico.
    c2_generics = ("el c2", "el dominio", "la ip", "el destino",
                   "el comando y control")
    for c in state.c2_channels:
        forms = [c]
        if "(" in c:
            forms.append(c.split("(")[0].strip())
            forms.append(c.split("(")[1].rstrip(")").strip())
        if mentioned_with_verb(forms, verbs["c2"], c2_generics):
            found["c2"].append(c)

    return found


def parse_detection(text, state):
    """Qué activos NOMBRÓ el analista, los haya contenido o no."""
    lowered = normalize(text)
    return {
        "hosts": [h for h in state.hosts_held if normalize(h) in lowered],
        "accounts": [a for a in state.accounts_held
                     if normalize(a) in lowered
                     or normalize(a.split("\\")[-1]) in lowered],
    }


def apply_turn_result(state, report_text, adversary_spec):
    """Procesa el cierre de un turno: qué detectó y qué contuvo el analista."""
    contained = parse_containment(report_text, state, adversary_spec)
    detected = parse_detection(report_text, state)

    for host in contained["hosts"]:
        if host not in state.hosts_contained:
            state.hosts_contained.append(host)
    for account in contained["accounts"]:
        if account not in state.accounts_contained:
            state.accounts_contained.append(account)
    for p in contained["persistence"]:
        if p not in state.persistence_removed:
            state.persistence_removed.append(p)
    for c in contained["c2"]:
        if c not in state.c2_blocked:
            state.c2_blocked.append(c)

    for host in detected["hosts"]:
        if host not in state.detected_hosts:
            state.detected_hosts.append(host)
    for account in detected["accounts"]:
        if account not in state.detected_accounts:
            state.detected_accounts.append(account)

    return contained, detected


def choose_reaction(state, adversary_spec, contained_now=None):
    """
    Qué hace el adversario ante lo que contuviste.

    Se evalúa contra lo contenido EN ESTE TURNO (`contained_now`), no contra
    el acumulado: si no, la primera reacción que matchea se repite para
    siempre y el feedback deja de enseñar.

    El orden va de la brecha más grave a la menos grave entre lo que el
    analista hizo y lo que quedó vivo.
    """
    reactions = {r["id"]: r for r in adversary_spec["reactions"]}
    now = contained_now or {}

    if not state.has_access():
        return reactions["fully_contained"]

    did_something = any(now.get(k) for k in ("hosts", "accounts",
                                             "persistence", "c2"))
    if not did_something:
        return reactions["nothing_contained"]

    # Cortó la cuenta de usuario pero dejó viva la de servicio: la brecha
    # más peligrosa, porque la de servicio suele tener más permisos.
    if now.get("accounts"):
        svc_active = [a for a in state.active_accounts() if "svc_" in a]
        user_now = [a for a in now["accounts"] if "svc_" not in a]
        if user_now and svc_active:
            return reactions["user_account_disabled"]

    # Aisló hosts este turno pero quedan credenciales vivas
    if now.get("hosts") and state.active_accounts():
        return reactions["host_isolated_only"]

    # Bloqueó el C2 pero el implante sigue en pie
    if now.get("c2") and state.active_hosts():
        return reactions["c2_blocked_only"]

    # Hizo algo, pero dejó persistencia viva en un host alcanzable
    if state.active_persistence() and state.active_hosts():
        return reactions["persistence_missed"]

    # Contuvo bien lo que vio, pero hay hosts que nunca detectó.
    # Es la brecha de alcance: la lección central de la dimensión 2.
    undetected_active = [h for h in state.active_hosts()
                         if h not in state.detected_hosts]
    if undetected_active:
        return reactions["scope_incomplete"]

    # Contuvo algo y no quedan brechas obvias, pero aún tiene acceso
    if state.active_accounts():
        return reactions["host_isolated_only"]

    return reactions["nothing_contained"]


def _grant(state, step):
    """Le entrega al adversario lo que el paso le da."""
    gives = step.get("gives", {})
    if "host" in gives and gives["host"] not in state.hosts_held:
        state.hosts_held.append(gives["host"])
    if "account" in gives and gives["account"] not in state.accounts_held:
        state.accounts_held.append(gives["account"])


def next_turn(state, adversary_spec, contained_now=None):
    """
    Avanza el turno. Devuelve (resultado, reacción, paso del plan).

    resultado: 'advance' | 'blocked' | 'objective_reached'
    """
    plan = {p["turn"]: p for p in adversary_spec["plan"]}
    reaction = choose_reaction(state, adversary_spec, contained_now)

    if not state.has_access():
        state.status = "won"
        return "blocked", reaction, None

    step = plan.get(state.turn + 1)
    if step is None:
        state.status = "won"
        return "blocked", reaction, None

    # ¿Tiene lo que el paso requiere?
    requires = step.get("requires", {})
    ok = True
    if "host" in requires and requires["host"] not in state.active_hosts():
        ok = False
    if "account" in requires and requires["account"] not in state.active_accounts():
        ok = False

    if not ok:
        # El paso no se puede ejecutar tal cual. ¿Hay otro camino?
        #
        # Regla de fondo: mientras le quede CUALQUIER acceso vivo (una
        # cuenta o una persistencia), el adversario encuentra la vuelta.
        # Es lo que hace que el alcance importe: contener el 90% deja el
        # incidente vivo igual.
        #
        # Pero "acceso vivo" tiene que ser acceso REAL. Un host aislado con
        # persistencia no le sirve si no puede llegar a él, y una cuenta
        # deshabilitada no es un camino.
        usable = bool(state.active_accounts()) or bool(
            set(state.active_persistence()) and state.active_hosts())

        if usable:
            state.turn += 1
            _grant(state, step)
            return "advance", reaction, step

        state.status = "won"
        return "blocked", reaction, step

    state.turn += 1
    _grant(state, step)

    if step.get("outcome") == "objective_reached":
        state.status = "lost"
        return "objective_reached", reaction, step

    return "advance", reaction, step


def load_adversary(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
