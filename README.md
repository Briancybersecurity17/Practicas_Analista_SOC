# Simulador de entrenamiento SOC (de L1 a L2)

**Español** · [English](README.en.md)

Este es un simulador para practicar el trabajo de analista de seguridad
(SOC): recibís alertas, investigás escribiendo queries reales de SIEM (KQL
o SPL), decidís si contenés o escalás, y te evalúan contra una rúbrica
explícita de nivel L2.

**No es un curso ni un quiz. Es una práctica con consecuencias:** si te
quedás corto en el alcance, el caso no queda cerrado de verdad.

Palabras que van a aparecer mucho, por si arrancás de cero:

- **SOC** = el equipo de seguridad que mira alertas las 24 horas. Vos sos
  el analista de ese equipo.
- **SIEM** = el sistema donde se juntan todos los logs de la empresa y
  donde preguntás cosas con queries (consultas). KQL es el lenguaje de
  Microsoft Sentinel/Defender; SPL es el de Splunk. Elegís el que quieras
  y podés cambiar después.
- **Nivel L1 y L2** = los dos niveles de exigencia. **L1** es básico:
  *"¿es malicioso esto?"*. **L2** es el de verdad: *"¿cuál es el alcance
  de este ataque y cómo lo cierro?"* — ahí hay que pivotear, correlacionar
  y decidir.

---

## Cómo se juega

**Todo se juega desde la app.** La app corre en el navegador de tu PC y
también en tu celular, instalada como una app más. Ahí mirás alertas,
escribís queries, contestás, te evalúan: todo con toques y teclado.

**La terminal sirve para una sola cosa: arrancar la app.** Después no la
necesitás para jugar. (Si te interesa el código, casi todas las
herramientas tienen además su versión de terminal, pero no hace falta
usarlas para jugar.)

### Instalar en la PC (una vez)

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

6. **Arrancá la app:**

   ```bash
   python console/server.py
   ```

   Cuando aparezca `http://127.0.0.1:8099`, abrí esa dirección en tu
   navegador y **ahí jugás**: todo el resto se hace con clicks adentro de
   la app. Dejá la ventana negra abierta mientras jugás: es el motor de
   la app, si la cerrás se apaga. Para apagarla, `Ctrl+C` en esa ventana.

**Las veces siguientes:** abrí una terminal dentro de la carpeta
`Practicas_Analista_SOC` (paso 3), repetí solo el paso 6 y listo.

> ¿Bajaste el proyecto con el botón verde **Code → Download ZIP** en vez de
> Git? También anda (descomprimilo y seguí desde el paso 3, dentro de la
> carpeta descomprimida), pero esa copia **no se actualiza desde la app**:
> para tener la versión nueva hay que volver a bajarla.

### En el celular

La app también corre en un teléfono o tablet (Termux + Chrome, sin
internet), instalada como una app más y en pantalla completa: guía paso a
paso, pensada para quien nunca usó una terminal, en [ANDROID.md](ANDROID.md).

**Actualizar:** al abrir la app, si hay una versión nueva te lo avisa y la
actualizás con un toque en «Actualizar», sin abrir la terminal (con
`git pull` en la carpeta del proyecto también funciona).

### ¿Necesito API keys o internet?

**No.** El simulador arranca y se juega completo sin internet, sin cuentas
y sin pagar nada: todo son archivos locales.

La **única** cosa que usa API keys es opcional: el **Profesor de IA**
(ver más abajo). Si no lo usás, no necesitás ninguna key.

---

## Por qué existe

Hoy sobran recursos para aprender a atacar y faltan para practicar la
defensa. Y montar un laboratorio de Blue Team de verdad (SIEM, endpoints,
una organización con alertas) suele ser caro, y para mucha gente
directamente inaccesible.

Empecé este proyecto para entrenarme y conseguir mi primera oportunidad
como analista SOC. En el camino se convirtió en algo que también le puede
servir a otros:

- a quien ya estudió ciberseguridad y necesita **practicar el lado
  defensivo** con casos que se parezcan al trabajo real;
- a quien quiere **entrar como analista SOC** y necesita aprender KQL o
  SPL investigando, no solo leyendo;
