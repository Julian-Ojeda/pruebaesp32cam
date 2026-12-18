# ESP32-CAM → PC (cargada con un Arduino Uno)

Ver en la compu, por WiFi, el video de una **ESP32-CAM (AI Thinker)**.
Para subirle el programa a la cam se usa un **Arduino Uno como puente USB-Serial**, sin necesidad de la placa programadora ESP32-CAM-MB.

> **Importante:** el video **no pasa por el Arduino**. La cam lo manda por WiFi directo a la PC.
> El Uno solo sirve como "cable" para subir el programa y ver la IP en el Monitor Serie.

## Materiales

- ESP32-CAM AI Thinker
- Arduino Uno y su cable USB
- Resistencias de 1 kΩ y 2 kΩ (o 2,2 kΩ) para el divisor de tensión
- Fuente de 5 V para la cam, con **GND común** con el Uno
- Cables dupont
- PC con Python 3 y una red WiFi de **2,4 GHz** (la de 5 GHz no anda)

## Conexiones

```
                         ESP32-CAM (vista del lado de la cámara)
                         ┌─────────────────────┐
                         │    ┌───────────┐    │
                         │    │    (O)    │    │
                         │    │  cámara   │    │
                         │    └───────────┘    │
                   IO4 ●─┤                     ├─● GND
                   IO2 ●─┤                     ├─● U0T ───────────────────> Uno pin 1 (TX)
                  IO14 ●─┤                     ├─● U0R <──────┬──[1kΩ]───── Uno pin 0 (RX)
                  IO15 ●─┤                     ├─● VCC        │
                  IO13 ●─┤                     ├─● GND ─┐   [2kΩ]
                  IO12 ●─┤                     ├─● IO0 ─┘     │    <- puente solo para subir
GND fuente + Uno ─ GND ●─┤                     ├─● IO16       └──────────── Uno GND
   5V fuente ────── 5V ●─┤                     ├─● 3V3
                         └─────────────────────┘

                         ARDUINO UNO:   RESET ── GND      USB ── PC
```

| ESP32-CAM | Arduino Uno | Para qué |
|---|---|---|
| U0T (TX) | pin 1 (TX) | La cam le manda datos a la PC |
| U0R (RX) | pin 0 (RX), con divisor 1 kΩ / 2 kΩ | La PC le manda el programa a la cam (de 5 V a unos 3,3 V) |
| GND | GND | Masa común |
| IO0 → GND de la cam | — | **Solo mientras se sube el programa** |
| — | RESET → GND | Apaga el chip del Uno para que funcione como cable |
| 5V y GND | — | De la fuente |

El orden de pines es el de la AI Thinker. Antes de conectar, confirmalo con los nombres impresos en tu placa.

**¿Por qué TX con TX y RX con RX, sin cruzar?** Con el RESET del Uno a GND, el chip del Arduino queda apagado y la cam habla directo con el chip USB de la placa. Los nombres TX y RX impresos en el Uno están puestos desde el punto de vista del chip apagado, así que para la cam quedan al revés.

**¿Por qué el puente de IO0 a GND?** Al arrancar, la ESP32 revisa IO0. Si está en GND entra en modo carga y se queda esperando un programa nuevo. Si está suelto ejecuta el programa que tiene guardado. Además, en la AI Thinker la cámara también usa IO0. Por eso el puente se pone para subir y se saca después.

El Uno **no necesita ningún programa**: con el RESET a GND no arranca, así que da igual lo que tenga cargado. Si preferís no puentear el RESET, cargale el ejemplo *BareMinimum*. Lo que no hay que cargarle es un programa que use `Serial`.

## 1. Subir el programa a la ESP32-CAM

1. En el Arduino IDE, instalá las placas **esp32 de Espressif**: Herramientas → Placa → Gestor de placas → buscar "esp32".
2. Abrí Archivo → Ejemplos → ESP32 → Camera → **CameraWebServer**.
3. En el código:
   - Dejá activa la línea `#define CAMERA_MODEL_AI_THINKER` y comentá las demás.
   - Poné el nombre (`ssid`) y la contraseña (`password`) de tu WiFi de 2,4 GHz.
4. En Herramientas:
   - Placa: **AI Thinker ESP32-CAM**
   - Puerto: el COM del Uno
   - Partition Scheme: **Huge APP**
   - Upload Speed: **115200**
