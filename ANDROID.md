# Consola SOC en Android

**Español** · [English](ANDROID.en.md)

La consola corre **en tu teléfono o tablet**, igual que en la PC: sin
internet para jugar, sin cuentas y sin pagar nada. Funciona con dos apps:

- **Termux**, que hace de "motor": corre el programa de la consola (el
  *servidor*) dentro del teléfono.
- **Chrome**, que muestra la consola. Al final la instalás como una app
  más, con su ícono y en pantalla completa.

La guía tiene tres partes:

1. **Instalar** (una sola vez, unos 15 minutos con buena conexión): pasos 1 a 7.
2. **Usarla todos los días**: tocar un atajo y abrir la app (pasos 8 y 9).
3. **Si algo no anda**: qué hacer si Android te cierra la consola, y otros
   problemas comunes.

Necesitás Chrome y Android 11 o más (Termux de Google Play), o Android 7 o
más si instalás Termux desde F-Droid (paso 1).

### Cinco palabras que vas a leer

- **Terminal:** una pantalla negra donde le das órdenes al teléfono
  escribiéndolas. Termux es una terminal.
- **Comando:** cada orden que escribís, por ejemplo `ls`. Se ejecuta
  cuando apretás **Enter** (la tecla de "ir" o "↵" del teclado).
- **Carpeta:** igual que en la PC. El proyecto vive en una carpeta llamada
  `Practicas_Analista_SOC`.
- **Servidor:** el programa de la consola. Mientras corre en Termux, Chrome
  la puede mostrar; si se cierra, la consola no carga.
- **Repo** (repositorio): la carpeta del proyecto tal como está publicada
  en GitHub. "Bajar el repo" es copiarla a tu teléfono.

---

# Parte 1 — Instalar (una sola vez)

## 1. Instalar Termux

