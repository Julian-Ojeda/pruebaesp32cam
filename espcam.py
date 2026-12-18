"""
Conexión con la ESP32-CAM (ejemplo CameraWebServer).

- Recibe el video de http://IP:81/stream en un hilo aparte y guarda siempre
  la imagen más nueva, así no se acumula retraso.
- Cambia la configuración de la cámara igual que su página web
  (http://IP/control?var=...&val=...).
- Si en vez de una IP le pasás "webcam", usa la cámara de la compu. Sirve para
  probar el procesamiento sin tener la ESP32-CAM a mano.

Uso desde otro programa:
    cam = CamaraESP()
    cam.conectar("192.168.0.50")
    ...
    if cam.frame is not None:
        procesar(cam.frame)
"""

import json
import threading
import time
import urllib.request

import cv2
import numpy as np

INICIO_JPG = b"\xff\xd8"
FIN_JPG = b"\xff\xd9"

# Sin proxy: la cam está en la red local.
_abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def armar_direcciones(texto):
    """'192.168.0.50' -> ('http://192.168.0.50', 'http://192.168.0.50:81/stream').

    Si escribís un puerto (por ejemplo 192.168.0.50:8080), se toma como el de
    la página web, y el video va en el siguiente (8081), como en CameraWebServer.
    """
    texto = texto.strip().removeprefix("http://").split("/")[0]
    host, _, puerto = texto.partition(":")
    puerto = int(puerto) if puerto else 80
    if puerto == 81:  # pegaron la dirección del video: la web está en el 80
        puerto = 80
    web = f"http://{host}" if puerto == 80 else f"http://{host}:{puerto}"
    return web, f"http://{host}:{puerto + 1}/stream"


class CamaraESP:
    def __init__(self):
        self.frame = None          # última imagen recibida (BGR, como usa OpenCV)
        self.frame_id = 0          # aumenta con cada imagen nueva
        self.fps = 0.0             # imágenes por segundo que llegan
        self.kb = 0.0              # tamaño del último JPG recibido
        self.conectada = False
        self.estado = "Desconectada"
        self.es_webcam = False
        self.web = None
        self.url_video = None
        self._parar = threading.Event()

    # ---------- conexión ----------

    def conectar(self, direccion):
        self.desconectar()
        self.es_webcam = direccion.strip().lower() in ("webcam", "0")
        if not self.es_webcam:
            self.web, self.url_video = armar_direcciones(direccion)
        self._parar = threading.Event()
        threading.Thread(target=self._bucle, args=(self._parar,), daemon=True).start()

    def desconectar(self):
        self._parar.set()
        self.conectada = False
        self.frame = None
        self.fps = 0.0
        self.estado = "Desconectada"

    def _bucle(self, parar):
        while not parar.is_set():
            self.estado = "Conectando..."
            try:
                if self.es_webcam:
                    self._leer_webcam(parar)
                else:
                    self._leer_video(parar)
            except Exception as e:
                if not parar.is_set():
                    motivo = getattr(e, "reason", None) or e  # más corto que el error entero
                    self.estado = f"Sin conexión: {motivo}"
            self.conectada = False
            self.fps = 0.0
            parar.wait(2)  # reintenta cada 2 segundos

    def _nueva_imagen(self, frame, bytes_jpg, parar):
        if parar.is_set():
            return
        self.frame = frame
        self.frame_id += 1
        self.kb = bytes_jpg / 1024
        if not self.conectada:
            self.conectada = True
            self.estado = "Conectada"
            self._cuenta, self._t0 = 0, time.time()
        self._cuenta += 1
        ahora = time.time()
        if ahora - self._t0 >= 1:
            self.fps = self._cuenta / (ahora - self._t0)
            self._cuenta, self._t0 = 0, ahora

    def _leer_video(self, parar):
        """Lee el video MJPEG: una seguidilla de JPGs pegados uno atrás de otro."""
        with _abrir(self.url_video, timeout=5) as resp:
            leer = getattr(resp, "read1", resp.read)
            buf = bytearray()
            while not parar.is_set():
                datos = leer(65536)
                if not datos:
                    raise ConnectionError("la cámara cortó la conexión")
                buf += datos
                # Quedarse con el último JPG completo y tirar los anteriores.
                fin = buf.rfind(FIN_JPG)
                if fin == -1:
                    if len(buf) > 4_000_000:  # basura sin imágenes
                        buf.clear()
                    continue
                inicio = buf.rfind(INICIO_JPG, 0, fin)
                jpg = bytes(buf[inicio:fin + 2]) if inicio != -1 else b""
                del buf[:fin + 2]
                if jpg:
                    frame = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                    if frame is not None:
                        self._nueva_imagen(frame, len(jpg), parar)

    def _leer_webcam(self, parar):
        cap = cv2.VideoCapture(0)
        try:
            if not cap.isOpened():
                raise ConnectionError("no encontré la cámara de la compu")
            while not parar.is_set():
                ok, frame = cap.read()
                if not ok:
                    raise ConnectionError("la cámara de la compu dejó de mandar imágenes")
                self._nueva_imagen(frame, 0, parar)
        finally:
            cap.release()

    # ---------- configuración de la cámara ----------

    def configuracion(self):
        """Devuelve la configuración actual de la cam (resolución, brillo, etc.)."""
        if self.es_webcam or not self.web:
            return {}
        with _abrir(f"{self.web}/status", timeout=3) as r:
            return json.loads(r.read())

    def control(self, variable, valor):
        """Cambia una opción de la cam. Ej.: control("framesize", 8) pone 640x480."""
        if self.es_webcam or not self.web:
            return
        _abrir(f"{self.web}/control?var={variable}&val={int(valor)}", timeout=3).close()
