#!/data/data/com.termux/files/usr/bin/bash
# Arranca la consola SOC en Termux y abre el navegador.
#
# Pensado para el widget de Termux (integrado en Termux de Google Play;
# en F-Droid, la app Termux:Widget): en ~/.shortcuts/ va un atajo chico que llama a
# este archivo (Termux:Widget no muestra enlaces simbólicos que apunten fuera
# de ~/.shortcuts), y se toca desde el widget de la pantalla de inicio
# (ver ANDROID.md, paso 5).
#
#   mkdir -p ~/.shortcuts
#   printf '#!/data/data/com.termux/files/usr/bin/bash\nexec bash "$HOME/Practicas_Analista_SOC/scripts/android/start-soc.sh"\n' > ~/.shortcuts/start-soc.sh
#   chmod +x ~/.shortcuts/start-soc.sh

PORT=8099
REPO="$HOME/Practicas_Analista_SOC"
URL="http://localhost:$PORT"
LOG="$HOME/soc-server.log"

# Primero comprobar la carpeta: si falta, no hay que dejar el wake lock tomado.
cd "$REPO" || { echo "No encuentro $REPO (¿hiciste el git clone?)"; exit 1; }

# Que Android no duerma el proceso con la pantalla apagada.
termux-wake-lock

# ¿Ya responde el puerto? Entonces la consola ya está corriendo.
responde() {
    python -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(s.connect_ex(('127.0.0.1', $PORT)))"
}

if responde; then
    echo "La consola ya estaba corriendo."
else
    nohup python console/server.py --port "$PORT" > "$LOG" 2>&1 &
    PID=$!
    echo "Arrancando la consola (log: ~/soc-server.log)..."
    # El server precalienta el motor antes de escuchar: puede tardar unos segundos.
    for _ in $(seq 1 60); do
        responde && break
        # Si el proceso ya murió (error de Python, falta pyyaml...), no esperar el minuto entero.
        if ! kill -0 "$PID" 2>/dev/null; then
            echo "El servidor se cerró al arrancar. Mirá ~/soc-server.log"
            exit 1
        fi
        sleep 1
    done
fi

if responde; then
    termux-open-url "$URL"
else
    echo "La consola no respondió en 60 s. Mirá ~/soc-server.log"
    exit 1
fi
