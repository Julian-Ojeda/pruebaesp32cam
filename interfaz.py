"""
Interfaz para ver y procesar el video de la ESP32-CAM.

Uso:
    python interfaz.py                  (escribís la IP en la ventana)
    python interfaz.py 192.168.0.50     (se conecta directo)
    python interfaz.py webcam           (usa la cámara de la compu, para probar)

El procesamiento está en procesamiento.py: editalo, guardalo y la interfaz lo
recarga sola, sin cerrarla.
"""

import importlib
import sys
import threading
import time
import traceback
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace

import cv2
import numpy as np

import procesamiento
from espcam import CamaraESP

CARPETA = Path(__file__).resolve().parent
ARCHIVO_IP = CARPETA / "ultima_ip.txt"

RESOLUCIONES = {  # nombre -> valor de "framesize" en CameraWebServer
    "160x120 (QQVGA)": 1, "320x240 (QVGA)": 5, "400x296 (CIF)": 6,
    "480x320 (HVGA)": 7, "640x480 (VGA)": 8, "800x600 (SVGA)": 9,
    "1024x768 (XGA)": 10, "1280x720 (HD)": 11, "1280x1024 (SXGA)": 12,
    "1600x1200 (UXGA)": 13,
}
PERILLAS_CAM = [  # (variable de CameraWebServer, texto, mínimo, máximo)
    ("quality", "Calidad JPG (menos = mejor)", 4, 63),
    ("brightness", "Brillo", -2, 2),
    ("contrast", "Contraste", -2, 2),
    ("saturation", "Saturación", -2, 2),
    ("led_intensity", "Flash (LED)", 0, 255),
]
CASILLAS_CAM = [("hmirror", "Espejo"), ("vflip", "Dar vuelta")]
ROJO, VERDE, NARANJA, GRIS = "#c62828", "#2e7d32", "#ef6c00", "#757575"
TEXTO_INICIO = ("Escribí la IP de la ESP32-CAM y apretá Conectar.\n\n"
                "Para probar sin la cam, escribí  webcam")


def a_color(img):
    """Pasa a BGR de 8 bits lo que devuelva un modo (gris, color, True/False...)."""
    img = np.asarray(img)
    if img.dtype == bool:
        img = img.astype(np.uint8) * 255
    elif img.dtype != np.uint8:
        img = np.clip(img, 0, 255).astype(np.uint8)
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    return img