- y a quien **arranca de cero**: el camino de entrenamiento empieza por lo
  básico y la app te da la query completa explicada hasta que ya no la
  necesitás. Eso sí, con honestidad: **esto no reemplaza un curso inicial
  de redes**. Si nunca tocaste redes, conviene primero hacer el de Cisco
  NetAcad *(Path de analista jr de ciberseguridad)*, que explica bien lo
  básico — qué es una IP, un puerto, cómo viaja un paquete — cosas que acá
  no se enseñan: el proyecto arranca ya en el análisis.

Cuesta prácticamente nada: corre en una notebook humilde o en un celular,
sin internet, sin cuentas y sin pagar ningún servicio. La idea es dar una
mano a todos por igual.

---

## Qué hay adentro de la app

El menú principal tiene esto:

| En el menú | Qué es |
|---|---|
| **01 · Entrenamiento** | Empezás desde cero: qué es una query, cómo se filtra, cómo se pivotea. 40 ejercicios con ayuda que baja a medida que aprendés. |
| **02 · Analizar alertas** | Los casos: un incidente real (ficticio) con telemetría, para investigar y cerrar con informe. |
| **03 · Aprende a detectar ataques** | Fichas de ataques reales con práctica guiada, para armar criterio de detección. |
| **04 · Organización ACME** | La empresa entera sin caso puntual: dispositivos, logs, intel y correo, para jugar con las herramientas. |
| **06 · Entrevista técnica** | Un simulacro: alerta en pantalla, contestás sin editar y se evalúa cómo la comunicaste. |
| **05 · Opciones** | Tu progreso, transferirlo entre PC y celular, y las API keys del profesor. |
| **Profesor** (arriba a la derecha) | Un chat con un profesor IA que conoce el material y no pone nota. |

Y adentro de cada caso tenés las pestañas **Caso · Investigar · Matriz
acción · Regla · Informe**.

---

## Los 6 casos jugables

Hay **seis escenarios completos**, del SC-001 al SC-006. Cada uno arranca
con una alerta en tu cola y termina con un informe cerrado.

**Están basados en hechos reales:** cada uno se modeló sobre informes de
incidentes publicados por investigadores de verdad (The DFIR Report,
SensePost, Unit 42 de Palo Alto, Microsoft, MITRE ATT&CK — el catálogo
público de técnicas de ataque). Las fuentes exactas no se citan acá para
no adelantarte la respuesta.

Y en criollo, qué es cada uno:

| Caso | De qué se trata |
|---|---|
| **SC-001 — Macro de Office a C2** | Alguien abre un archivo de Word y desde ahí el atacante toma control de la máquina (C2 = el servidor desde donde manda órdenes). |
| **SC-002 — Web shell en Linux** | Un servidor web queda con una puerta trasera escondida en un archivo. |
| **SC-003 — Kerberoasting** | Un atacante le saca contraseñas a Kerberos (el sistema de credenciales de Windows) pidiendo tickets de a montón. |
| **SC-004 — AiTM → BEC en Microsoft 365** | Te roban la sesión de correo (AiTM = el atacante se mete en medio del login) y después usan tu cuenta para timpear a la empresa. |
| **SC-005 — Spyware dirigido** | Malware espía apuntado a una persona o empresa en particular. |
| **SC-006 — SSRF → ransomware** | Un hueco en una web deja al atacante adentro de la red interna, y eso termina en cifrado de ransomware. |

Son **35 alertas en total** y 6 de ellas son casos completos (los de arriba)
y 29 de monitoreo para practicar.

El primero:

**SC-001 — Macro de Office a C2.** Tiene **1628 eventos**, y casi todos
son actividad normal de una empresa: sólo una parte chiquita es la
malicia. Ese es el punto — no vas a encontrar nada mirando de reojo.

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

## Cómo se investiga un caso

> **Para llegar acá hay que terminar el camino primero:** los 7 exámenes
> de módulo (70%) y el examen final. Nadie ve una alerta antes de poder
> responderla.

Cuando tomás un caso, la app se parece a esto:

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

