#!/data/data/com.termux/files/usr/bin/bash
# Arranca la consola SOC en Termux y abre el navegador.
#
# Pensado para Termux:Widget: copiá este archivo a ~/.shortcuts/ y tocalo
# desde el widget de la pantalla de inicio (ver ANDROID.md).
#
#   cp ~/Practicas_Analista_SOC/scripts/android/start-soc.sh ~/.shortcuts/
#   chmod +x ~/.shortcuts/start-soc.sh

PORT=8099
REPO="$HOME/Practicas_Analista_SOC"
URL="http://localhost:$PORT"

# Que Android no duerma el proceso con la pantalla apagada.
termux-wake-lock

cd "$REPO" || { echo "No encuentro $REPO (¿hiciste el git clone?)"; exit 1; }

# ¿Ya responde el puerto? Entonces la consola ya está corriendo.
responde() {
    python -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(s.connect_ex(('127.0.0.1', $PORT)))"
}

if responde; then
    echo "La consola ya estaba corriendo."
else
    nohup python console/server.py --port "$PORT" > "$HOME/soc-server.log" 2>&1 &
    echo "Arrancando la consola (log: ~/soc-server.log)..."
    # El server precalienta el motor antes de escuchar: puede tardar unos segundos.
    for _ in $(seq 1 60); do
        responde && break
        sleep 1
    done
fi

if responde; then
    termux-open-url "$URL"
else
    echo "La consola no respondió en 60 s. Mirá ~/soc-server.log"
    exit 1
fi
