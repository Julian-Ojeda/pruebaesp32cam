"""
Ver en pantalla el video de la ESP32-CAM (ejemplo CameraWebServer).

Uso:
    python ver_espcam.py 192.168.0.50
    python ver_espcam.py            (te pide la IP)

La IP es la que muestra el monitor serie de la cam al arrancar
("Camera Ready! Use 'http://192.168.x.x' to connect").

Teclas en la ventana:
    ESC o q  -> salir
    s        -> guardar una foto en la carpeta "fotos"

Importante: la cam atiende UN solo cliente de video a la vez.
Si tenés el stream abierto en el navegador, cerralo antes.
"""

import os
import sys
import time
import urllib.request

import cv2
import numpy as np

PUERTO_STREAM = 81          # CameraWebServer manda el video por el puerto 81
INICIO_JPG = b"\xff\xd8"
FIN_JPG = b"\xff\xd9"


def armar_url(texto):
    """Acepta '192.168.0.50', 'http://192.168.0.50/' o '192.168.0.50:81'."""
    texto = texto.strip().replace("http://", "").strip("/")
    if ":" not in texto:
        texto = f"{texto}:{PUERTO_STREAM}"
    return f"http://{texto}/stream"


def recibir_frames(url):
    """Se conecta al stream MJPEG y devuelve cada imagen (siempre la más nueva)."""
    resp = urllib.request.urlopen(url, timeout=5)
    leer = getattr(resp, "read1", resp.read)
    buf = b""
    try:
        while True:
            datos = leer(16384)
            if not datos:
                raise ConnectionError("la cam cortó la conexión")
            buf += datos

            # Buscar la última imagen completa del buffer (descarta las viejas
            # para que no se acumule retraso).
            fin = buf.rfind(FIN_JPG)
            if fin == -1:
                if len(buf) > 2_000_000:   # basura sin imágenes: limpiar
                    buf = b""
                continue
            inicio = buf.rfind(INICIO_JPG, 0, fin)
            if inicio == -1:
                buf = buf[fin + 2:]
                continue

            jpg = buf[inicio:fin + 2]
            buf = buf[fin + 2:]
            frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
            if frame is not None:
                yield frame
    finally:
        resp.close()


def pantalla_espera(mensaje):
    img = np.zeros((240, 640, 3), np.uint8)
    cv2.putText(img, mensaje, (20, 125), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (255, 255, 255), 2)
    return img


def main():
    ip = sys.argv[1] if len(sys.argv) > 1 else input("IP de la ESP32-CAM: ")
    url = armar_url(ip)
    ventana = "ESP32-CAM  (ESC para salir, s para foto)"
    cv2.namedWindow(ventana, cv2.WINDOW_NORMAL)
    print(f"Conectando a {url} ...")

    while True:
        cv2.imshow(ventana, pantalla_espera(f"Conectando a {url} ..."))
        if cv2.waitKey(1) & 0xFF in (27, ord("q")):
            break

        try:
            contador, t0, fps = 0, time.time(), 0.0
            for frame in recibir_frames(url):
                contador += 1
                if time.time() - t0 >= 1.0:
                    fps = contador / (time.time() - t0)
                    contador, t0 = 0, time.time()

                h, w = frame.shape[:2]
                vista = frame.copy()
                cv2.putText(vista, f"{w}x{h}  {fps:.1f} FPS", (8, 22),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                cv2.imshow(ventana, vista)

                tecla = cv2.waitKey(1) & 0xFF
                if tecla in (27, ord("q")):
                    cv2.destroyAllWindows()
                    return
                if tecla == ord("s"):
                    os.makedirs("fotos", exist_ok=True)
                    nombre = os.path.join("fotos", time.strftime("foto_%Y%m%d_%H%M%S.jpg"))
                    cv2.imwrite(nombre, frame)
                    print(f"Foto guardada: {nombre}")

                if cv2.getWindowProperty(ventana, cv2.WND_PROP_VISIBLE) < 1:
                    return   # cerraron la ventana con la X
        except Exception as e:
            print(f"Sin conexión ({e}). Reintentando en 2 segundos...")
            fin_espera = time.time() + 2
            while time.time() < fin_espera:
                cv2.imshow(ventana, pantalla_espera("Sin conexion, reintentando..."))
                if cv2.waitKey(100) & 0xFF in (27, ord("q")):
                    cv2.destroyAllWindows()
                    return

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