- **El andamiaje está siempre a la vista** (`T1/S2` arriba a la derecha).
  Saber en qué nivel de ayuda estás es parte del aprendizaje, y el editor
  arranca sembrado según ese nivel: S3 te da la query entera, S2 una
  plantilla con huecos, S1 solo la intención, S0 nada.
- **Las celdas son pivoteables.** Un clic **agrega** la cláusula `| where
  DeviceName == "PC-VENTAS-01"` en vez de reemplazar tu query: ves cómo
  se construye el filtro, que es exactamente el salto T1→T2.
- **El timeline lo escribís vos**, y cada hecho se marca como *evidencia*,
  *inferencia* o *supuesto*. El servidor no corrige: esa diferencia entre
  lo que creés y lo que pasó es lo que evalúa la rúbrica.
- **Los activos se descubren.** El panel lateral se llena con los hosts,
  cuentas y dominios que aparecen en *tus* resultados. No hay inventario
  regalado.

**Nadie puede hacer trampa leyendo el código de la página.** El navegador
recibe sólo el metadato público del escenario y las filas que devolvió
*la query que vos escribiste*: los datos crudos y la clave de la
respuesta nunca viajan. Si los eventos estuvieran escondidos en la página,
cualquiera los leería con F12 y el ejercicio no serviría para nada.

---

## Aprender a escribir queries desde cero

No hace falta saber nada de SIEM para empezar. Todo está en **Menú →
01 Entrenamiento**: 40 ejercicios que arrancan por lo básico y suben.

El andamiaje baja a medida que progresás: **S3** te da la query explicada
línea por línea, **S2** una plantilla con huecos, **S1** solo la
intención, **S0** nada. Pedir ayuda queda registrado pero **no baja la
nota** — penalizar que pidas ayuda enseña a no pedirla, que es el hábito
opuesto al que querés en un SOC.

El verificador **ejecuta tu query** y compara el resultado, no el texto.
Si llegás por otro camino, vale igual.

| Nivel | Qué cubre |
|---|---|
| **T0** | Dónde vive cada dato: tablas, sourcetypes, nombres de campo |
| **T1** | `where` · `project` · `order by` · `summarize` · `distinct` · rangos de tiempo |
| **T2** | `join` y `bin()` — el umbral técnico de L2 |

---

## Entrenar criterio: la matriz de acción

En la pestaña **Matriz acción** de cada caso (y en los drills del
entrenamiento) te dan **10 señales** para juzgar, y cada una se evalúa en
dos ejes: **confidence** (*¿es real?*) y **precisión** (*¿cuánto benigno
arrastró si actúo?*). De ahí sale la acción.

**Pero el drill no te da los niveles.** Te da la señal cruda y el contexto
del entorno; vos estimás los dos ejes con justificación, y recién después
elegís. Si te diera los niveles, la acción sale de leer una tabla sin
saber seguridad.

Por eso los ejes pesan **60%** y la acción solo 20%: si estimaste bien,
la acción sale sola; si estimaste mal, acertarla fue suerte.

**La acción se juzga contra TUS estimaciones, no contra la clave.** Si
estimaste precisión baja y elegiste MONITOR, puntúa completo aunque la
referencia diga DETECT — tu acción es coherente con tu lectura. Lo que se
penaliza es la incoherencia interna.

Y hay una penalización desproporcionada: **BLOCK con confidence baja**. Es
la regla que gobierna todo — *control fuerte + evidencia débil = alto
riesgo de interrupción legítima*. Tirar producción abajo por un falso
positivo le cuesta al SOC su credibilidad, y la credibilidad es lo que te
permite bloquear la próxima vez.

---

## Ingeniería de detección: el ciclo Sigma

En **Menú → 03 Aprende a detectar ataques** y en la pestaña **Regla** de
cada caso escribís reglas en **Sigma** — un formato que no pertenece a
ningún SIEM — y la app la compila al stack que elegiste (KQL o SPL). Es
el mismo principio que usan los escenarios: se escribe una vez, corre en
los dos.

**La ejecución doble es el núcleo.** Tu regla se mide contra dos datasets
(TP = aciertos, la regla detectó el ataque; FP = falsos positivos, alertas
que resultaron no ser nada):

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

