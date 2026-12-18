"""
ACÁ SE TRABAJA EL VIDEO.

Cada "modo" es una función que recibe:
    img -> la imagen que mandó la cam (array de numpy en BGR, como usa OpenCV).
           Es una copia: podés dibujar directo sobre ella.
    p   -> los valores de sus perillas (p.umbral, p.tono_min, ...).
y devuelve la imagen que querés ver (en color o en gris).

Si además querés mostrar un texto en el cuadro "Resultado" de la interfaz
(por ejemplo, dónde está un objeto), devolvé las dos cosas: return img, "texto".

Para crear un modo nuevo, copiá este molde al final del archivo:

    @modo("Blanco y negro", umbral=(0, 255, 128))   # perilla = (mínimo, máximo, inicial)
    def blanco_y_negro(img, p):
        gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        _, bn = cv2.threshold(gris, p.umbral, 255, cv2.THRESH_BINARY)
        return bn

Aparece solo en la interfaz, con una perilla por cada parámetro (números
enteros; si necesitás decimales, dividí: p.confianza / 100).

No hace falta cerrar la interfaz: guardá este archivo y se recarga sola.
Si tu código tira un error, la interfaz lo muestra en rojo y sigue andando.
"""

import cv2
import numpy as np

MODOS = {}


def modo(nombre, **perillas):
    """Anota una función como modo de la interfaz (ver el molde de arriba)."""
    def anotar(funcion):
        MODOS[nombre] = (funcion, perillas)
        return funcion
    return anotar


@modo("Original")
def original(img, p):
    """La imagen tal cual llega de la cam."""
    return img


@modo("Mi procesamiento", tamano=(10, 200, 40))
def mi_procesamiento(img, p):
    """Tu espacio: cambiá este código por lo que quieras hacer con el video."""
    alto, ancho = img.shape[:2]
    centro = (ancho // 2, alto // 2)
    cv2.drawMarker(img, centro, (0, 255, 255), cv2.MARKER_CROSS, p.tamano, 2)
    return img, f"Imagen de {ancho}x{alto}. Centro en {centro}."


@modo("Gris")
def gris(img, p):
    """Escala de grises: muchos algoritmos trabajan así porque es más liviano."""
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


@modo("Bordes", bajo=(0, 255, 60), alto=(0, 255, 150))
def bordes(img, p):
    """Detector de bordes Canny. Bajá las perillas para ver más bordes."""
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gris = cv2.GaussianBlur(gris, (5, 5), 0)
    return cv2.Canny(gris, p.bajo, p.alto)


@modo("Detectar color", tono_min=(0, 179, 35), tono_max=(0, 179, 85),
      saturacion_min=(0, 255, 80), brillo_min=(0, 255, 60))
def detectar_color(img, p):
    """Busca la mancha más grande de un color (arranca en verde).
    Tono: rojo 0 o 170, naranja 15, amarillo 30, verde 60, celeste 90, azul 110, violeta 140.
    Para el rojo poné tono_min 170 y tono_max 10.
    Arriba a la derecha se ve qué partes de la imagen está agarrando."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    bajo_s, bajo_v = p.saturacion_min, p.brillo_min
    if p.tono_min <= p.tono_max:
        mascara = cv2.inRange(hsv, (p.tono_min, bajo_s, bajo_v), (p.tono_max, 255, 255))
    else:  # el rojo está en las dos puntas del círculo de tonos
        mascara = (cv2.inRange(hsv, (p.tono_min, bajo_s, bajo_v), (179, 255, 255))
                   | cv2.inRange(hsv, (0, bajo_s, bajo_v), (p.tono_max, 255, 255)))
    mascara = cv2.morphologyEx(mascara, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))

    alto, ancho = img.shape[:2]
    chica = cv2.resize(mascara, (ancho // 4, alto // 4))
    img[:chica.shape[0], ancho - chica.shape[1]:] = cv2.cvtColor(chica, cv2.COLOR_GRAY2BGR)

    contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contornos = [c for c in contornos if cv2.contourArea(c) > 150]
    if not contornos:
        return img, "No veo ese color."
    mancha = max(contornos, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(mancha)
    cx, cy = x + w // 2, y + h // 2
    cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 2)
    cv2.circle(img, (cx, cy), 6, (0, 0, 255), -1)
    lado = "izquierda" if cx < ancho / 3 else "derecha" if cx > 2 * ancho / 3 else "centro"
    return img, f"Centro en x={cx}, y={cy} ({lado}). Tamaño {w}x{h}."


_anterior = {}  # imagen anterior, para comparar


@modo("Movimiento", umbral=(1, 100, 25), area_min=(10, 5000, 400))
def movimiento(img, p):
    """Marca lo que cambió desde la imagen anterior.
    umbral: cuánto tiene que cambiar un punto (más bajo = más sensible).
    area_min: tamaño mínimo para contarlo (filtra el ruido)."""
    gris = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (21, 21), 0)
    previa = _anterior.get("gris")
    _anterior["gris"] = gris
    if previa is None or previa.shape != gris.shape:
        return img, "Esperando la próxima imagen..."
    _, mascara = cv2.threshold(cv2.absdiff(previa, gris), p.umbral, 255, cv2.THRESH_BINARY)
    mascara = cv2.dilate(mascara, np.ones((5, 5), np.uint8), iterations=2)
    contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    zonas = [cv2.boundingRect(c) for c in contornos if cv2.contourArea(c) >= p.area_min]
    for x, y, w, h in zonas:
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 2)
    return img, f"Movimiento en {len(zonas)} zona(s)." if zonas else "Todo quieto."


# El modelo de YOLO se guarda acá y se conserva aunque se recargue el archivo.
_yolo = globals().get("_yolo", {})


@modo("YOLO (objetos)", confianza=(5, 95, 50))
def yolo(img, p):
    """Reconoce 80 tipos de objetos: personas, autos, perros, botellas, celulares...
    Hace falta instalarlo una vez: pip install ultralytics
    La primera vez baja el modelo (unos 6 MB) y tarda un poco en arrancar."""
    if "modelo" not in _yolo:
        try:
            from ultralytics import YOLO
        except ImportError:
            return img, "Falta instalar YOLO. En la terminal: pip install ultralytics"
        _yolo["modelo"] = YOLO("yolo11n.pt")
    r = _yolo["modelo"](img, conf=p.confianza / 100, verbose=False)[0]
    nombres = [r.names[int(c)] for c in r.boxes.cls]
    resumen = ", ".join(f"{n} x{nombres.count(n)}" for n in sorted(set(nombres)))
    return r.plot(), resumen or "No reconozco nada."
