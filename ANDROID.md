# Consola SOC en Android

La consola corre **en tu teléfono o tablet**: Termux ejecuta el servidor
Python y Chrome muestra la interfaz. Sin internet para jugar, sin cuentas,
sin servidor externo — igual que en la PC.

Necesitás: Android 8+, ~500 MB libres y Chrome.

## 1. Instalar Termux

Instalá **Termux desde F-Droid** (https://f-droid.org/packages/com.termux/),
no desde Google Play: la versión de Play está abandonada y `pkg` no funciona.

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

## 5. Instalar como app

En Chrome, menú `⋮` → **Instalar app** (o "Agregar a la pantalla de
inicio"). Queda un ícono como cualquier otra app. Ojo: la app instalada
solo muestra la consola si Termux la tiene corriendo (paso 4, o el widget
del paso 7).

## 6. Actualizar

```bash
cd ~/Practicas_Analista_SOC
git pull
```

Reiniciá la consola después de actualizar. Tu progreso (`progress/`) no se
toca: no está en el repo.

## 7. Arrancar con un toque (Termux:Widget)

1. Instalá **Termux:Widget** (también desde F-Droid) y agregá el widget a
   la pantalla de inicio.
2. Copiá el script de arranque:

   ```bash
   mkdir -p ~/.shortcuts
   cp ~/Practicas_Analista_SOC/scripts/android/start-soc.sh ~/.shortcuts/
   chmod +x ~/.shortcuts/start-soc.sh
   ```

3. Tocá el atajo `start-soc.sh` en el widget: toma el *wake lock*, levanta
   el servidor si no está corriendo y abre Chrome en `localhost:8099`. El
   log queda en `~/soc-server.log`.

## 8. Batería

*(Se completa en la Task 2.)*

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