**IR** es el equipo de incidentes: los que llegan cuando el caso se pone
serio. (**EDR** es el sistema que mira los equipos y bloquea amenazas:
siempre lo tenés del lado tuyo.) Acá entrenás dos habilidades separadas:
**decidir** si escala, y **armar el paquete** si escala. Son 11 casos de
decisión, adentro del entrenamiento.

**El umbral importa en las dos direcciones.** Escalar de más quema al
equipo de IR — al tercer falso escalado dejan de atenderte rápido, y eso
te cuesta el escalado que sí importaba. Escalar de menos deja un incidente
corriendo.

Por eso **5 de los 11 casos NO escalan**, y los criterios incluyen una
lista explícita de qué *no* justifica escalar: un host contenido, la
severidad que puso el EDR, no conocer la familia de malware, volumen de
alertas, o tu propia incertidumbre.

La justificación pesa más que el sí/no (25 vs 15): acertar sin justificar
contra criterios fue suerte, y la próxima acertás por la razón equivocada.

Para el *handoff* —el paquete escrito que le pasás a IR— hay un solo
criterio: **¿IR puede arrancar sin preguntarte nada?** La sección que más
lo distingue es la de **lo no hecho, con el porqué** — un *"svc_demo NO
deshabilitada: rompería los backups, requiere decisión de IR"* le ahorra a
IR quince minutos y una decisión a ciegas.

---

## Entrevista técnica

En **Menú → 06 Entrevista técnica** entrenás una habilidad **distinta** de
todo lo demás: el simulador te evalúa por lo que escribís con tiempo; una
entrevista te pone una alerta en pantalla y pregunta *"¿qué hacés
primero?"*.

Dos reglas que hacen al ejercicio: **se responde de una sola pasada, sin
editar**, y la respuesta modelo aparece recién después. El feedback es
sobre **cómo comunicaste**, no sobre si acertaste (acá *triage* es la
primera mirada: ¿es real esto y qué tan gordo es?):

| | |
|---:|---|
| 30% | ¿Empezaste por el triage o te fuiste al detalle técnico? |
| 25% | ¿Dijiste qué información te falta en vez de inventar? |
| 25% | ¿Tu respuesta se entiende para alguien que no vio la alerta? |
| 20% | ¿Reconociste lo que no sabés sin sonar inseguro? |

Hay **preguntas trampa** que no miden conocimiento: *"¿qué experiencia
tenés con CrowdStrike Falcon?"* (asumí que ninguna) mide si inflás el CV.
Un "sí, algo toqué" vago es peor que un "no" claro con lo transferible
explicado.

---

## Cuando te trabás

Si una query falla por un operador que no tenés, la app te ofrece el
ejercicio puntual — en el dataset de juguete, sin tocar el incidente:

```
Operador no soportado: 'union'
   No se pueden unir tablas. Consultá una tabla por vez.

── Puente a la pista de herramientas ──
  Querés correlacionar dos fuentes. Eso es `join`, y es el umbral de L2.
      Ejercicio T2-2
```

El mapeo error→ejercicio es **código determinista**, no criterio mío: un
error de `join` siempre manda al ejercicio de `join`.

Y al revés: T1 completo desbloquea el andamiaje S2, y **T2 se exige para
los escenarios L2** — un L2 sin `join` es injugable, porque el alcance se
descubre correlacionando.

---

## Tu progreso

En **Opciones → Progreso** ves tu panel. No hay puntaje acumulado a
propósito. Lo que importa son las **señales**:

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
- **El andamiaje baja por soltura, no por nota.** Diez `where` sin un
  typo no es soltura: es repetir lo que ya sabés. Pivotear sin ayuda es
  condición necesaria.
- **El sesgo no baja la dificultad.** Fallar en identity te trae *más*
  identity, no escenarios más fáciles. Bajar la dificultad ante un hueco
  lo deja intacto.

Tu progreso vive en tu carpeta (`progress/<usuario>/`), es tuyo y no sale
del equipo. Y podés **llevarlo de la PC al celular** con el botón
*Exportar/Importar progreso* de Opciones: un ZIP que te bajás en una
máquina y cargás en la otra.

