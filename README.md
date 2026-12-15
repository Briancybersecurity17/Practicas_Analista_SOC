# Simulador de entrenamiento SOC (L1 → L2)

Entorno de entrenamiento donde actuás como analista de un SOC real: recibís
alertas de un adversario simulado coherente, investigás escribiendo queries
reales de SIEM (KQL o SPL), decidís contención y escalado, y te evalúan contra
una rúbrica explícita de nivel L2.

No es un curso ni un quiz. Es un simulador con consecuencias.

## Por qué existe

Hoy sobran recursos para aprender a atacar y faltan para practicar la
defensa. Y montar un laboratorio de Blue Team de verdad (SIEM, endpoints,
una organización con alertas) suele ser caro, y para mucha gente
directamente inaccesible.

Empecé este proyecto para entrenarme y conseguir mi primera oportunidad como
analista SOC. En el camino se convirtió en algo que también le puede servir
a otros:

- a quien ya estudió ciberseguridad y necesita **practicar el lado
  defensivo** con casos que se parezcan al trabajo real;
- a quien quiere **entrar como analista SOC** y necesita aprender KQL o SPL
  investigando, no solo leyendo;
- y a quien **arranca de cero**: el camino de entrenamiento empieza por lo
  básico y la consola te da la query completa explicada hasta que ya no la
  necesitás.

Cuesta prácticamente nada: corre en una notebook humilde o en un celular,
sin internet, sin cuentas y sin pagar ningún servicio. La idea es dar una
mano a todos por igual.

## Stack

- **Python 3** (probado con 3.11): el servidor es stdlib pura
  (`http.server`), sin frameworks web. **Única dependencia: PyYAML**
  (`pip install pyyaml`).
- **Motor de queries propio** — lexer y parsers KQL y SPL hechos para
  este proyecto (`engine/query/`): no necesita ningún SIEM real.
- **Consola web en HTML/CSS/JS vanilla** — sin frameworks ni build step;
  se sirve desde el mismo servidor Python.
- **Three.js vendorizado** para el edificio 3D de la Organización ACME
  (`assets/`), sin CDN.
- **Cero servicios externos**: sin internet, sin cuentas y sin API keys
  para arrancar — todo son archivos YAML locales.

---

## Empezar en la PC (paso a paso)

Pensado para Windows; en Linux o Mac los pasos son los mismos con la
terminal de tu sistema.

