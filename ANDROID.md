# Consola SOC en Android

La consola corre **en tu teléfono o tablet**: Termux ejecuta el servidor
Python y Chrome muestra la interfaz. Sin internet para jugar, sin cuentas,
sin servidor externo — igual que en la PC.

Necesitás Chrome y Android 11 o más (Termux de Google Play), o Android 7
o más si instalás Termux desde F-Droid (paso 1).

## 1. Instalar Termux

**Lo más simple: Termux desde Google Play.** Desde octubre de 2024 la
versión de Play se mantiene de nuevo y trae el widget del paso 7 integrado,
sin otra app ([termux-play-store](https://github.com/termux-play-store)).
Pide Android 11 o más.

**Alternativa: Termux desde F-Droid** (https://f-droid.org/packages/com.termux/),
para Android 7 a 10 o si preferís F-Droid. En ese caso el widget del paso 7
es una app aparte, **Termux:Widget**, también de F-Droid.

> No mezcles tiendas: Termux y sus complementos tienen que venir del mismo
> lugar. Si Termux es de Play y Termux:Widget de F-Droid, el widget avisa
> que «$PREFIX directory is not accessible» y no funciona. Para cambiar de
> tienda hay que desinstalar todo, y eso borra lo que hay en Termux:
> exportá tu progreso antes (sección «Pasar tu progreso entre la PC y el
> teléfono»).

## 2. Instalar Python y git

En Termux:

```bash
pkg update
pkg install python git
```

## 3. Bajar el repo e instalar la única dependencia

```bash
git clone https://github.com/Briancybersecurity17/Practicas_Analista_SOC.git
cd Practicas_Analista_SOC
pip install pyyaml
```

## 4. Arrancar la consola

```bash
python console/server.py
```

Cuando veas `http://127.0.0.1:8099`, abrí **Chrome** y andá a
`localhost:8099`.

Para cortarla: `Ctrl+C` (en Termux, el botón `CTRL` de la fila de teclas
extra y después `C`).

Si corrés la consola a mano (sin el widget del paso 7), corré antes
`termux-wake-lock` para que Android no duerma el proceso con la pantalla
apagada. Más detalle en el paso 8.

## 5. Instalar como app

En Chrome, menú `⋮` → **Instalar app** (o "Agregar a la pantalla de
inicio"). Queda un ícono como cualquier otra app. Ojo: la app instalada
solo muestra la consola si Termux la tiene corriendo (paso 4, o el widget
del paso 7).

## 6. Actualizar

**La app te avisa cuando hay una versión nueva.** Al abrirla aparece
«Hay una actualización»: tocá **Actualizar**. La app baja los cambios, se
reinicia sola y después te muestra las Novedades. Si no vuelve a abrirse
sola, tocá el atajo `start-soc.sh` del widget (paso 7). Sin internet la app
funciona igual: solo avisa que no pudo comprobar si hay versión nueva.

Alternativa, desde la terminal de Termux:

```bash
cd ~/Practicas_Analista_SOC
git pull
```

y reiniciá la consola. En los dos casos tu progreso (`progress/`) no se
toca: no está en el repo.

## 7. Arrancar con un toque (widget de Termux)

1. Agregá el widget a la pantalla de inicio: mantené apretado un espacio
   vacío → **Widgets** → **Termux**.
   - Termux de **Google Play**: el widget ya viene en la app, no hay nada
     que instalar.
   - Termux de **F-Droid**: instalá antes **Termux:Widget**, también desde
     F-Droid.
2. Creá un atajo chico que llame al script del repo. Tiene que ser un
   archivo real dentro de `~/.shortcuts/`: el widget no muestra los
   archivos cuya ruta real queda fuera de `~/.shortcuts` o `~/.termux`, así
   que un enlace simbólico al repo no aparecería
   ([README de Termux:Widget](https://github.com/termux/termux-widget)).
   Como el atajo solo llama al script del repo, cada actualización del paso 6
   (desde la app o con `git pull`) también lo actualiza:

   ```bash
   mkdir -p ~/.shortcuts
   printf '#!/data/data/com.termux/files/usr/bin/bash\nexec bash "$HOME/Practicas_Analista_SOC/scripts/android/start-soc.sh"\n' > ~/.shortcuts/start-soc.sh
   chmod +x ~/.shortcuts/start-soc.sh
   ```

   Si el widget ya estaba en la pantalla de inicio, tocá su botón de
   refrescar para que aparezca el atajo nuevo (mismo README).

3. Tocá el atajo `start-soc.sh` en el widget: toma el *wake lock*, levanta
   el servidor si no está corriendo y abre Chrome en `localhost:8099`. El
   log queda en `~/soc-server.log`.

## 8. Que Android no cierre el server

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
Termux: no hay nada que instalar. El script `start-soc.sh` del paso 7 ya lo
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
app (paso 6: te lo ofrece al abrirla, o con `git pull`) y probá de nuevo.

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

- **`pip install pyyaml` da error:** anotá el mensaje completo y
  avisá — es la verificación pendiente de la primera prueba en el
  teléfono (PyYAML es la única dependencia).
- **Chrome no conecta:** confirmá en Termux que el servidor sigue
  corriendo (el proceso muere si Android cierra Termux). Usá el widget del
  paso 7.
- **Verlo desde otro dispositivo de tu red** (opcional):
  `python console/server.py --host 0.0.0.0`. La consola **no tiene login**:
  cualquiera en esa red puede entrar. Usalo solo en una red de confianza.
  Desde el otro dispositivo abrila **por la IP** del equipo que corre el
  server (por ejemplo `http://192.168.1.20:8099`): por un nombre de equipo
  (`http://mi-pc.local:8099`) el server responde 403 "Host no permitido",
  porque solo acepta `localhost` y direcciones IP.