---

## Cómo te evalúa

Hay **tres caminos de evaluación** que conviven sin pisarse:

1. **El botón *Finalizar y evaluar*** de la consola: la nota sale de
   calcular las 8 dimensiones contra la clave de respuesta (calibrada
   contra un caso evaluado también a mano por un humano), y un modelo de
   IA (gratis) redacta solo la prosa, validada campo a campo — con
   fallback 100% funcional sin red.
2. **Pedirle a Claude "cerrá SC-001 y evaluame":** se lanza un subagente
   evaluador con contexto limpio, el único que puede leer la clave de
   respuesta — si la leyera él en medio de la conversación, el resto
   quedaría contaminado y el ejercicio perdería sentido.
3. **El botón *Exportar para evaluación*** arma un paquete (informe +
   clave + rúbrica + instrucciones) para pegar en claude.ai gratis, sin
   Claude Code ni API. Es el único lugar donde la clave sale a propósito,
   y está gateado por el informe ya finalizado.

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
- **MITRE solo donde hay evidencia.** Etiquetar una técnica que ningún
  evento sostiene resta, no suma.
- **Pedir ayuda no baja la nota.** Penalizarlo enseña a no pedirla.
- **Cada punto perdido se explica** con el evento que lo probaba y la
  query que lo habría encontrado.

Antes de la evaluación te auto-evaluás contra el checklist de 8 ítems. **La
brecha entre lo que creés que hiciste y lo que hiciste es el dato más
valioso**: marcar "sí" en algo que no hiciste es sobre-confianza, y eso es
peor que no haberlo hecho — porque no vas a volver a revisarlo.

---

## Tu profesor de IA

> **Está en fase de pruebas.** Todavía no lo tenemos 100% testeado: si
> algo falla o se ve raro, avisame (el contacto está en *Estado del
> proyecto*, más abajo).

El botón **Profesor** está **sólo en la pantalla de análisis, es decir
cuando abriste una alerta y estás investigando** (arriba a la derecha).
No aparece en el menú principal ni en el entrenamiento: el profesor está
pensado para darte una mano mientras trabajás en un caso. Abre un chat
con un profesor que conoce el material del lab:

- **El material a mano para responder**: 63 documentos en 6 categorías —
  MITRE ATTCK, patrones KQL/SPL, errores típicos de analistas, ingeniería
  de detección, escalado y referencia de telemetría
  (`training/teacher-knowledge.yaml`). Antes de contestar, busca en ese
  material y responde de ahí (eso es RAG), no de memoria.
- **Proveedores gratis con fallback en cadena**: Groq (primario), Gemini
  Flash (secundario), OpenRouter (colchón) y Anthropic como opción más.
  **Son opcionales:** las keys se pegan en *Opciones → API keys*, se
  guardan en tu `progress/` (gitignored, permisos restringidos), jamás se
  muestran completas y **no viajan cuando exportás tu progreso**. Sin
  keys, el simulador entero funciona igual; sólo el chat del profesor se
  queda sin respuesta.
- **La clave de ningún escenario entra nunca en su contexto** — el
  profesor recibe material de estudio, no las respuestas de los casos, con
  el blindaje contra prompt injection como segunda capa, no como defensa
  principal.

**Enseña, no pone nota.** Evaluar es trabajo del evaluador (arriba); el
profesor te explica, te sugiere qué practicar y cuando preguntás "cómo
voy" usa tus señales de progreso — sin tocar tu nota. Después de cerrar
un caso te avisa una sola vez si detectó algo para reforzar.

---

## Próximamente en la app: Campaña — el adversario reacciona

Hoy los casos se juegan de a uno: llegás, investigás, cerrás. **La
campaña es el siguiente paso, y se va a poder jugar desde la app igual que
el resto — en la PC y en el celular.** La idea es así:

A diferencia de un caso suelto, en campaña el adversario tiene un
**objetivo** y avanza cada vez que cerrás un turno. Pero no avanza en
línea recta: **reacciona a lo que contuviste**.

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
alcance está realmente cerrado: hosts, **todas** las cuentas, y todo lo
que le permita volver. Entonces el adversario pierde el acceso y tiene que
empezar de cero — detectable desde el principio.