1. **Instalá Python 3** desde [python.org/downloads](https://www.python.org/downloads/).
   En el instalador de Windows marcá **«Add python.exe to PATH»** antes de
   tocar *Install*: sin eso, la terminal no encuentra `python`.
2. **Instalá Git** desde [git-scm.com](https://git-scm.com/downloads)
   (las opciones que vienen marcadas están bien). Git baja el proyecto y
   después permite que la app se actualice sola.
3. **Abrí una terminal** en la carpeta donde quieras guardar el proyecto
   (por ejemplo, Documentos): en el Explorador de archivos, entrá a esa
   carpeta, hacé clic en la barra de direcciones, escribí `cmd` y apretá
   Enter. Se abre una ventana negra ya parada en esa carpeta.
4. **Bajá el proyecto y entrá a su carpeta**, un comando por vez (copiá,
   pegá con clic derecho y apretá Enter):

   ```bash
   git clone https://github.com/Briancybersecurity17/Practicas_Analista_SOC.git
   ```

   ```bash
   cd Practicas_Analista_SOC
   ```

5. **Instalá la única dependencia:**

   ```bash
   pip install pyyaml
   ```

6. **Arrancá la consola:**

   ```bash
   python console/server.py
   ```

   Cuando aparezca `http://127.0.0.1:8099`, abrí esa dirección en tu
   navegador. Dejá la ventana negra abierta mientras jugás: si la cerrás,
   se cierra la consola. Para apagarla, `Ctrl+C` en esa ventana.

**Las veces siguientes:** abrí una terminal dentro de la carpeta
`Practicas_Analista_SOC` (paso 3) y repetí solo el paso 6.

> ¿Bajaste el proyecto con el botón verde **Code → Download ZIP** en vez de
> Git? También anda (descomprimilo y seguí desde el paso 3, dentro de la
> carpeta descomprimida), pero esa copia **no se actualiza desde la app**:
> para tener la versión nueva hay que volver a bajarla.

## En Android

La consola también corre en un teléfono o tablet (Termux + Chrome, sin
internet), instalada como una app más y en pantalla completa: guía paso a
paso, pensada para quien nunca usó una terminal, en [ANDROID.md](ANDROID.md).

**Actualizar:** al abrir la app, si hay una versión nueva te lo avisa y la
actualizás con un toque en «Actualizar», sin abrir la terminal (con
`git pull` en la carpeta del proyecto también funciona).

---

## Estado

**El simulador ya se juega.** Hay 6 escenarios completos e investigables
(SC-001 a SC-006), además del camino de entrenamiento y la Organización
ACME.

| Fase | Entregable | Estado |
|---|---|:---:|
| 0 | Schema de eventos, mapeos KQL+SPL, config del lab, frontera de aislamiento | ✅ 51/51 |
| 1 | Motor de queries (parser KQL/SPL) + filtro de salida | ✅ 100/100 |
| 1.5 | Pista de herramientas T0/T1/T2 con andamiaje | ✅ 62/62 |
| 2 | **SC-001 jugable end-to-end** (+ SC-002, SC-003, SC-004, SC-005, SC-006) | ✅ 364/364 |
| 2.5 | Evaluador (subagente) + rúbrica L2 de 8 dimensiones | ✅ 52/52 |
| 3.5 | Matriz de acción en modo drill | ✅ 42/42 |
| 3.7 | Escalado a IR: decisión + paquete de handoff | ✅ 48/48 |
| 4 | Modo campaña: lo que no contenés vuelve | ✅ 32/32 |
| 5 | Corpus benigno + ciclo Sigma (escribir→probar→endurecer) | ✅ 61/61 |
| 6+9 | **Consola SOC**: cola, editor, pivoteo, timeline, matriz, regla, informe | ✅ 161/161 |
| 7 | Puente escenario↔herramienta: el error te manda al ejercicio | ✅ 91/91 |
| 8 | Progreso, huecos recurrentes y sesgo de generación | ✅ 82/82 |
| 10 | Tiempo real simulado + de CTI a control | ✅ 76/76 |
| 11 | Simulacro de entrevista técnica | ✅ 97/97 |

> La tabla cubre la SPEC v1. Las rondas siguientes (app, Organización
> ACME, exámenes de entrenamiento) también están entregadas y jugables.

---

## Jugar un incidente

Requisitos: **Python 3** y **PyYAML** (`pip install pyyaml`). Nada más —
sin internet, sin cuentas, sin API keys.

En la consola, que es como se parece a un SOC:

```bash
python console/server.py          # → http://127.0.0.1:8099
```

O en la terminal, que hace exactamente lo mismo:

```bash
python play.py                              # la alerta
python play.py -q "DeviceProcessEvents | where ..."
python play.py --hint                       # pista (no baja la nota)
python play.py --history                    # tus queries
python play.py --report                     # plantilla de informe
python close.py                             # auto-evaluación y cierre
```

Las dos comparten la misma sesión: podés empezar en una y seguir en la otra.

Y después le pedís a Claude: **"cerrá SC-001 y evaluame"**.

Hay **seis escenarios jugables**: SC-001 (macro de Office a C2),
SC-002 (web shell en Linux), SC-003 (Kerberoasting), SC-004 (AiTM →
BEC en M365), SC-005 (spyware dirigido) y SC-006 (SSRF → ransomware).
El primero:

**SC-001 — Macro de Office a C2.** Unos 1800 eventos, de los cuales solo una
pequeña parte es maliciosa. La cadena está modelada sobre informes reales
de [The DFIR Report](https://thedfirreport.com) (las fuentes exactas no se
citan acá para no adelantarte la respuesta).

Lo que hace que sea entrenamiento y no un quiz:

- **Los señuelos se parecen al ataque.** Mucha de la actividad legítima se
  ve igual que la maliciosa a primera vista: para decidir hay que mirar
  más de un dato, no uno solo.
- **Los datos se parecen a los reales**, con la irregularidad de la
  realidad: no hay patrones de manual que se lean de un vistazo.
- **El alcance real no siempre está en la alerta.** Quien contiene lo
  primero que ve y cierra el caso puede dejar al adversario adentro:
  hay que pivotear.

---

## La consola

```bash
python console/server.py          # → http://127.0.0.1:8099
```

```
┌──────────────────────────────────────────────────────────────────────┐
│ SOC SIM   lab brian · stack KQL · modo cases · nivel L2 · T1/S2      │
├─────────────┬────────────────────────────────────────────────────────┤
│ COLA        │  [Caso] [Investigar] [Matriz] [Regla] [Informe]        │
│             │  ┌──────────────────────────────────────────────────┐  │
│ ● Alta 1    │  │ TIMELINE          lo que VOS confirmaste         │  │
│             │  │  10:05:12  inicio de un proceso     [EVIDENCIA]  │  │
│ ▸ A-0001    │  └──────────────────────────────────────────────────┘  │
│ PC-VENTAS-01│  ┌──────────────────────────────────────────────────┐  │
│ usuario.demo│  │ EDITOR            S2 · plantilla con huecos      │  │
│             │  │  DeviceProcessEvents                             │  │
│ ACTIVOS     │  │  | where ______ == "notepad.exe"                 │  │
│ PC-VENTAS-01│  ├──────────────────────────────────────────────────┤  │
│ usuario.demo│  │ RESULTADOS        62 filas · 31 ms               │  │
│ notepad.exe │  │  clic en una celda → pivotea por ese valor       │  │
└─────────────┴──┴──────────────────────────────────────────────────┴──┘
```

Cuatro cosas que no son decoración:

- **El andamiaje está siempre a la vista** (`T1/S2` arriba a la derecha). Saber
  en qué nivel de ayuda estás es parte del aprendizaje, y el editor arranca
  sembrado según ese nivel: S3 te da la query entera, S2 una plantilla con
  huecos, S1 solo la intención, S0 nada.
- **Las celdas son pivoteables.** Un clic **agrega** la cláusula `| where
  DeviceName == "PC-VENTAS-01"` en vez de reemplazar tu query: ves cómo se
  construye el filtro, que es exactamente el salto T1→T2.
- **El timeline lo escribís vos**, y cada hecho se marca como *evidencia*,
  *inferencia* o *supuesto*. El servidor no corrige: esa diferencia entre lo
  que creés y lo que pasó es lo que evalúa la rúbrica.
- **Los activos se descubren.** El panel lateral se llena con los hosts,
  cuentas y dominios que aparecen en *tus* resultados. No hay inventario
  regalado.

**Los eventos no salen del proceso de Python.** El navegador recibe el
metadato público del escenario y las filas de la query que escribiste, nada
más. Es el requisito de la frontera de aislamiento (SPEC §15.3): si la clave estuviera en el
DOM, estaría filtrada. Verificado volcando las tablas completas por HTTP
y buscando los campos de la clave en la respuesta cruda: cero.

Las cinco pestañas están habilitadas (Fase 9 completada): *Matriz* y
*Regla* se juegan también en terminal con `drill.py` y `detect.py`.

---

## Aprender KQL o SPL desde cero

No hace falta saber nada de SIEM para empezar.

```bash
python training/practice.py              # ver los 40 ejercicios
python training/practice.py T1-1 --s3    # query completa + explicación
python training/practice.py T1-1 --s2    # plantilla con huecos
python training/practice.py T1-1 --s1    # solo la intención
python training/practice.py T1-1 -q "DeviceProcessEvents | where ..."
```

Agregá `--spl` para trabajar en Splunk en vez de Sentinel.

El andamiaje baja a medida que progresás: **S3** te da la query explicada
línea por línea, **S2** una plantilla con huecos, **S1** solo la intención,
**S0** nada. Pedir ayuda queda registrado pero **no baja la nota** — penalizar
que pidas ayuda enseña a no pedirla, que es el hábito opuesto al que querés
en un SOC.

El verificador **ejecuta tu query** y compara el resultado, no el texto. Si
llegás por otro camino, vale igual.

| Nivel | Qué cubre |
|---|---|
| **T0** | Dónde vive cada dato: tablas, sourcetypes, nombres de campo |
| **T1** | `where` · `project` · `order by` · `summarize` · `distinct` · rangos de tiempo |
| **T2** | `join` y `bin()` — el umbral técnico de L2 |

---

## Modo campaña — el adversario reacciona

```bash
python campaign.py --start
python campaign.py -q "DeviceProcessEvents | where ..."
python campaign.py --close "aislé PC-VENTAS-01, deshabilité usuario.demo"
python campaign.py --timeline
```

A diferencia de un caso suelto, acá el adversario tiene un **objetivo** y
avanza cada vez que cerrás un turno. Pero no avanza en línea recta:
**reacciona a lo que contuviste**.

Ejemplo ilustrativo, con un adversario inventado (no es el de ningún
escenario): cada turno que contenés una cosa, él cambia de camino.

```
Turno 1  │ Aislás PC-VENTAS-01.
         │ → "Retoma el acceso desde un equipo que no habías mirado."
         ▼
Turno 2  │ Deshabilitás usuario.demo.
         │ → "Prueba con otra cuenta que ya tenía a mano."
         ▼
Turno 3  │ Bloqueás la IP 203.0.113.50.
         │ → "Cambia a otro destino de comunicación."
```

Cada reacción enseña algo distinto, y la campaña solo se detiene cuando el
alcance está realmente cerrado: hosts, **todas** las cuentas, y todo lo que
le permita volver. Entonces el adversario pierde el acceso y tiene que
empezar de cero — detectable desde el principio.

El post-mortem muestra lo que más duele: **el alcance real contra lo que
viste**. Qué hosts y qué cuentas estuvieron comprometidos sin que los
detectaras nunca.

Escribís el cierre en lenguaje natural. El motor entiende cómo se escribe un
informe de verdad: *"Investigué PC-VENTAS-01. Aislé el host"* cuenta, igual
que *"roté las credenciales"* o *"eliminé la persistencia"*.

---

## Entrenar criterio: la matriz de acción

```bash
python drill.py             # 10 señales
python drill.py --matrix    # la matriz de referencia
python drill.py --status    # tu progreso
```

Toda señal se evalúa en dos ejes: **confidence** (*¿es real?*) y **precisión**
(*¿cuánto benigno arrastro si actúo?*). De ahí sale la acción.

**Pero el drill no te da los niveles.** Te da la señal cruda y el contexto del
entorno; vos estimás los dos ejes con justificación, y recién después elegís.
Si te diera los niveles, la acción sale de leer una tabla sin saber seguridad.

Por eso los ejes pesan **60%** y la acción solo 20%: si estimaste bien, la
acción sale sola; si estimaste mal, acertarla fue suerte.

**La acción se juzga contra TUS estimaciones, no contra la clave.** Si
estimaste precisión baja y elegiste MONITOR, puntúa completo aunque la
referencia diga DETECT — tu acción es coherente con tu lectura. Lo que se
penaliza es la incoherencia interna.

Y hay una penalización desproporcionada: **BLOCK con confidence baja**. Es la
regla que gobierna todo — *control fuerte + evidencia débil = alto riesgo de
interrupción legítima*. Tirar producción abajo por un falso positivo le cuesta
al SOC su credibilidad, y la credibilidad es lo que te permite bloquear la
próxima vez.

---

## Ingeniería de detección: el ciclo Sigma

```bash
python detect.py                      # el briefing
python detect.py --new mi-regla       # crear una regla
python detect.py --test <archivo>     # ejecución doble: TP y FP
python detect.py --compiled <archivo> # el KQL/SPL que produce
```

Escribís la regla en **Sigma** — el formato agnóstico del backend — y se
compila al stack de tu lab. Es el mismo principio que usan los escenarios:
se escribe una vez, corre en los dos.

**La ejecución doble es el núcleo.** Tu regla se mide contra dos datasets:

Ejemplo ilustrativo, con una regla inventada (no es de ningún escenario):

```
Dataset del escenario :    1 hits  →  1 TP  ✅
Corpus benigno (7d)   :   21 hits  →  21 FP  ❌

❌ INDESPLEGABLE con 21 falsos positivos.
   Nadie mira esta alerta al tercer día.

Top fuentes de falsos positivos:
     9 × updater.exe   acmetool.exe /sync C:\Program Files\Acme\tools\sync.cfg
     7 × backup.exe    acmetool.exe /sync C:\Scripts\nightly.cfg
```

Una regla probada solo contra el ataque **siempre parece perfecta**. El
corpus benigno — miles de eventos de una semana de trabajo normal — es el
que enseña.

El ciclo, con números inventados:

| Intento | TP | FP | |
|---|---:|---:|---|
| Cualquier `acmetool.exe` *(la intuición)* | 1 | 157 | detecta, pero ahogada en ruido |
| `acmetool.exe` lanzado por un proceso de usuario *(relación padre-hijo)* | 1 | 21 | detecta, indesplegable |
| **+ una condición sobre la intención** | 1 | 0 | ✅ desplegable |

El salto que importa es el último: dejar de describir la **relación**
padre-hijo y empezar a exigir **intención**. "Un proceso lanza otro"
describe el comportamiento normal de cualquier oficina.

Un buen corpus tiene el señuelo que hace difícil la regla: actividad
**legítima** que se parece a lo que querés detectar. Sin eso, una regla
frágil daría 0 FP y parecería buena.

---

## Escalado a IR

```bash
python escalate.py             # 10 casos de decisión
python escalate.py --criteria  # los criterios
python escalate.py --handoff   # plantilla de handoff
```

Dos habilidades separadas: **decidir** si escala, y **armar el paquete** si
escala.

**El umbral importa en las dos direcciones.** Escalar de más quema al equipo
de IR — al tercer falso escalado dejan de atenderte rápido, y eso te cuesta
el escalado que sí importaba. Escalar de menos deja un incidente corriendo.

Por eso **4 de los 10 casos NO escalan**, y los criterios incluyen una lista
explícita de qué *no* justifica escalar: un host contenido, la severidad que
puso el EDR, no conocer la familia de malware, volumen de alertas, o tu propia
incertidumbre.

La justificación pesa más que el sí/no (25 vs 15): acertar sin justificar
contra criterios fue suerte, y la próxima acertás por la razón equivocada.

Para el handoff hay un solo criterio: **¿IR puede arrancar sin preguntarte
nada?** La sección que más lo distingue es la de **lo no hecho, con el
porqué** — un *"svc_demo NO deshabilitada: rompería los backups, requiere
decisión de IR"* le ahorra a IR quince minutos y una decisión a ciegas.

---

## Tiempo real: cuando el reloj es el recurso

```bash
python realtime.py --start
python realtime.py -q "tu query"            # −2 min
python realtime.py --contain PC-VENTAS-01   # −5 min
python realtime.py --finish                 # post-mortem
```

En `campaign` el recurso son los turnos: el adversario espera a que cierres.
Acá el recurso es el **tiempo**, y el adversario avanza con el reloj.

El reloj es simulado: **pensar no cuesta, actuar sí.** Si fuera reloj de
pared, el ejercicio premiaría escribir rápido en vez de elegir bien la
query, y castigaría a quien lee la documentación.

Lo que enseña (ejemplo ilustrativo, con un adversario inventado):

| Contenés PC-VENTAS-01 en… | Resultado |
|---|---|
| **minuto 7** | nunca roba la cuenta de servicio, nunca llega a un segundo equipo, nunca exfiltra |
| **minuto 60** | no detiene nada — ya tiene todo |

El mismo acto, resultados opuestos. Y el post-mortem te dice algo que
ningún otro modo puede: **en qué se te fue el tiempo**.

```
report              15 min  █████████████████ 68%
contain_host         5 min  ██████ 23%
query                2 min  ██ 9%

· Gastaste más tiempo conteniendo que investigando. Contener de más
  también tiene costo: cada host aislado es alguien que no puede trabajar.
```

---

## De CTI a control medible

```bash
python cti.py                # el reporte y sus TTPs
python cti.py --work         # decidir el control de cada uno
python cti.py --review       # tus decisiones vs. la referencia
```

El techo de la pista de detección. No hay escenario ni dataset: la entrada
es un **reporte de amenaza real**, verificado contra su fuente (el reporte
no se nombra acá para no adelantarte las respuestas), y la salida son
controles.

Para cada TTP decidís **DETECTION / BLOCK / HUNT / MONITOR**, lo justificás,
y escribís la Sigma de lo que elegiste detectar.

Tres ideas que el ejercicio enseña y que no son obvias (ejemplos
genéricos, no del reporte):

- **Una falla vieja con parche no es una regla.** Se parchea. Y si no
  tenés telemetría en esa parte de la red, el control es cobertura, no
  detección.
- **Credenciales en texto plano en un archivo es un HUNT.** El problema ya
  existe en tu entorno, independiente de cualquier atacante.
- **Bloquear el primer eslabón vale más que detectar los 20 siguientes**,
  si ese eslabón no lo necesita nadie en tu organización.

El review detecta **sesgos sistemáticos**: si pusiste 12 BLOCK no "fallaste
9 veces", tenés un sesgo — y no presupuestaste qué rompe cada bloqueo.

---

## Entrevista técnica

```bash
python interview.py --full      # ronda de 5
python interview.py --rubric    # qué se evalúa
```

Esto entrena una habilidad **distinta** de todo el resto: el simulador te
evalúa por lo que escribís con tiempo; una entrevista te pone una alerta en
pantalla y pregunta *"¿qué hacés primero?"*.

Dos reglas que hacen al ejercicio: **se responde de una sola pasada, sin
editar**, y la respuesta modelo aparece recién después. El feedback es sobre
**cómo comunicaste**, no sobre si acertaste:

| | |
|---:|---|
| 30% | ¿Empezaste por el triage o te fuiste al detalle técnico? |
| 25% | ¿Dijiste qué información te falta en vez de inventar? |
| 25% | ¿Tu respuesta se entiende para alguien que no vio la alerta? |
| 20% | ¿Reconociste lo que no sabés sin sonar inseguro? |

Hay **preguntas trampa** que no miden conocimiento: *"¿qué experiencia tenés
con CrowdStrike Falcon?"* (asumí que ninguna) mide si inflás el CV. Un "sí,
algo toqué" vago es peor que un "no" claro con lo transferible explicado.

---

## Cuando te trabás: el puente

```bash
python bridge.py --stuck            # en qué te trabaste esta sesión
python bridge.py --gate L2          # ¿podés abrir un escenario L2?
```

Si una query falla por un operador que no tenés, el simulador te ofrece el
ejercicio puntual — en el dataset de juguete, sin tocar el incidente:

```
Operador no soportado: 'union'
   No se pueden unir tablas. Consultá una tabla por vez.

── Puente a la pista de herramientas ──
  Querés correlacionar dos fuentes. Eso es `join`, y es el umbral de L2.
      python training/practice.py T2-2
```

El mapeo error→ejercicio es **código determinista**, no criterio mío: un
error de `join` siempre manda al ejercicio de `join`, y está verificado
produciendo los errores con el motor real.

Y al revés: T1 completo desbloquea el andamiaje S2, y **T2 se exige para los
escenarios L2** — un L2 sin `join` es injugable, porque el alcance se
descubre correlacionando.

---

## Tu progreso

```bash
python progress.py              # el panel
python progress.py --next       # qué conviene ahora
```

No hay puntaje acumulado a propósito. Lo que importa son las **señales**:

```
Alcance real                 █████·············   6/20 (20%)  ← bajo
Rigor epistémico             ████··············   2/10 (10%)  ← bajo

Cobertura MITRE evidenciada  (valores de ejemplo)
  Con evidencia (3): T1197, T1218.005, T1553.005
  SIN respaldo  (1): T1124  ← resta

Brecha de auto-evaluación
  Te marcaste 6/8 (75%)  ·  real 52/100
  Brecha: +23 puntos  →  sobre-confianza
```

Tres decisiones de diseño que importan:

- **Un hueco exige dos casos.** Un caso malo es ruido. Con uno se dice
  "bajo"; con dos seguidos, "hueco sostenido".
- **El andamiaje baja por soltura, no por nota.** Diez `where` sin un typo
  no es soltura: es repetir lo que ya sabés. Pivotear sin ayuda es condición
  necesaria.
- **El sesgo no baja la dificultad.** Fallar en identity te trae *más*
  identity, no escenarios más fáciles. Bajar la dificultad ante un hueco lo
  deja intacto.

---

## Cómo te evalúa

Hay **tres caminos de evaluación** que conviven sin pisarse:

1. **Automático** — el botón *Finalizar y evaluar* de la consola:
   `engine/evaluator/scoring.py` calcula las 8 dimensiones
   determinísticamente contra `answer-key.yaml` (calibrado contra un caso
   evaluado también a mano por un humano), y un LLM gratis
   redacta solo la prosa, validada campo a campo — con fallback 100%
   funcional sin red.
2. **Subagente** — le pedís a Claude **"cerrá SC-001 y evaluame"**: se
   lanza un **subagente evaluador con contexto limpio**, el único que
   puede leer `answer-key.yaml` en una conversación con Claude —
   leerlo él contaminaría el resto de la sesión
   (frontera SPEC §4.2.5).
3. **Exportar** — el botón *Exportar para evaluación* arma un paquete
   (informe + clave + rúbrica + instrucciones) para pegar en claude.ai
   gratis, sin Claude Code ni API. Es el único lugar donde la clave sale
   a propósito, y está gateado por el informe ya finalizado.

**Ocho dimensiones** ([rubrics/L2.yaml](rubrics/L2.yaml)), versionadas y
auditables — podés discutir la nota citando la rúbrica, y el debate vuelve
al evaluador.

| Dimensión | Peso |
|---|---:|
| Completitud de la cadena | 20% |
| Alcance real | 20% |
| Calidad de la investigación | 15% |
| Decisión y escalado | 15% |
| Falsos negativos *(penaliza desproporcionadamente)* | 15% |
| Rigor epistémico *(evidencia vs. inferencia)* | 8% |
| Fidelidad de proceso *(siguió el playbook)* | 4% |
| Documentación | 3% |

Reglas que gobiernan la nota:

- **Se evalúa el razonamiento, no la coincidencia con la solución.** Otro
  camino que llega al mismo alcance con evidencia sólida puntúa igual.
- **Toda afirmación factual sin cita de evento es inferencia.** Si está
  redactada como hecho, resta.
- **MITRE solo donde hay evidencia.** Etiquetar una técnica que ningún evento
  sostiene resta, no suma.
- **Pedir ayuda no baja la nota.** Penalizarlo enseña a no pedirla.
- **Cada punto perdido se explica** con el evento que lo probaba y la query
  que lo habría encontrado.

Antes de la evaluación te auto-evaluás contra el checklist de 8 ítems. **La
brecha entre lo que creés que hiciste y lo que hiciste es el dato más
valioso**: marcar "sí" en algo que no hiciste es sobre-confianza, y eso es
peor que no haberlo hecho — porque no vas a volver a revisarlo.

---

## Tu profesor de IA

El botón **Profesor** (arriba a la derecha, en la consola) abre un chat
con un profesor que conoce el material del lab:

- **RAG sobre el material**: 63 documentos en 6 categorías — MITRE
  ATTCK, patrones KQL/SPL, errores típicos de analistas, ingeniería de
  detección, escalado y referencia de telemetría
  (`training/teacher-knowledge.yaml`).
- **Tres proveedores gratis con fallback en cadena**: Groq (primario),
  Gemini Flash (secundario), OpenRouter (colchón). Las keys se pegan en
  *Opciones*, se guardan en tu `progress/` (gitignored, permisos
  restringidos) y jamás se muestran completas.
- **La clave de ningún escenario entra nunca en su contexto** — la
  misma frontera de aislamiento del motor SIEM (SPEC §4.2), con el blindaje contra prompt injection como
  segunda capa, no como defensa principal.

**Enseña, no pone nota.** Evaluar es trabajo del evaluador (arriba);
el profesor te explica, te sugiere qué practicar y cuando preguntás
"cómo voy" usa tus señales de progreso — sin tocar tu nota. Después de
cerrar un caso te avisa una sola vez si detectó algo para reforzar.

---

## Ver el motor funcionando

```bash
python engine/query/demo.py kql
python engine/query/demo.py spl
```

Una investigación de ejemplo sobre datos ficticios de prueba (no es ninguno
de los escenarios jugables), en los dos lenguajes. Una de sus consultas:

```
DeviceNetworkEvents
| where RemoteIP == "203.0.113.77"
| summarize count() by bin(Timestamp, 1m)

Timestamp            | count_
---------------------+-------
2027-06-01T09:24:00Z | 1
2027-06-01T09:25:00Z | 1
...
```

Una conexión por minuto exacto, ocho minutos seguidos. Eso es beaconing, y sin
`bin()` no se ve.

---

## Cómo funciona el formato neutral

Un escenario se escribe **una sola vez**, en formato agnóstico del SIEM:

```yaml
- id: toy-0001
  type: process_creation
  host: PC-VENTAS-01
  parent:  { image: "...\\explorer.exe" }
  process: { image: "...\\notepad.exe", cmdline: "notepad.exe notas.txt" }
```

Y se proyecta al stack que el usuario eligió:

**KQL (Sentinel / Defender XDR)**
```
DeviceProcessEvents
  InitiatingProcessFileName = explorer.exe
  FileName                  = notepad.exe
  ProcessCommandLine        = ...
```

**SPL (Splunk)**
```
index=endpoint sourcetype="Sysmon:ProcessCreate"
  ParentImage = ...\explorer.exe
  Image       = ...\notepad.exe
  CommandLine = ...
```

Todo el conocimiento de esquema vive en [schema/mappings/](schema/mappings/).
Nunca se repite en el código.

---

## Estructura

```
schema/          formato neutral + mapeos por stack
scenarios/       escenarios (ver ISOLATION.md — frontera de seguridad)
console/         la consola web (servidor stdlib + una página)
engine/
  renderer/      neutral → KQL/SPL
  query/         lexer, parsers, ejecutor
  sigma/         compilador Sigma + medición TP/FP
  campaign/      adversario que reacciona por turnos
  realtime/      el reloj del escenario
  bridge/        puente escenario ↔ herramienta
  progress/      huecos, sesgo y andamiaje
  portfolio/     writeup y notebook publicables
  evaluator/     scoring determinístico + prosa + export a claude.ai
  teacher*.py    profesor de IA: cliente multi-proveedor + RAG + orquestación
training/        KQL/SPL desde cero, drills, escalado, entrevista
detection/       ejercicios Sigma y de CTI→control
benign-corpus/   actividad normal, para medir falsos positivos
rubrics/         criterios de evaluación versionados
templates/       plantillas de informe e handoff
portfolio/       artefactos publicables (se llenan al cerrar casos; local)
progress/        tracking privado (local)
```

### Todos los comandos

```bash
python console/server.py        # la consola (todo en un lugar)

python play.py                  # investigar SC-001 en terminal
python close.py                 # cerrar, auto-evaluarse y publicar
python campaign.py --start      # el adversario reacciona por turnos
python realtime.py --start      # el reloj es el recurso

python training/practice.py     # aprender KQL/SPL desde cero
python drill.py                 # matriz de acción
python escalate.py              # escalado a IR
python detect.py                # ciclo Sigma
python cti.py                   # de reporte de amenaza a control
python interview.py --full      # entrevista técnica

python bridge.py --stuck        # en qué me trabé
python progress.py              # mis huecos
```

---

## El portfolio se llena solo

```bash
python close.py --publish
```

Principio de diseño del portafolio: **nada se construye aparte para el
portfolio.** Cada cierre emite dos salidas — la evaluación privada (tus
huecos, tu brecha de auto-evaluación) y el **artefacto público**: tu trabajo,
sin las notas del ejercicio.

```
portfolio/brian/writeups/SC-001-writeup.md
portfolio/brian/hunting-notebooks/SC-001-hunting.md
```

El writeup declara que el entorno es ficticio y **cita las fuentes reales**
— sin eso parece un caso inventado. El notebook conserva tus queries en
orden, errores de sintaxis incluidos: muestran el proceso real, no una
versión pulida.

Si una sección quedó vacía, se marca como **borrador** y dice cuál. Una
sección en blanco en un writeup público sugiere que no la trabajaste, y
*Gaps y siguientes pasos* es justo la que un entrevistador va a leer.

---

## Configuración

[`lab.config.yaml`](lab.config.yaml) define tu lab: stack (`kql`/`spl`), modo de
juego (`cases`/`campaign`/`realtime`), nivel (`L1`/`L2`) y cuánta ayuda recibís
al escribir queries.

Un usuario sin experiencia en SIEM arranca en `tool_track: T0`,
`query_scaffold: S3` — recibe la query completa explicada y va bajando el
andamiaje a medida que progresa.

---

## Uso y condiciones

Este proyecto se publica para que **cualquiera pueda usarlo**: clonalo,
corralo y usalo para aprender, o para enseñar gratis, análisis SOC.

**Podés hacer contenido con él:** videos, streams o artículos mostrando el
proyecto, aunque tu canal gane por visualizaciones, siempre que menciones
al autor y enlaces este repositorio.

**No está permitido modificarlo, redistribuirlo, reutilizarlo ni lucrar
con él** sin permiso del autor: sin versiones derivadas, sin copias en otros
sitios, sin venta, sin cursos o servicios pagos basados en él (tampoco
vender explicaciones de lo que acá es gratis) ni inclusión en productos
comerciales.

El texto completo está en [LICENSE](LICENSE).