**Lo más simple: Termux desde Google Play.** Desde octubre de 2024 la
versión de Play se mantiene de nuevo y trae el widget del paso 5 integrado,
sin otra app ([termux-play-store](https://github.com/termux-play-store)).
Pide Android 11 o más.

**Alternativa: Termux desde F-Droid** (https://f-droid.org/packages/com.termux/),
para Android 7 a 10 o si preferís F-Droid. En ese caso el widget del paso 5
es una app aparte, **Termux:Widget**, también de F-Droid.

> No mezcles tiendas: Termux y sus complementos tienen que venir del mismo
> lugar. Si Termux es de Play y Termux:Widget de F-Droid, el widget avisa
> que «$PREFIX directory is not accessible» y no funciona. Para cambiar de
> tienda hay que desinstalar todo, y eso borra lo que hay en Termux:
> exportá tu progreso antes (sección «Pasar tu progreso entre la PC y el
> teléfono»).

## 2. Lo mínimo de la terminal

Abrí Termux. Vas a ver un texto de bienvenida y abajo una línea que termina
en `$`: ahí se escribe. Con esto alcanza para toda la guía:

- **Copiar y pegar los comandos de esta guía:** copiá el comando desde acá,
  y en Termux **mantené apretado** sobre la pantalla → **Pegar** (en
  inglés, *Paste*). Después apretá **Enter**. Es más seguro que tipearlo:
  un espacio o una letra de más y el comando no anda.
- **Esperar:** algunos comandos tardan. Cuando vuelve a aparecer la línea
  con `$`, terminó y podés escribir el siguiente.
- **Si te pregunta algo** con `[Y/n]` o `[y/N]`: escribí `y` y apretá
  Enter (es "sí"). Si te muestra una pregunta larga sobre un archivo de
  configuración, apretá Enter para dejar la opción que ya viene marcada.
- **La fila de teclas extra** (ESC, CTRL, ALT, flechas) está arriba del
  teclado. `Ctrl+C` corta lo que esté corriendo: tocá `CTRL` y después la
  letra `C`.

Tres comandos para moverte entre carpetas (como abrir y cerrar carpetas en
el explorador de archivos):

| Comando | Qué hace | Ejemplo |
|---|---|---|
| `pwd` | Te dice en qué carpeta estás. | `pwd` → `/data/data/com.termux/files/home` |
| `ls` | Lista lo que hay en la carpeta donde estás. | `ls` → `Practicas_Analista_SOC` |
| `cd` | Entra a una carpeta. `cd ..` sube una; `cd` solo vuelve a tu carpeta de inicio. | `cd Practicas_Analista_SOC` |

> Si un comando del proyecto te dice `No such file or directory` ("no
> existe el archivo o la carpeta"), casi siempre es porque no estás dentro
> de la carpeta del proyecto. Entrá con `cd ~/Practicas_Analista_SOC` y
> probá de nuevo (`~` es tu carpeta de inicio en Termux).

## 3. Instalar Python y git

Python es el lenguaje en el que está hecha la consola; git es el programa
que baja el proyecto y después lo mantiene actualizado. En Termux, de a un
comando por vez:

```bash
pkg update
```

```bash
pkg install python git
```

Los dos pueden tardar unos minutos y hacer preguntas: respondé como dice el
paso 2 (`y` + Enter, o Enter solo).

## 4. Bajar el proyecto

Primero se copia el repo a tu teléfono, después entrás a su carpeta y por
último instalás PyYAML, lo único extra que necesita la consola:

```bash
git clone https://github.com/Briancybersecurity17/Practicas_Analista_SOC.git
```

```bash
cd Practicas_Analista_SOC
```

```bash
pip install pyyaml
```

Para comprobar que quedó bien, escribí `ls`: tenés que ver, entre otras
cosas, `console`, `scenarios` y `ANDROID.md`.

## 5. Crear el atajo de un toque (widget de Termux)

El atajo levanta la consola y la abre, sin escribir nada. Se arma una sola
vez:

1. **Poné el widget en la pantalla de inicio:** mantené apretado un espacio
   vacío de la pantalla de inicio → **Widgets** → buscá **Termux** y
   arrastralo a la pantalla.
   - Termux de **Google Play**: el widget ya viene en la app, no hay nada
     que instalar.
   - Termux de **F-Droid**: instalá antes **Termux:Widget**, también desde
     F-Droid.
2. **Creá el atajo.** Copiá y pegá en Termux estos tres comandos, de a uno,
   con Enter después de cada uno (el del medio es largo: copialo entero):

   ```bash
   mkdir -p ~/.shortcuts
   ```

   ```bash
   printf '#!/data/data/com.termux/files/usr/bin/bash\nexec bash "$HOME/Practicas_Analista_SOC/scripts/android/start-soc.sh"\n' > ~/.shortcuts/start-soc.sh
   ```

   ```bash
   chmod +x ~/.shortcuts/start-soc.sh
   ```

   Qué hacen: crean una carpeta especial que el widget lee
   (`~/.shortcuts`), ponen adentro un archivo chico que llama al script de
   arranque del proyecto, y le dan permiso para ejecutarse. Tiene que ser
   un archivo real ahí adentro: el widget no muestra los archivos cuya ruta
   real queda fuera de `~/.shortcuts` o `~/.termux`, así que un enlace
   simbólico al repo no aparecería
   ([README de Termux:Widget](https://github.com/termux/termux-widget)).
   Como el atajo solo llama al script del repo, cada actualización (paso 9)
   también lo actualiza.
3. **Refrescá el widget** si ya estaba en la pantalla: tocá su botón de
   refrescar (la flecha circular) y aparece **start-soc.sh**.

## 6. Primer arranque

Tocá **start-soc.sh** en el widget. Se abre Termux unos segundos, levanta
la consola y después abre Chrome en `localhost:8099`. La primera vez puede
tardar un poco más. Si ves la pantalla de inicio de la consola, quedó.

El atajo también le pide a Android que no duerma la consola con la pantalla
apagada (el *wake lock*) y guarda los mensajes del servidor en
`~/soc-server.log`, por si algo falla.

<details>
<summary>Sin el widget: arrancarla a mano</summary>

En Termux, de a un comando:

```bash
cd ~/Practicas_Analista_SOC
```

```bash
termux-wake-lock
```

```bash
python console/server.py
```

Cuando veas `http://127.0.0.1:8099`, abrí **Chrome** y andá a
`localhost:8099`. Dejá Termux abierto en segundo plano: si lo cerrás, se
cierra la consola. Para cortarla, volvé a Termux y apretá `Ctrl+C`.

</details>

## 7. Instalar la app SOC (pantalla completa)

Con la consola abierta en Chrome (paso 6):

1. Tocá el menú `⋮` de Chrome (arriba a la derecha).
2. Elegí **Instalar app**. Si no aparece, elegí **Agregar a la pantalla de
   inicio** y después **Instalar**.
3. Confirmá. Queda un ícono **SOC** en la pantalla de inicio y en el cajón
   de apps.

Abierta desde ese ícono, la consola ocupa **toda la pantalla**, sin la barra
de direcciones de Chrome, como cualquier otra app. Podés girar el celular:
en horizontal entra más información.

> La app SOC es solo la "ventana": para que cargue, la consola tiene que
> estar corriendo en Termux. Por eso, cada día, primero el atajo y después
> la app (paso 8). Si la abrís sin la consola corriendo, te muestra cómo
> arrancarla.

---

# Parte 2 — Usarla todos los días

## 8. Abrir y cerrar la consola

**Abrir:**

1. Tocá **start-soc.sh** en el widget. Si la consola ya estaba corriendo,
   lo dice y la abre igual.
2. Abrí la app **SOC** (o seguí en la ventana que abrió el atajo).

**Cerrar:** no hace falta; podés dejarla corriendo y volver cuando
quieras. Si querés apagarla del todo (por ejemplo, para ahorrar batería),
abrí Termux y escribí:

```bash
pkill -f console/server.py; termux-wake-unlock
```

Tu progreso se guarda solo mientras jugás: apagarla no borra nada.

## 9. Actualizar

**La app te avisa cuando hay una versión nueva.** Al abrirla aparece
«Hay una actualización» con la lista de mejoras: tocá **Actualizar**. La app
se reinicia sola en unos segundos y te muestra las Novedades. Si no vuelve
sola, tocá el atajo **start-soc.sh** del widget. Sin internet la app
funciona igual: solo avisa que no pudo comprobar si hay versión nueva.

Alternativa, desde Termux:

```bash
cd ~/Practicas_Analista_SOC
```

```bash
git pull
```

y volvé a arrancar la consola. En los dos casos tu progreso no se toca: no
está en el repo, vive en la carpeta `progress/` de tu teléfono.

---

# Parte 3 — Si algo no anda

## 10. Si Android te cierra la consola

**Hacé esto solo si te pasa:** si la consola deja de cargar al rato de
dejarla en segundo plano, o con la pantalla apagada. Mucha gente no lo
necesita.


Android mata procesos en segundo plano para ahorrar batería, y Termux es de
los primeros afectados. Si Chrome deja de conectar a `localhost:8099`, o
Termux muestra `[Process completed (signal 9)]`, el sistema cerró el
servidor. Se previene en capas: la **A siempre**, la **B solo si tu Android
es 12 o más**, y la **C** según la marca de tu teléfono.

> Los nombres de menú cambian según la marca y la versión de Android. Donde
> las fuentes no coinciden o no dan una ruta exacta, lo decimos: en ese caso
> buscá el nombre de la opción con la lupa de Ajustes.

### Capa A: wake lock (todos los teléfonos)

`termux-wake-lock` le pide a Termux que mantenga la CPU despierta
([código del comando](https://github.com/termux/termux-tools/blob/master/scripts/termux-wake-lock.in);
[ejemplo de uso en Termux:Boot](https://github.com/termux/termux-boot)).
Viene en el paquete `termux-tools`, que es esencial y ya está instalado con
Termux: no hay nada que instalar. El atajo `start-soc.sh` del paso 5 ya lo
corre solo; para soltarlo, corré `termux-wake-unlock`.

Ojo: el wake lock **solo no alcanza**. Hay reportes de procesos de Termux
cerrados en Android 15 aun con wake lock, batería en "Sin restricciones" y
la app fijada en recientes
([termux-app #5150](https://github.com/termux/termux-app/issues/5150),
caso de un Motorola; ese reporte quedó cerrado sin explicación del
mantenedor). Por eso las capas B y C.

### Capa B: "phantom process killer" (Android 12 o más)

Desde Android 12, el sistema mata procesos hijos de una app cuando hay más
de 32, o cuando gastan mucha CPU con la app en segundo plano; en Termux se
ve como `[Process completed (signal 9)]`
([termux-app #2366](https://github.com/termux/termux-app/issues/2366)). Si
tu Android es 11 o menor, salteá esta capa.

- **Android 14 o más (sin computadora):** primero activá las **opciones de
  desarrollador**: tocá 7 veces **Número de compilación** hasta que
  aparezca un aviso de que ya sos desarrollador (en inglés, `You are now a
  developer!`). Dónde está ese "Número de compilación" cambia según la
  marca (por ejemplo, en un Samsung está dentro de "Información de
  software"; en un Pixel, en "Acerca del teléfono"): usá la lupa de
  Ajustes y buscá "Número de compilación"
  ([Android Developers](https://developer.android.com/studio/debug/dev-options)).
  Después andá a Ajustes → Sistema → **Opciones de desarrollador** y
  activá **"Disable child process restrictions"**. En Android "puro" (como
  el de un Pixel) está bajando hasta el apartado *Apps* de esa misma
  pantalla de Opciones de desarrollador; en Samsung, Xiaomi y otras marcas
  puede llamarse distinto o estar en otro lugar. En español suele figurar
  como "Desactivar restricciones de procesos secundarios": buscá "child
  process" o "procesos" con la lupa de Ajustes. Si más tarde desactivás las
  opciones de desarrollador, esta opción se apaga sola
  ([guía de Termux de agnostic-apollo](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md):
  Ajustes → Sistema → Opciones de desarrollador;
  [Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond):
  el apartado *Apps*, y avisa de que otras marcas lo nombran distinto).
- **Android 12L y 13 (requiere `adb`):** este comando desactiva el
  killer completo
  ([agnostic-apollo](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md)):

  ```bash
  adb shell "settings put global settings_enable_monitor_phantom_procs false"
  ```

- **Android 12 (a secas, requiere `adb`):** no existe ese ajuste; solo se
  puede subir el límite de 32 procesos (los procesos que gastan mucha CPU
  pueden seguir muriendo)
  ([agnostic-apollo](https://github.com/agnostic-apollo/Android-Docs/blob/master/en/docs/apps/processes/phantom-cached-and-empty-processes.md)):

  ```bash
  adb shell "/system/bin/device_config put activity_manager max_phantom_processes 2147483647"
  ```

  Si el valor vuelve a 32 después de un tiempo o de reiniciar, Google Play
  Services lo está pisando; la misma fuente y Andronix agregan un tercer
  comando para ese caso (`device_config set_sync_disabled_for_tests
  persistent`) y advierten que desactivar la sincronización de config
  tiene contrapartidas
  ([Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond)).

Cómo correr `adb`: desde una PC con USB y la depuración USB activada, o
desde el propio teléfono con *Depuración inalámbrica* y `pkg install
android-tools` en Termux (`adb pair` y `adb connect`)
([Andronix](https://docs.andronix.app/android-12/andronix-on-android-12-and-beyond)).
Andronix aclara que no probó estos comandos él mismo: vienen de la
documentación de Termux. Si algo falla, no sigas inventando: mirá el hilo
[termux-app #2366](https://github.com/termux/termux-app/issues/2366).

### Capa C: ahorro de batería según la marca

Todas las rutas de abajo vienen de [dontkillmyapp.com](https://dontkillmyapp.com)
(la web no tiene fecha de última actualización) y pueden variar según tu
versión de Android o capa del fabricante. Hacé esto con **Termux** como la
app elegida. Además, en cualquier marca, podés **fijar Termux en la lista de
apps recientes** (candado) para que "limpiar todo" no lo cierre.

**Xiaomi / Redmi / POCO (MIUI y HyperOS)**
([dontkillmyapp.com/xiaomi](https://dontkillmyapp.com/xiaomi); esa página
no menciona HyperOS, así que en HyperOS buscá las mismas opciones por
nombre):

- *Inicio automático:* en MIUI 14, Ajustes → Apps → Termux → Permisos de la
  app → **Inicio automático en segundo plano**; en versiones más viejas,
  app **Seguridad** → Permisos → Inicio automático → activá Termux.
- *Batería:* app **Seguridad** → Batería → Ahorro de batería de apps →
  Termux → **Sin restricciones**.
- *Recientes:* en la vista de apps recientes, arrastrá la tarjeta de Termux
  hacia abajo hasta que aparezca el candado (en algunos modelos, pulsación
  larga sobre la tarjeta → candado).

**Samsung (One UI)**
([dontkillmyapp.com/samsung](https://dontkillmyapp.com/samsung)):

- Revisá las listas de apps en suspensión: en Android 11 están en Ajustes →
  Batería → **Límites de uso en segundo plano**; en Android 9/10 (según la
  versión del menú), en Device care → Batería → *Apps en suspensión* /
  *Apps que no se pondrán en suspensión*. Termux **no** tiene que estar en
  *Apps en suspensión* ni en *Apps en suspensión profunda*, y conviene
  agregarlo a la lista de apps que **nunca** se suspenden, si tu teléfono
  la tiene (la página la nombra para Android 11 a 13, pero solo la describe
  con texto en Android 9/10; para Android 13 en adelante solo muestra
  capturas, así que si tu menú no coincide, buscá "suspensión" en Ajustes).
- Desactivá **"Poner en suspensión las apps sin uso"** (en versiones más
  viejas, "Desactivar automáticamente apps sin uso"); si no, Samsung puede
  volver a dormir Termux a los pocos días aunque lo hayas despertado.
- Además, en Android 11: Ajustes → Apps → Termux → Batería →
  **Optimización de batería** → Todas las apps → Termux → **No optimizar**.
  En Android 13 la página no da pasos de texto; buscá la misma opción por
  app.
- Samsung puede volver a meter apps en esas listas después de una
  actualización del sistema: si el server empieza a morir de nuevo, revisá.

**Motorola**
([dontkillmyapp.com/motorola](https://dontkillmyapp.com/motorola)):

- Ajustes → Apps → Termux → **Uso de batería de la app** → permití el uso
  en segundo plano y elegí **Sin restricciones**.
- Ajustes → Batería → **Batería adaptable**: la página la señala como
  agresiva con apps "poco usadas"; probá desactivarla.
- Ajustes → Batería → **Mejorar batería mientras está inactivo**: la
  página dice que puede cerrar apps aun apagada; su única solución es
  quitar el paquete `com.motorola.batterycare` con `adb`, un paso
  avanzado que acá no cubrimos.
- Ajustes → Apps → Termux → Avanzado → Batería → *Restricción de segundo
  plano*: si dice que está restringida, tocá y elegí **Quitar**.

**Otras marcas (Oppo, Vivo, realme, OnePlus, Huawei, Honor, Google
Pixel, etc.)**: buscá tu marca en [dontkillmyapp.com](https://dontkillmyapp.com),
que tiene una página por fabricante, y aplicá lo mismo: batería de Termux
en "Sin restricciones", inicio automático permitido y Termux fuera de
cualquier lista de apps "en suspensión".

### Cómo saber si funcionó

Con la consola abierta, pasá a otra app unos minutos (con la pantalla
apagada incluida), volvé a Chrome y recargá `localhost:8099`. Si responde,
quedó. Si no responde, mirá `~/soc-server.log` y abrí Termux: si ves
`signal 9`, repasá la capa B.

## Pasar tu progreso entre la PC y el teléfono

El progreso de cada dispositivo es independiente. Para llevarlo de uno a
otro: **Opciones → Progreso entre dispositivos**.

1. En el dispositivo de origen, tocá **Exportar progreso**: baja un archivo
   `soc-progreso-AAAA-MM-DD.zip` (en Android, a la carpeta de descargas de
   Chrome). Las API keys no viajan: se cargan de nuevo en cada dispositivo.
2. Pasá el zip al otro dispositivo (cable USB, nube, como prefieras).
3. En el destino, tocá **Importar progreso…** y elegí el zip. La consola
   muestra qué trae (fecha, casos, exámenes aprobados) y pide confirmar.

Ojo: importar **reemplaza** el progreso del dispositivo, no lo mezcla. Si el
zip trae un caso que tu versión no tiene, la consola avisa: actualizá la
app (paso 9: te lo ofrece al abrirla, o con `git pull`) y probá de nuevo.

**Deshacer una importación.** Antes de reemplazar nada, la consola guarda tu
progreso anterior como un zip en `progress/backups/` (por ejemplo
`progress/backups/20261214-211640.zip`), y el mensaje de "Progreso
importado" te dice el nombre. Para volver atrás, importá ese mismo zip con
**Importar progreso…**. En Termux esa carpeta es
`~/Practicas_Analista_SOC/progress/backups/`. Para elegirla desde Chrome:

- En el selector de archivos de Android buscá **Termux** entre los
  almacenamientos (Termux se registra como proveedor de documentos, con tu
  carpeta de inicio como raíz) y navegá a `Practicas_Analista_SOC` →
  `progress` → `backups`
  ([código de Termux](https://github.com/termux/termux-app/blob/master/app/src/main/java/com/termux/filepicker/TermuxDocumentsProvider.java)).
  Si tu selector no lo muestra, usá la otra vía:
- Una sola vez, `termux-setup-storage` (da permiso y crea `~/storage`;
  [wiki de Termux](https://wiki.termux.com/wiki/Termux-setup-storage)). Después
  copiá el respaldo a Descargas y elegilo desde ahí:

  ```bash
  cp ~/Practicas_Analista_SOC/progress/backups/20261214-211640.zip ~/storage/downloads/
  ```

## Recomendado, no obligatorio: teclado Bluetooth

Las queries KQL/SPL son texto largo con símbolos (`| where ... == "..."`).
Se pueden escribir en la pantalla táctil, pero para sesiones largas de
investigación un teclado Bluetooth cansa mucho menos.

## Si algo falla

- **`pkg update` o `pkg install` se queda en una pregunta:** respondé `y` y
  Enter, o Enter solo si es una pregunta larga sobre un archivo de
  configuración (paso 2).
- **`git: command not found` o `python: command not found`:** falta el
  paso 3. Corré `pkg install python git`.
- **`No such file or directory`:** no estás en la carpeta del proyecto.
  Corré `cd ~/Practicas_Analista_SOC` y probá de nuevo. Si dice que esa
  carpeta tampoco existe, falta el paso 4 (`git clone`).
- **El atajo dice «No encuentro …/Practicas_Analista_SOC»:** el proyecto no
  está en tu carpeta de inicio con ese nombre exacto. Repetí el paso 4 sin
  cambiar de carpeta antes del `git clone`.
- **El atajo dice «El servidor se cerró al arrancar»:** mirá qué pasó con
  `cat ~/soc-server.log`. Si menciona `yaml`, falta `pip install pyyaml`
  (paso 4, dentro de la carpeta del proyecto).
- **El widget no muestra start-soc.sh:** tocá el botón de refrescar del
  widget. Si sigue sin aparecer, repetí los tres comandos del paso 5.
- **Chrome o la app SOC no cargan:** la consola no está corriendo. Tocá el
  atajo del widget. Si pasa seguido aunque la hayas arrancado, Android la
  está cerrando: mirá el paso 10.
- **En Chrome no aparece «Instalar app»:** entrá a `localhost:8099` (no a
  otra dirección) con la consola corriendo y esperá a que cargue del todo
  antes de abrir el menú `⋮`.
- **Verlo desde otro dispositivo de tu red** (opcional):
  `python console/server.py --host 0.0.0.0`. La consola **no tiene login**:
  cualquiera en esa red puede entrar. Usalo solo en una red de confianza.
  Desde el otro dispositivo abrila **por la IP** del equipo que corre el
  server (por ejemplo `http://192.168.1.20:8099`): por un nombre de equipo
  (`http://mi-pc.local:8099`) el server responde 403 "Host no permitido",
  porque solo acepta `localhost` y direcciones IP.
