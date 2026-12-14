#!/data/data/com.termux/files/usr/bin/bash
# Arranca la consola SOC en Termux y abre el navegador.
#
# Pensado para Termux:Widget: enlazá este archivo en ~/.shortcuts/ y tocalo
# desde el widget de la pantalla de inicio (ver ANDROID.md).
#
#   mkdir -p ~/.shortcuts
#   ln -sf ~/Practicas_Analista_SOC/scripts/android/start-soc.sh ~/.shortcuts/start-soc.sh
#   chmod +x ~/Practicas_Analista_SOC/scripts/android/start-soc.sh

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