def lado_a_lado(original, procesada):
    alto = original.shape[0]
    if procesada.shape[0] != alto:
        procesada = cv2.resize(procesada, (procesada.shape[1] * alto // procesada.shape[0], alto))
    juntas = np.hstack([original, procesada])
    for x, texto in ((8, "Original"), (original.shape[1] + 8, "Procesada")):
        cv2.putText(juntas, texto, (x, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4)
        cv2.putText(juntas, texto, (x, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
    return juntas


def guardar_jpg(ruta, img):
    ruta.parent.mkdir(exist_ok=True)
    cv2.imencode(".jpg", img)[1].tofile(str(ruta))  # anda con tildes en la ruta


class Interfaz(tk.Tk):
    def __init__(self, direccion=""):
        super().__init__()
        self.title("ESP32-CAM: ver y procesar video")
        self.esc = self.winfo_fpixels("1i") / 96  # para pantallas con zoom
        ancho = min(int(1180 * self.esc), self.winfo_screenwidth() - 40)
        alto = min(int(760 * self.esc), self.winfo_screenheight() - 90)
        self.geometry(f"{ancho}x{alto}+20+10")
        self.minsize(min(int(820 * self.esc), ancho), min(int(560 * self.esc), alto))

        self.cam = CamaraESP()
        self.modos = dict(procesamiento.MODOS)
        self.modo = "Original"
        self.valores = {}          # perillas de cada modo: {modo: {perilla: valor}}
        self.ver_ambos = False
        self.resultado = None      # lo arma el hilo de procesamiento
        self.res_id = self.mostrado = 0
        self.ms = self.fps_proc = 0.0
        self.activa = False
        self.config_leida = False
        self.config_nueva = None
        self.grabador = None
        self.aviso_texto, self.aviso_hasta = "", 0
        self.archivo_mod = Path(procesamiento.__file__)
        self.fecha_mod = self.archivo_mod.stat().st_mtime
        self.cerrando = False

        self.ip_guardada = direccion
        if not direccion and ARCHIVO_IP.exists():
            self.ip_guardada = ARCHIVO_IP.read_text(encoding="utf-8").strip()
        self._armar_ventana()
        self._armar_modos()
        self._armar_perillas()
        self._habilitar_camara({})

        threading.Thread(target=self._procesar_bucle, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(15, self._refrescar)
        self.after(300, self._actualizar_estado)
        self.after(700, self._vigilar_archivo)
        if direccion:
            self.conectar()

    # ================= armado de la ventana =================

    def _armar_ventana(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        ancho_panel = int(300 * self.esc)

        # Barra de arriba: dirección y conectar
        barra = ttk.Frame(self, padding=8)
        barra.grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Label(barra, text="Dirección de la cam:").pack(side="left")
        self.var_ip = tk.StringVar(value=self.ip_guardada)
        entrada = ttk.Entry(barra, textvariable=self.var_ip, width=24, font=("Segoe UI", 11))
        entrada.pack(side="left", padx=6)
        entrada.bind("<Return>", lambda e: self.conectar())
        self.btn_conectar = ttk.Button(barra, text="Conectar", command=self.conectar)
        self.btn_conectar.pack(side="left")
        self.lbl_estado = tk.Label(barra, text="● Desconectada", fg=GRIS, font=("Segoe UI", 10, "bold"))
        self.lbl_estado.pack(side="left", padx=12)

        # Video
        self.lienzo = tk.Canvas(self, bg="#111", highlightthickness=0)
        self.lienzo.grid(row=1, column=0, sticky="nsew", padx=(8, 0))
        self.img_id = self.lienzo.create_image(0, 0)
        self.txt_id = self.lienzo.create_text(
            0, 0, fill="#bbb", font=("Segoe UI", 13), justify="center",
            text=TEXTO_INICIO)
        self.lienzo.bind("<Configure>", self._centrar_texto)
        self.foto = None

        # Panel de la derecha
        panel = ttk.Frame(self, padding=(8, 0, 8, 0), width=ancho_panel)
        panel.grid(row=1, column=1, sticky="ns")
        marco_res = ttk.LabelFrame(panel, text="Resultado", padding=6)
        marco_res.pack(side="bottom", fill="x", pady=(0, 8))
        botones = ttk.Frame(panel)
        botones.pack(side="bottom", fill="x", pady=8)
        pestanas = ttk.Notebook(panel)
        pestanas.pack(fill="both", expand=True)

        # Pestaña Procesamiento
        p1 = ttk.Frame(pestanas, padding=8)
        pestanas.add(p1, text="Procesamiento")
        ttk.Label(p1, text="Modo").pack(anchor="w")
        self.var_modo = tk.StringVar(value=self.modo)
        self.combo_modo = ttk.Combobox(p1, textvariable=self.var_modo, state="readonly",
                                       font=("Segoe UI", 11))
        self.combo_modo.pack(fill="x")
        self.combo_modo.bind("<<ComboboxSelected>>", lambda e: self._cambiar_modo())
        self.marco_perillas = ttk.LabelFrame(p1, text="Perillas", padding=6)
        self.marco_perillas.pack(fill="x", pady=8)
        self.var_ambos = tk.BooleanVar(value=False)
        ttk.Checkbutton(p1, text="Ver original al lado", variable=self.var_ambos,
                        command=lambda: setattr(self, "ver_ambos", self.var_ambos.get())).pack(anchor="w")
        ttk.Label(p1, foreground=GRIS, wraplength=ancho_panel - 30,
                  text="Para cambiar o agregar modos, editá procesamiento.py "
                       "y guardalo: se recarga solo.").pack(anchor="w", pady=(10, 0))

        # Pestaña Cámara
        p2 = ttk.Frame(pestanas, padding=8)
        pestanas.add(p2, text="Cámara")
        ttk.Label(p2, text="Resolución").pack(anchor="w")
        self.var_res = tk.StringVar()
        self.combo_res = ttk.Combobox(p2, textvariable=self.var_res, values=list(RESOLUCIONES),
                                      state="readonly")
        self.combo_res.pack(fill="x", pady=(0, 6))
        self.combo_res.bind("<<ComboboxSelected>>",
                            lambda e: self._enviar("framesize", RESOLUCIONES[self.var_res.get()]))
        self.perillas_cam = {}
        for var, texto, minimo, maximo in PERILLAS_CAM:
            escala = tk.Scale(p2, label=texto, from_=minimo, to=maximo, orient="horizontal")
            escala.bind("<ButtonRelease-1>", lambda e, v=var: self._soltar_perilla(v, e.widget))
            escala.pack(fill="x")
            self.perillas_cam[var] = escala
        self.casillas_cam = {}
        for var, texto in CASILLAS_CAM:
            valor = tk.IntVar()
            casilla = ttk.Checkbutton(p2, text=texto, variable=valor,
                                      command=lambda v=var, x=valor: self._enviar(v, x.get()))
            casilla.pack(anchor="w")
            self.casillas_cam[var] = (casilla, valor)
        self.lbl_cam = ttk.Label(p2, foreground=GRIS, wraplength=ancho_panel - 30)
        self.lbl_cam.pack(anchor="w", pady=(10, 0))

        # Botones y resultado (siempre visibles)
        ttk.Button(botones, text="Sacar foto", command=self.sacar_foto).pack(side="left", expand=True, fill="x")
        self.btn_grabar = ttk.Button(botones, text="Grabar video", command=self.grabar)
        self.btn_grabar.pack(side="left", expand=True, fill="x", padx=(6, 0))
        self.lbl_error = tk.Label(marco_res, fg=ROJO, wraplength=ancho_panel - 30, justify="left", anchor="w")
        self.lbl_resultado = tk.Label(marco_res, text="—", wraplength=ancho_panel - 30,
                                      justify="left", anchor="w", font=("Segoe UI", 10))
        self.lbl_resultado.pack(fill="x")

        # Barra de abajo
        self.lbl_info = ttk.Label(self, padding=(8, 4), foreground=GRIS, text="Sin video")
        self.lbl_info.grid(row=2, column=0, columnspan=2, sticky="ew")

    def _centrar_texto(self, evento):
        self.lienzo.coords(self.txt_id, evento.width // 2, evento.height // 2)
        self.lienzo.itemconfigure(self.txt_id, width=max(100, evento.width - 60))
        self.lienzo.coords(self.img_id, evento.width // 2, evento.height // 2)

    def _armar_modos(self):
        self.combo_modo.config(values=list(self.modos))

    def _cambiar_modo(self):
        self.modo = self.var_modo.get()
        self._armar_perillas()

    def _armar_perillas(self):
        marco = self.marco_perillas
        for w in marco.winfo_children():
            w.destroy()
        funcion, perillas = self.modos[self.modo]
        ayuda = " ".join((funcion.__doc__ or "").split())
        if ayuda:
            ttk.Label(marco, text=ayuda, foreground=GRIS,
                      wraplength=int(270 * self.esc)).pack(anchor="w", pady=(0, 4))
        anteriores = self.valores.get(self.modo, {})
        nuevos = {}
        for nombre, rango in perillas.items():
            try:
                minimo, maximo, inicial = (int(x) for x in rango)
            except (TypeError, ValueError):
                ttk.Label(marco, foreground=ROJO, wraplength=int(270 * self.esc),
                          text=f"La perilla {nombre}={rango!r} está mal escrita: "
                               f"tiene que ser (mínimo, máximo, inicial).").pack(anchor="w")
                continue
            valor = min(max(anteriores.get(nombre, inicial), min(minimo, maximo)), max(minimo, maximo))
            nuevos[nombre] = valor
            escala = tk.Scale(marco, label=nombre.replace("_", " "), from_=minimo, to=maximo,
                              orient="horizontal",
                              command=lambda v, n=nombre: self._mover_perilla(n, v))
            escala.set(valor)
            escala.pack(fill="x")
        self.valores[self.modo] = nuevos
        if not perillas and not ayuda:
            ttk.Label(marco, text="Este modo no tiene perillas.", foreground=GRIS).pack(anchor="w")

    def _mover_perilla(self, nombre, valor):
        self.valores.setdefault(self.modo, {})[nombre] = int(float(valor))

    # ================= conexión y cámara =================

    def conectar(self):
        if self.activa:
            self.cam.desconectar()
            self.activa = False
            self.btn_conectar.config(text="Conectar")
            self._habilitar_camara({})
            self.lienzo.itemconfigure(self.img_id, image="")
            self.lbl_resultado.config(text="—", fg="black")
            return
        direccion = self.var_ip.get().strip()
        if not direccion:
            self.avisar("Escribí la IP que muestra el Monitor Serie de la cam.")
            return
        try:
            self.cam.conectar(direccion)
        except ValueError:
            self.avisar(f"La dirección «{direccion}» no se entiende. Ejemplo: 192.168.0.50")
            return
        try:
            ARCHIVO_IP.write_text(direccion, encoding="utf-8")
        except OSError:
            pass
        self.activa = True
        self.config_leida = False
        self.btn_conectar.config(text="Desconectar")

    def _leer_config(self):
        try:
            self.config_nueva = self.cam.configuracion()
        except Exception as e:
            self.config_nueva = {}
            self.avisar(f"No pude leer la configuración de la cam: {e}")

    def _habilitar_camara(self, cfg):
        """Pone los controles de la cam con sus valores actuales (o los apaga)."""
        for var, escala in self.perillas_cam.items():
            if var in cfg:
                escala.config(state="normal", fg="black")
                escala.set(cfg[var])
            else:
                escala.config(state="disabled", fg=GRIS)
        for var, (casilla, valor) in self.casillas_cam.items():
            if var in cfg:
                valor.set(int(cfg[var]))
            casilla.config(state="normal" if var in cfg else "disabled")
        nombre = next((n for n, v in RESOLUCIONES.items() if v == cfg.get("framesize")), "")
        self.var_res.set(nombre)
        self.combo_res.config(state="readonly" if "framesize" in cfg else "disabled")
        if cfg:
            self.lbl_cam.config(text="Los cambios se aplican en la cam al soltar la perilla. "
                                     "Ojo: el flash consume mucho; si la cam se reinicia, bajalo.")
        elif self.cam.es_webcam and self.activa:
            self.lbl_cam.config(text="Con la cámara de la compu no hay controles.")
        else:
            self.lbl_cam.config(text="Conectate a la cam para cambiar su configuración.")

    def _soltar_perilla(self, variable, escala):
        if str(escala.cget("state")) == "normal":
            self._enviar(variable, escala.get())

    def _enviar(self, variable, valor):
        def tarea():
            try:
                self.cam.control(variable, valor)
                self.avisar(f"Cámara: {variable} = {valor}")
            except Exception as e:
                self.avisar(f"No pude cambiar {variable}: {e}")
        threading.Thread(target=tarea, daemon=True).start()

    def avisar(self, texto, segundos=4):
        self.aviso_texto, self.aviso_hasta = texto, time.time() + segundos

    # ================= procesamiento (hilo aparte) =================

    def _procesar_bucle(self):
        visto, cuenta, t0, ultimo_error = -1, 0, time.time(), ""
        while not self.cerrando:
            frame, fid = self.cam.frame, self.cam.frame_id
            if frame is None or fid == visto:
                time.sleep(0.004)
                continue
            visto = fid
            modo = self.modo
            funcion = self.modos.get(modo, (None,))[0]
            p = SimpleNamespace(**self.valores.get(modo, {}))
            texto, error = "", False
            t = time.perf_counter()
            try:
                salida = funcion(frame.copy(), p)
                if isinstance(salida, tuple):
                    salida, texto = salida
                vista = a_color(salida)
            except Exception as e:
                vista, error = frame, True
                texto = f"Error en «{modo}»: {type(e).__name__}: {e}"
                if texto != ultimo_error:  # no llenar la consola con el mismo error
                    traceback.print_exc()
            ultimo_error = texto if error else ""
            self.ms = (time.perf_counter() - t) * 1000
            if self.ver_ambos and modo != "Original":
                vista = lado_a_lado(frame, vista)
            self.resultado = (vista, frame, str(texto), error)
            self.res_id += 1
            cuenta += 1
            if time.time() - t0 >= 1:
                self.fps_proc, cuenta, t0 = cuenta / (time.time() - t0), 0, time.time()

    # ================= pantalla (hilo principal) =================

    def _refrescar(self):
        if self.cerrando:
            return
        r = self.resultado
        if r is not None and self.res_id != self.mostrado and self.cam.conectada:
            self.mostrado = self.res_id
            vista, _, texto, error = r
            self._mostrar(vista)
            self.lbl_resultado.config(text=texto or "—", fg=ROJO if error else "black")
            if self.grabador:
                if (vista.shape[1], vista.shape[0]) != self.tam_grab:
                    vista = cv2.resize(vista, self.tam_grab)
                self.grabador.write(vista)
        self.after(15, self._refrescar)

    def _mostrar(self, img):
        ancho, alto = self.lienzo.winfo_width(), self.lienzo.winfo_height()
        h, w = img.shape[:2]
        escala = min(ancho / w, alto / h) if ancho > 20 and alto > 20 else 1
        if abs(escala - 1) > 0.02:
            tam = (max(1, int(w * escala)), max(1, int(h * escala)))
            img = cv2.resize(img, tam, interpolation=cv2.INTER_AREA if escala < 1 else cv2.INTER_LINEAR)
            h, w = img.shape[:2]
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        self.foto = tk.PhotoImage(width=w, height=h, data=b"P6 %d %d 255 " % (w, h) + rgb.tobytes(),
                                  format="PPM")
        self.lienzo.itemconfigure(self.img_id, image=self.foto)
        self.lienzo.itemconfigure(self.txt_id, state="hidden")

    def _actualizar_estado(self):
        if self.cerrando:
            return
        cam = self.cam
        if cam.conectada:
            color = VERDE
        elif not self.activa:
            color = GRIS
        else:
            color = NARANJA if cam.estado.startswith("Conectando") else ROJO
        estado = cam.estado if len(cam.estado) < 70 else cam.estado[:67] + "..."
        self.lbl_estado.config(text=f"● {estado}", fg=color)

        if not cam.conectada:
            self.config_leida = False
            self.lienzo.itemconfigure(self.img_id, image="")
            self.lienzo.itemconfigure(self.txt_id, state="normal")
            if not self.activa:
                texto = TEXTO_INICIO
            elif cam.estado.startswith("Conectando"):
                texto = "Conectando..."
            else:
                texto = (f"{cam.estado}\n\nReintento cada 2 segundos. Revisá que:\n"
                         "• la IP sea la que mostró el Monitor Serie\n"
                         "• la compu esté en la misma red WiFi que la cam\n"
                         "• el video no esté abierto en el navegador (atiende de a uno)")
            self.lienzo.itemconfigure(self.txt_id, text=texto)

        # Leer la configuración de la cam una vez por conexión
        if cam.conectada and not self.config_leida:
            self.config_leida = True
            threading.Thread(target=self._leer_config, daemon=True).start()
        if self.config_nueva is not None:
            if self.activa:
                self._habilitar_camara(self.config_nueva)
            self.config_nueva = None

        partes = []
        if cam.conectada and self.resultado:
            h, w = self.resultado[1].shape[:2]
            partes.append(f"{w}x{h}")
            partes.append(f"llegan {cam.fps:.1f} imágenes/s")
            if cam.kb:
                partes.append(f"{cam.kb:.0f} KB cada una")
            partes.append(f"procesa {self.fps_proc:.1f}/s ({self.ms:.0f} ms)")
        if self.grabador:
            partes.append(f"● GRABANDO {time.time() - self.t_grab:.0f} s")
        if time.time() < self.aviso_hasta:
            partes.append(self.aviso_texto)
        self.lbl_info.config(text="   ·   ".join(partes) or "Sin video")
        self.after(300, self._actualizar_estado)

    # ================= recarga de procesamiento.py =================

    def _vigilar_archivo(self):
        if self.cerrando:
            return
        try:
            fecha = self.archivo_mod.stat().st_mtime
        except OSError:
            fecha = self.fecha_mod
        if fecha != self.fecha_mod:
            self.fecha_mod = fecha
            self.recargar()
        self.after(700, self._vigilar_archivo)

    def recargar(self):
        try:
            importlib.reload(procesamiento)
            modos = dict(procesamiento.MODOS)
            if not modos:
                raise ValueError("no quedó ningún modo definido")
        except Exception as e:
            traceback.print_exc()
            self.lbl_error.config(text=f"procesamiento.py tiene un error, sigo usando la versión "
                                       f"anterior:\n{type(e).__name__}: {e}")
            self.lbl_error.pack(fill="x", before=self.lbl_resultado, pady=(0, 6))
            return
        self.lbl_error.config(text="")
        self.lbl_error.pack_forget()
        self.modos = modos
        if self.modo not in modos:
            self.modo = next(iter(modos))
            self.var_modo.set(self.modo)
        self._armar_modos()
        self._armar_perillas()
        self.avisar("procesamiento.py recargado")

    # ================= foto, video y salida =================

    def sacar_foto(self):
        if not (self.cam.conectada and self.resultado):
            self.avisar("Todavía no hay imagen.")
            return
        vista, original, _, _ = self.resultado
        nombre = time.strftime("foto_%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}"
        guardar_jpg(CARPETA / "fotos" / f"{nombre}.jpg", original)
        if self.modo != "Original":
            guardar_jpg(CARPETA / "fotos" / f"{nombre}_procesada.jpg", vista)
        self.avisar(f"Foto guardada en fotos/{nombre}.jpg")

    def grabar(self):
        if self.grabador:
            self.grabador.release()
            self.grabador = None
            self.btn_grabar.config(text="Grabar video")
            self.avisar(f"Video guardado en grabaciones/{self.ruta_grab.name}", 6)
            return
        if not (self.cam.conectada and self.resultado):
            self.avisar("Todavía no hay imagen.")
            return
        vista = self.resultado[0]
        self.tam_grab = (vista.shape[1], vista.shape[0])
        (CARPETA / "grabaciones").mkdir(exist_ok=True)
        self.ruta_grab = CARPETA / "grabaciones" / time.strftime("video_%Y%m%d_%H%M%S.mp4")
        fps = max(5, round(self.fps_proc or 10))
        grabador = cv2.VideoWriter(str(self.ruta_grab), cv2.VideoWriter.fourcc(*"mp4v"), fps, self.tam_grab)
        if not grabador.isOpened():
            self.avisar("No pude empezar a grabar el video.")
            return
        self.grabador, self.t_grab = grabador, time.time()
        self.btn_grabar.config(text="■ Parar grabación")

    def cerrar(self):
        self.cerrando = True
        self.cam.desconectar()
        if self.grabador:
            self.grabador.release()
        self.destroy()


if __name__ == "__main__":
    try:  # que se vea nítido en pantallas con zoom de Windows
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    Interfaz(sys.argv[1] if len(sys.argv) > 1 else "").mainloop()
