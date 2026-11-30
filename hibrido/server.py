#!/usr/bin/env python3
"""
Servidor local de la Alarma de Diario (versión híbrida).

Arranca en http://localhost:8000 y:
  - captura de la cámara con OpenCV
  - corre el pipeline híbrido: color + modelo (YOLO-World u OWLv2), en detector.py
  - sirve la UI web y transmite video + estado por WebSocket
  - registra cada alarma en capturas/detecciones.csv y, si está activo,
    dispara el webhook de n8n que ya usaba el proyecto original

Todo corre en localhost. No necesita internet una vez descargado el modelo.

Uso:
    python server.py
    python server.py --camara 1 --puerto 8080
    python server.py --modo solo_color      # sin modelo, como el proyecto viejo
    python server.py --modo-prueba          # servidor web sin modelo ni cámara
    python server.py --motor claude         # verifica con Claude (necesita ANTHROPIC_API_KEY)
    python server.py --motor openrouter     # verifica vía OpenRouter (necesita OPENROUTER_API_KEY)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import json
import time
from datetime import datetime
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import cv2
import numpy as np
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

try:
    from camara_stream import CamaraStream
    from detector import DetectorHibrido, Estado
    from ptz_control import ControladorPTZ
except ImportError:
    from hibrido.camara_stream import CamaraStream
    from hibrido.detector import DetectorHibrido, Estado
    from hibrido.ptz_control import ControladorPTZ

RUTA_CONFIG = RAIZ / "config.json"

COLUMNAS_CSV = [
    "timestamp", "estado", "veredicto", "score_final",
    "color_ok", "color_delta_e", "color_papel", "color_area",
    "modelo_ok", "confianza", "captura",
]


class Aplicacion:
    def __init__(self, config: dict, crear_carpeta_capturas: bool = True):
        self.cfg = config
        self.detector = DetectorHibrido(config)
        self.camara_stream: CamaraStream | None = None
        self.ultimo_frame: np.ndarray | None = None
        self.ultimo_resultado = None
        self.clientes: set[WebSocket] = set()
        self.corriendo = False
        self.tarea_inferencia: asyncio.Task | None = None
        self._ultimo_ping_telemetria: float = 0.0
        cfg_ptz = self.cfg.get("camara", {}).get("ptz", {})
        self.controlador_ptz = ControladorPTZ(
            ip=cfg_ptz.get("ip", "192.168.10.188"),
            puerto=cfg_ptz.get("puerto", 80),
            usuario=cfg_ptz.get("usuario", "admin"),
            clave=cfg_ptz.get("clave", "admin"),
        )
        self.carpeta_capturas = RAIZ / config["guardado"]["carpeta"]
        if crear_carpeta_capturas:
            self.carpeta_capturas.mkdir(exist_ok=True)

    # ------------------------------------------------------------- cámara
    def abrir_camara(self) -> None:
        cfg_cam = self.cfg.get("camara", {})
        origen = cfg_cam.get("origen", cfg_cam.get("indice", 0))
        ancho = cfg_cam.get("ancho", 1280)
        alto = cfg_cam.get("alto", 720)
        fps = cfg_cam.get("fps_captura", 25)

        print(f"[camara] Inicializando captura multihilo para origen: {origen} ({ancho}x{alto} @ {fps}fps)")
        self.camara_stream = CamaraStream(
            origen=origen,
            ancho=ancho,
            alto=alto,
            fps_deseado=fps,
            reintentar_reconexion=True,
            intervalo_reintento=2.0,
        )
        self.camara_stream.iniciar()

        roi = self.cfg.get("roi", {})
        if roi.get("activa"):
            self.detector.set_roi(roi["puntos"], alto, ancho)
            print("[roi] activa")

    async def difundir_espera_camara(self, estado_cam: dict) -> None:
        if not self.clientes:
            return
        payload = {
            "tipo": "espera_camara",
            "mensaje": f"Esperando señal de video ({estado_cam.get('origen', '')})...",
            "camara": estado_cam,
        }
        msg = json.dumps(payload)
        muertos = set()
        for ws in self.clientes:
            try:
                await ws.send_text(msg)
            except Exception:
                muertos.add(ws)
        self.clientes -= muertos

    # ------------------------------------------------------------ bucle
    async def bucle(self) -> None:
        self.corriendo = True
        intervalo = 1.0 / max(1, self.cfg.get("camara", {}).get("fps_captura", 25))

        while self.corriendo:
            t0 = time.time()
            if self.camara_stream is None:
                await asyncio.sleep(0.2)
                continue

            ok, frame = self.camara_stream.leer()
            if not ok or frame is None:
                ahora = time.time()
                if ahora - self._ultimo_ping_telemetria > 1.0:
                    self._ultimo_ping_telemetria = ahora
                    estado_cam = self.camara_stream.obtener_estado()
                    await self.difundir_espera_camara(estado_cam)
                await asyncio.sleep(0.04)
                continue

            self.ultimo_frame = frame
            try:
                resultado = await asyncio.to_thread(self.detector.procesar, frame)
            except Exception as e:
                import traceback
                print(f"[error] fallo procesando el frame: {e}")
                traceback.print_exc()
                self.detector.confirmaciones = 0
                await asyncio.sleep(2.0)
                continue

            if self.detector.pedido_inferencia and self.tarea_inferencia is None:
                self.detector.pedido_inferencia = False
                self.detector.inferencia_activa = True
                self.detector.ultima_inferencia = time.time()
                self.tarea_inferencia = asyncio.create_task(self.inferir(frame.copy()))

            alarma_nueva = (
                resultado.estado == Estado.DIARIO
                and (self.ultimo_resultado is None
                     or self.ultimo_resultado.estado != Estado.DIARIO)
            )
            if alarma_nueva:
                ruta = self.guardar_captura(frame, resultado)
                self.registrar_csv(resultado, ruta)
                self.avisar_webhook(resultado)
                print(f"\a[ALARMA] {self.detector.nombre} detectado — {resultado.veredicto}")

            self.ultimo_resultado = resultado
            await self.transmitir(frame, resultado, alarma_nueva)

            demora = intervalo - (time.time() - t0)
            if demora > 0:
                await asyncio.sleep(demora)

    async def inferir(self, frame: np.ndarray) -> None:
        """Corre el modelo en un hilo aparte, sin frenar la captura de video."""
        t0 = time.time()
        try:
            conf, cajas = await asyncio.to_thread(
                self.detector.consultar_modelo, frame
            )
            self.detector.resolver_inferencia(conf, cajas)
            print(f"[inferencia] {time.time() - t0:.1f}s  conf={conf:.2f}  "
                  f"cajas={len(cajas)}")
        except Exception as e:
            import traceback

            print(f"[error] inferencia fallida: {e}")
            traceback.print_exc()
        finally:
            self.detector.inferencia_activa = False
            self.tarea_inferencia = None

    # ------------------------------------------------------------ registro
    def guardar_captura(self, frame: np.ndarray, resultado) -> str:
        if not self.cfg["guardado"]["guardar_capturas"]:
            return ""
        sello = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = "".join(c if c.isalnum() else "_" for c in self.detector.nombre)
        ruta = self.carpeta_capturas / f"{slug}_{sello}.jpg"
        cv2.imwrite(str(ruta), anotar(frame.copy(), resultado.cajas))
        print(f"[captura] guardada en {ruta}")
        return str(ruta)

    def registrar_csv(self, resultado, ruta_captura: str) -> None:
        if not self.cfg["guardado"].get("guardar_csv", True):
            return
        destino = self.carpeta_capturas / "detecciones.csv"
        nuevo = not destino.exists()
        with open(destino, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if nuevo:
                w.writerow(COLUMNAS_CSV)
            w.writerow([
                datetime.now().isoformat(timespec="seconds"),
                resultado.estado.value, resultado.veredicto, resultado.score_final,
                resultado.color_ok, resultado.color_delta_e,
                resultado.color_papel, resultado.color_area,
                resultado.modelo_ok, resultado.confianza, ruta_captura,
            ])

    def avisar_webhook(self, resultado) -> None:
        cfg = self.cfg.get("webhook", {})
        if not cfg.get("activo"):
            return
        try:
            import requests

            requests.post(
                cfg["url"],
                json={
                    "estado": "Diario detectado",
                    "veredicto": resultado.veredicto,
                    "score": resultado.score_final,
                    "confianza_modelo": resultado.confianza,
                    "delta_e": resultado.color_delta_e,
                },
                timeout=5,
            )
        except Exception as e:
            print(f"[webhook] no pude avisar a n8n: {e}")

    # ------------------------------------------------------- transmisión
    async def transmitir(self, frame, resultado, alarma_nueva: bool) -> None:
        if not self.clientes:
            return

        chico = cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1])))
        escala = 640 / frame.shape[1]
        ok, buf = cv2.imencode(".jpg", chico, [cv2.IMWRITE_JPEG_QUALITY, 70])
        if not ok:
            return

        payload = {
            "tipo": "frame",
            "imagen": base64.b64encode(buf).decode("ascii"),
            "estado": resultado.estado.value,
            "mensaje": resultado.mensaje,
            "movimiento": round(resultado.movimiento, 4),
            "diferencia_fondo": round(resultado.color_cobertura, 4),
            "color_cambio": resultado.color_cambio,
            "color_score": resultado.color_score,
            "color_delta_e": resultado.color_delta_e,
            "color_papel": resultado.color_papel,
            "color_area": resultado.color_area,
            "color_ok": resultado.color_ok,
            "confianza": round(resultado.confianza, 3),
            "modelo_ok": resultado.modelo_ok,
            "score_final": resultado.score_final,
            "veredicto": resultado.veredicto,
            "confirmaciones": resultado.confirmaciones,
            "proximo_chequeo": resultado.proximo_chequeo,
            "alarma": alarma_nueva,
            "camara": self.camara_stream.obtener_estado() if self.camara_stream else None,
            "cajas": [
                {
                    "x1": c["x1"] * escala, "y1": c["y1"] * escala,
                    "x2": c["x2"] * escala, "y2": c["y2"] * escala,
                    "label": c["label"], "conf": c["conf"],
                    "origen": c.get("origen", "modelo"),
                }
                for c in resultado.cajas
            ],
        }
        mensaje = json.dumps(payload)
        muertos = set()
        for ws in self.clientes:
            try:
                await ws.send_text(mensaje)
            except Exception:
                muertos.add(ws)
        self.clientes -= muertos


def anotar(img: np.ndarray, cajas: list) -> np.ndarray:
    """Dibuja las cajas de los dos validadores: color en cian, modelo en verde."""
    for c in cajas:
        es_color = c.get("origen") == "color"
        tono = (255, 200, 0) if es_color else (0, 200, 0)
        p1 = (int(c["x1"]), int(c["y1"]))
        p2 = (int(c["x2"]), int(c["y2"]))
        cv2.rectangle(img, p1, p2, tono, 3)
        cv2.putText(
            img, f"{c['label']} {c['conf']:.2f}",
            (p1[0], max(20, p1[1] - 8)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.7, tono, 2,
        )
    return img


# ------------------------------------------------------------------ FastAPI
def crear_app(config: dict, modo_prueba: bool = False) -> tuple[FastAPI, Aplicacion]:
    estado = Aplicacion(config, crear_carpeta_capturas=not modo_prueba)
    app = FastAPI(title="Alarma de Diario — híbrido")

    def guardar_config() -> None:
        RUTA_CONFIG.write_text(json.dumps(config, indent=2, ensure_ascii=False))

    def seccion_motor() -> dict:
        """Dónde se guardan umbral y resolución: cada motor tiene los suyos."""
        m = config["modelo"]
        return m.setdefault(m["motor"], {}) if m.get("motor") else m

    @app.on_event("startup")
    async def arrancar():
        if modo_prueba:
            print("[prueba] modo de prueba: no cargo modelos ni abro la cámara")
            return
        try:
            estado.detector.cargar_modelo()
        except Exception as e:
            print(f"[alerta] Falló carga del modelo: {e}. Continuando con captura y detector de color...")
        estado.abrir_camara()
        asyncio.create_task(estado.bucle())

    @app.on_event("shutdown")
    async def apagar():
        estado.corriendo = False
        if estado.camara_stream:
            estado.camara_stream.detener()

    @app.get("/")
    async def index():
        return FileResponse(RAIZ / "static" / "index.html")

    @app.get("/api/config")
    async def get_config():
        return config

    @app.post("/api/camara")
    async def api_cambiar_camara(datos: dict):
        """Conmuta la fuente de captura (webcam o stream SRT/RTMP/RTSP) en caliente."""
        origen = datos.get("origen")
        if origen is None:
            return {"ok": False, "error": "Parámetro 'origen' requerido"}
        origen_str = str(origen).strip()
        if origen_str.isdigit():
            val = int(origen_str)
            config["camara"]["indice"] = val
            config["camara"]["origen"] = val
            config["camara"]["tipo"] = "webcam"
        else:
            if "://" not in origen_str and ":" in origen_str:
                origen_str = f"srt://{origen_str}"
            config["camara"]["origen"] = origen_str
            config["camara"]["tipo"] = "srt" if origen_str.lower().startswith("srt://") else "red"

        if estado.camara_stream:
            estado.camara_stream.cambiar_origen(config["camara"]["origen"])

        # Si el origen es una URL con IP, actualizar el controlador PTZ
        if isinstance(config["camara"]["origen"], str):
            import re
            m = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", config["camara"]["origen"])
            if m and estado.controlador_ptz:
                estado.controlador_ptz.ip = m.group(1)
                estado.controlador_ptz.base_url = f"http://{m.group(1)}:{estado.controlador_ptz.puerto}"

        guardar_config()
        return {"ok": True, "camara": config["camara"]}

    @app.post("/api/camara/ptz")
    async def api_camara_ptz(datos: dict):
        """
        Control manual PTZ (Pan / Tilt / Zoom).
        Parámetros:
            - comando: 'up', 'down', 'left', 'right', 'home', 'stop',
                       'zoomin', 'zoomout', 'zoomstop', etc.
            - velocidad: int 1..10 (opcional, por defecto 5)
        """
        cmd = str(datos.get("comando", "")).strip().lower()
        if not cmd:
            return {"ok": False, "error": "Parámetro 'comando' requerido"}

        vel = int(datos.get("velocidad", 5))
        if estado.controlador_ptz is None:
            return {"ok": False, "error": "Controlador PTZ no inicializado"}

        if cmd in ("zoomin", "zoomout", "zoomstop", "in", "out"):
            exito = await asyncio.to_thread(estado.controlador_ptz.zoom, cmd, vel)
        elif cmd in ("detener", "parar"):
            exito = await asyncio.to_thread(estado.controlador_ptz.detener)
        else:
            exito = await asyncio.to_thread(estado.controlador_ptz.mover, cmd, vel)

        return {"ok": exito, "comando": cmd, "velocidad": vel}

    @app.post("/api/roi")
    async def set_roi(datos: dict):
        puntos = datos.get("puntos", [])
        if estado.ultimo_frame is None:
            return {"ok": False, "error": "sin frame todavía"}
        alto, ancho = estado.ultimo_frame.shape[:2]
        estado.detector.set_roi(puntos, alto, ancho)
        config["roi"]["puntos"] = puntos
        config["roi"]["activa"] = bool(puntos)
        guardar_config()
        return {"ok": True}

    @app.post("/api/recalibrar")
    async def recalibrar():
        estado.detector.reiniciar_fondo()
        return {"ok": True}

    @app.post("/api/ajustes")
    async def ajustes(datos: dict):
        """Umbrales del modelo y del movimiento, en caliente."""
        d = estado.detector
        if "confianza_minima" in datos:
            d.conf_min = float(datos["confianza_minima"])
            seccion_motor()["confianza_minima"] = d.conf_min
        if "mostrar_debiles" in datos:
            d.motor.mostrar_debiles = bool(datos["mostrar_debiles"])
            config["modelo"]["mostrar_debiles"] = d.motor.mostrar_debiles
        if "umbral_movimiento" in datos:
            d.umbral_mov = float(datos["umbral_movimiento"])
            config["deteccion"]["umbral_movimiento"] = d.umbral_mov
        if "segundos_estabilidad" in datos:
            d.seg_estabilidad = float(datos["segundos_estabilidad"])
            config["deteccion"]["segundos_estabilidad"] = d.seg_estabilidad
        if "intervalo_chequeo" in datos:
            d.intervalo_chequeo = max(0.0, float(datos["intervalo_chequeo"]))
            d.chequear_ya()
            config["deteccion"]["intervalo_chequeo"] = d.intervalo_chequeo
        guardar_config()
        return {"ok": True}

    @app.post("/api/color")
    async def ajustes_color(datos: dict):
        """Umbrales del validador de color, en caliente."""
        c = estado.detector.color
        mapa = {
            "delta_e_minimo": ("delta_e_min", float),
            "area_minima": ("area_minima", int),
            "papel_minimo": ("papel_minimo", float),
            "ignorar_sombras": ("ignorar_sombras", bool),
            "exigir_papel": ("exigir_papel", bool),
            "sombra_luz_min": ("sombra_luz_min", float),
        }
        for clave, (attr, tipo) in mapa.items():
            if clave in datos:
                setattr(c, attr, tipo(datos[clave]))
                config["color"][clave] = getattr(c, attr)
        guardar_config()
        return {"ok": True, "color": config["color"]}

    @app.post("/api/fusion")
    async def cambiar_fusion(datos: dict):
        """Cambia cómo se combinan los dos validadores."""
        f = estado.detector.fusion
        if "modo" in datos:
            from fusion import Modo

            try:
                f.modo = Modo(datos["modo"])
            except ValueError:
                return {"ok": False, "error": f"modo desconocido: {datos['modo']}"}
            config["fusion"]["modo"] = f.modo.value
        for clave, attr in (("peso_color", "peso_color"),
                            ("peso_modelo", "peso_modelo"),
                            ("umbral_ponderado", "umbral_ponderado")):
            if clave in datos:
                setattr(f, attr, float(datos[clave]))
                config["fusion"][clave] = getattr(f, attr)
        estado.detector.confirmaciones = 0
        guardar_config()
        print(f"[fusion] modo = {f.modo.value}")
        return {"ok": True, "fusion": config["fusion"]}

    @app.post("/api/objetivo")
    async def objetivo(datos: dict):
        """Cambia QUÉ busca el modelo, en caliente y sin reiniciar."""
        motor = estado.detector.motor
        prompts = [p.strip() for p in datos.get("prompts", []) if p.strip()]
        if prompts:
            # Con YOLO-World tarda ~1 s (CLIP codifica los textos): en un
            # hilo, para no congelar el video ni la página mientras tanto.
            await asyncio.to_thread(motor.set_prompts, prompts)
            config["modelo"]["prompts"] = prompts
        if datos.get("nombre"):
            motor.nombre = datos["nombre"].strip()
            config["modelo"]["nombre_objeto"] = motor.nombre
        # El veredicto anterior era sobre OTRO objeto: no vale más.
        estado.detector.chequear_ya(olvidar_veredicto=True)
        guardar_config()
        print(f"[objetivo] ahora busco '{motor.nombre}': {', '.join(motor.prompts)}")
        return {"ok": True, "nombre": motor.nombre, "prompts": motor.prompts}

    @app.post("/api/resolucion")
    async def resolucion(datos: dict):
        motor = estado.detector.motor
        motor.aplicar_resolucion(int(datos.get("resolucion", 640)))
        seccion_motor()["resolucion"] = motor.resolucion
        guardar_config()
        return {"ok": True, "resolucion": motor.resolucion}

    @app.post("/api/modo")
    async def modo(datos: dict):
        """Modo prueba: analiza siempre, sin esperar movimiento."""
        d = estado.detector
        d.modo_continuo = bool(datos.get("continuo", False))
        if d.modo_continuo:
            d.ultima_inferencia = 0.0
        print(f"[modo] {'PRUEBA (continuo)' if d.modo_continuo else 'normal'}")
        return {"ok": True, "continuo": d.modo_continuo}

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        estado.clientes.add(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            estado.clientes.discard(ws)

    app.mount("/static", StaticFiles(directory=RAIZ / "static"), name="static")
    return app, estado


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--camara",
        type=str,
        help="Índice numérico de webcam (0, 1...) o URL de red (ej. srt://192.168.10.188:10005, rtmp://...)",
    )
    ap.add_argument("--puerto", type=int, default=8000)
    ap.add_argument("--host", default="0.0.0.0",
                    help="interfaz de escucha (default: 0.0.0.0)")
    ap.add_argument("--device", help="mps | cuda | cpu")
    ap.add_argument("--modo", help="cascada | and | or | ponderado | solo_color | solo_modelo")
    ap.add_argument("--modo-prueba", action="store_true",
                    help="sirve FastAPI sin cargar modelos, abrir la cámara ni capturar")
    ap.add_argument("--motor", choices=("owlv2", "yolo_world", "claude", "openrouter"),
                    help="qué modelo reconoce el objeto (default: el de config.json)")
    args = ap.parse_args()

    config = json.loads(RUTA_CONFIG.read_text(encoding="utf-8"))
    if args.camara is not None:
        val_cam = str(args.camara).strip()
        if val_cam.isdigit():
            config["camara"]["indice"] = int(val_cam)
            config["camara"]["origen"] = int(val_cam)
            config["camara"]["tipo"] = "webcam"
        else:
            if "://" not in val_cam and ":" in val_cam:
                val_cam = f"srt://{val_cam}"
            config["camara"]["origen"] = val_cam
            config["camara"]["tipo"] = "srt" if val_cam.lower().startswith("srt://") else "red"

    if args.device:
        config["modelo"]["device"] = args.device
    if args.modo:
        config["fusion"]["modo"] = args.modo
    if args.motor:
        config["modelo"]["motor"] = args.motor

    app, _ = crear_app(config, modo_prueba=args.modo_prueba)
    print(f"\n  =======================================================")
    print(f"  Servidor Alarma de Diario activo en: http://localhost:{args.puerto}")
    print(f"  Fuente de video configurada: {config.get('camara', {}).get('origen', 0)}")
    print(f"  =======================================================\n")
    uvicorn.run(app, host=args.host, port=args.puerto, log_level="warning")


if __name__ == "__main__":
    main()
