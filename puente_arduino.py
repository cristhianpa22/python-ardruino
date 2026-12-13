import os
import threading
import time

import requests
import serial
import serial.tools.list_ports
from dotenv import load_dotenv

load_dotenv()

BACKEND = os.getenv("BACKEND_URL", "http://localhost:8081")
USUARIO = os.getenv("PUENTE_USUARIO")
PASSWORD = os.getenv("PUENTE_PASSWORD")
INTERVALO = float(os.getenv("INTERVALO", "1"))

ard = None
ard_lock = threading.Lock()


def buscar_puerto():
    for p in serial.tools.list_ports.comports():
        desc = (p.description + " " + (p.manufacturer or "")).lower()
        if any(k in desc for k in ("ch340", "arduino", "usb serial", "qinheng")):
            return p.device
    return None


def conectar_arduino():
    while True:
        puerto = buscar_puerto()
        if puerto:
            try:
                a = serial.Serial(puerto, 9600, timeout=1)
                time.sleep(2)
                print(f"Arduino conectado en {puerto}")
                return a
            except serial.SerialException as e:
                print("No se pudo abrir el puerto:", e)
        else:
            print("Arduino no encontrado, reintentando...")
        time.sleep(3)


def enviar(id_material):
    """Única función que escribe al Arduino (la usan la API y el teclado)."""
    global ard
    datos = f"{id_material}\n".encode()
    with ard_lock:
        try:
            ard.write(datos)
        except serial.SerialException:
            print("Se perdió el Arduino, reconectando...")
            ard = conectar_arduino()
            ard.write(datos)
    print("Enviado al Arduino:", id_material)


def teclado():
    """Hilo paralelo: lo que escribas se manda directo al Arduino."""
    print("Manual: escribe el id de la caneca y Enter. 'salir' para cerrar.")
    while True:
        try:
            cmd = input("> ").strip()
        except EOFError:
            return
        if cmd.lower() in ("salir", "exit", "q"):
            os._exit(0)
        if cmd:
            enviar(cmd)


def login():
    r = requests.post(
        f"{BACKEND}/api/auth/login",
        json={"documento": USUARIO, "contrasenna": PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["token"]


def main():
    global ard
    ard = conectar_arduino()
    threading.Thread(target=teclado, daemon=True).start()

    token = None
    while True:
        try:
            if token is None:
                token = login()
                print("Sesión iniciada")

            r = requests.get(
                f"{BACKEND}/api/arduino/pendiente",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )

            if r.status_code in (401, 403):
                print("Token rechazado, iniciando sesión de nuevo...")
                token = None
                continue

            if r.status_code == 200:
                id_material = r.json()["idMaterial"]
                print("Orden recibida de la API:", id_material)
                enviar(id_material)

        except requests.RequestException as e:
            print("Backend no disponible (el manual sigue funcionando):", e)
            token = None

        time.sleep(INTERVALO)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCerrando...")