Escribís el cierre en lenguaje natural. El motor entiende cómo se escribe
un informe de verdad: *"Investigué PC-VENTAS-01. Aislé el host"* cuenta,
igual que *"roté las credenciales"* o *"eliminé la persistencia"*.

Y el post-mortem muestra lo que más duele: **el alcance real contra lo que
viste**. Qué hosts y qué cuentas estuvieron comprometidos sin que los
detectaras nunca.

También quedan para la app el **modo tiempo real** (donde el reloj es el
recurso: pensar no cuesta, actuar sí — contenir en el minuto 7 es un caso,
en el minuto 60 es un adorno) y el ejercicio **de un reporte de amenaza a
un control medible** (de CTI a control). Hoy existen en su versión de
terminal y el camino es llevarlos a la app como el resto.

---

## Estado del proyecto

**El simulador ya se juega, entero, desde la app:**

- ✅ Los 6 casos completos e investigables (SC-001 a SC-006).
- ✅ El camino de entrenamiento (40 ejercicios, T0 a T2).
- ✅ La Organización ACME con sus herramientas.
- ✅ Matriz de acción, reglas Sigma, escalado, entrevista, academia,
  monitoreo de alertas, examen final, profesor de IA y progreso.
- ✅ La app funciona en PC y en celular, sin internet.

Cada cambio se verifica con **más de 9700 comprobaciones automáticas**
(tests), y el examen final se calibra contra respuestas reales de quien
usa el proyecto.

**En camino:** la campaña (arriba), el modo tiempo real y CTI, todos para
jugar desde la app.

**El proyecto está en fase de pruebas.** Si lo probás y encontrás un
error —o tenés una idea para mejorar la experiencia de aprendizaje—
todas son bienvenidas, porque enriquecen el material para todos.
Podés escribirme por Instagram: **[@bra_hcklng](https://instagram.com/bra_hcklng)**
o por **[LinkedIn](https://www.linkedin.com/in/brian-almada)**.

---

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
  para arrancar — todo son archivos YAML locales. (Las API keys sólo
  entran en juego, y de forma opcional, con el Profesor de IA.)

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

Una conexión por minuto exacto, ocho minutos seguidos. Eso es beaconing, y
sin `bin()` no se ve.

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
scenarios/       los 6 casos (cada uno con sus eventos)
console/         la app web (servidor stdlib + una página)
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

¿Y la terminal? Además de `python console/server.py` para arrancar la app,
casi todo tiene su versión de comando (`play.py`, `drill.py`,
`escalate.py`, `detect.py`, `cti.py`, `interview.py`, `campaign.py`…) para
quien quiera programar encima o automatizar. **Para jugar no hace falta:
todo está en la app.**

---

## El portfolio se llena solo

Principio de diseño del portafolio: **nada se construye aparte para el
portfolio.** Cada cierre emite dos salidas — la evaluación privada (tus
huecos, tu brecha de auto-evaluación) y el **artefacto público**: tu
trabajo, sin las notas del ejercicio.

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

[`lab.config.yaml`](lab.config.yaml) define tu lab: stack (`kql`/`spl`),
modo de juego (`cases`/`campaign`/`realtime`), nivel (`L1`/`L2`) y cuánta
ayuda recibís al escribir queries.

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

**Los bootcamps gratuitos de ciberseguridad pueden usarlo sin pedir
permiso**, siempre que el curso sea de acceso gratuito y que mencionen al
autor como creador (LinkedIn o Instagram, con el link al proyecto).

**No está permitido modificarlo, redistribuirlo, reutilizarlo ni lucrar
con él** sin permiso del autor: sin versiones derivadas, sin copias en otros
sitios, sin venta, sin cursos o servicios pagos basados en él (tampoco
vender explicaciones de lo que acá es gratis) ni inclusión en productos
comerciales.

Para pedir un permiso, contactate por GitHub, LinkedIn o Instagram.

El texto completo está en [LICENSE](LICENSE).