5. Poné el puente de IO0 a GND.
6. Apretá Subir. Cuando aparezca `Connecting....`, apretá el botón **RST** de la cam.
7. Cuando termine de subir, **sacá el puente de IO0** y apretá RST de nuevo.
8. Abrí el Monitor Serie a **115200**. Vas a ver algo como:
   ```
   Camera Ready! Use 'http://192.168.0.50' to connect
   ```

Para probar rápido, abrí esa dirección en el navegador y apretá **Start Stream**.

## 2. Ver el video en la PC con Python

Instalar las dependencias (una sola vez):

```
pip install -r requirements.txt
```

Ejecutar, con la IP que mostró el Monitor Serie:

```
python ver_espcam.py 192.168.0.50
```

Si lo ejecutás sin la IP, el programa te la pide.

| Tecla | Acción |
|---|---|
| ESC o q | Salir |
| s | Guardar una foto en la carpeta `fotos/` |

El programa:
- Lee el video de `http://IP:81/stream`.
- Muestra siempre la imagen más nueva, para que no se acumule retraso.
- Indica la resolución y los FPS.
- Si se corta la conexión, se reconecta solo.

La cam atiende **un solo cliente de video a la vez**: si tenés el stream abierto en el navegador, cerralo antes de correr el script.

## 3. Interfaz para ver y procesar el video

```
python interfaz.py 192.168.0.50
```

Si no le pasás la IP, la escribís en la ventana; se acuerda de la última. Con `python interfaz.py webcam` usa la cámara de la compu, para probar el procesamiento sin la ESP32-CAM.

- **Pestaña Procesamiento:** elegís un modo (Original, Gris, Bordes, Detectar color, Movimiento, YOLO o *Mi procesamiento*) y lo ajustás con sus perillas. *Ver original al lado* muestra las dos imágenes juntas.
- **Pestaña Cámara:** resolución, calidad, brillo, contraste, saturación, flash, espejo y dar vuelta. Es lo mismo que la página web de la cam.
- **Sacar foto** guarda en `fotos/` la imagen original y, si hay un modo activo, también la procesada. **Grabar video** guarda en `grabaciones/` lo que se ve.
- **Resultado** muestra lo que devuelve el modo, por ejemplo dónde está el objeto de color. La barra de abajo muestra la resolución, cuántas imágenes llegan por segundo, cuánto pesa cada una y cuánto tarda el procesamiento.

### Trabajar el video

Todo el procesamiento está en [`procesamiento.py`](procesamiento.py). Cada modo es una función que recibe la imagen y devuelve la imagen procesada. Puede devolver además un texto, que aparece en *Resultado*:

```python
@modo("Blanco y negro", umbral=(0, 255, 128))   # perilla = (mínimo, máximo, inicial)
def blanco_y_negro(img, p):
    gris = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, bn = cv2.threshold(gris, p.umbral, 255, cv2.THRESH_BINARY)
    return bn, f"Umbral en {p.umbral}"
```

Guardá el archivo y la interfaz lo recarga sola, sin cerrarla. Si el código tiene un error, lo muestra en rojo y sigue andando con la versión anterior. Para arrancar, editá el modo *Mi procesamiento*.

El modo YOLO necesita `pip install ultralytics` (una sola vez). La primera vez baja el modelo, de unos 6 MB.

Archivos:

| Archivo | Qué hace |
|---|---|
| `interfaz.py` | La ventana |
| `procesamiento.py` | Los modos: **acá se trabaja** |
| `espcam.py` | Recibe el video y cambia la configuración de la cam |
| `ver_espcam.py` | Visor simple, sin interfaz |

## Problemas comunes

| Síntoma | Qué revisar |
|---|---|
| `Failed to connect` / `No serial data received` al subir | El puente IO0–GND, apretar RST en `Connecting....`, el RESET del Uno a GND. Probá invertir U0T y U0R. |
| `Brownout detector was triggered` o la cam se reinicia sola | Le falta corriente. Usá una fuente de 5 V aparte, no el 5 V del Uno. |
| `Camera init failed` | Revisá el modelo (`CAMERA_MODEL_AI_THINKER`) y el flex de la cámara bien encajado. |
| Se queda en `waiting for download` | Quedó puesto el puente IO0–GND. Sacalo y apretá RST. |
| No aparece la IP / no conecta al WiFi | La red tiene que ser de 2,4 GHz. Revisá el ssid y la contraseña. |
| El script dice "Sin conexión" | Que la PC esté en la misma red, que la IP sea la correcta y que el navegador no tenga el stream abierto. |
| El video va lento | Bajá la resolución desde la página web de la cam (QVGA o VGA). |
