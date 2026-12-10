"""
===============================================================================
MÓDULO DE ADQUISICIÓN DE VIDEO EN TIEMPO REAL (WEBCAM / CÁMARAS IP RTMP / SRT)
Proyecto: Alarma de Diario - Diplomatura en Inteligencia Artificial
===============================================================================

Este módulo desacopla la captura de video del ciclo de procesamiento de IA.
Resuelve el problema clásico de latencia y acumulación de búfer en flujos de red
(RTMP, SRT, RTSP) mediante un hilo de captura en segundo plano (Threaded Video
Capture) con semántica de lectura no bloqueante y reconexión automática.
Incluye soporte nativo para SRT mediante canal de procesamiento FFmpeg directo,
evitando limitaciones de compilación en librerías estándar.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from typing import Any, Tuple, Union

import cv2
import numpy as np

# Configuración de registro para trazabilidad académica y de depuración
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("CamaraStream")


class CamaraStream:
    """
    Gestor multihilo para la captura de cuadros de video desde fuentes locales
    (webcams USB/integradas) o remotas (cámaras IP mediante protocolos RTMP,
    SRT o RTSP).

    Fundamento teórico / Justificación técnica:
    -------------------------------------------
    Por defecto, cv2.VideoCapture() almacena cuadros en un búfer interno (FIFO).
    Si el algoritmo de visión por computadora tarda más tiempo por cuadro que el
    período de muestreo de la cámara, los cuadros se encolan en el búfer. Como
    resultado, el sistema empieza a procesar cuadros del pasado (latencia
    creciente o "video lag").

    Esta clase ejecuta un hilo dedicado (daemon) que vacía el búfer a la
    máxima tasa de la cámara y guarda únicamente el último cuadro capturado
    en una variable atómica protegida por un cerrojo (Lock). Cuando el motor
    de inferencia solicita un cuadro, recibe de inmediato el instante actual
    (latencia ~0 ms).
    """

    def __init__(
        self,
        origen: Union[int, str] = 0,
        ancho: int = 1280,
        alto: int = 720,
        fps_deseado: int = 30,
        reintentar_reconexion: bool = True,
        intervalo_reintento: float = 3.0,
    ) -> None:
        """
        Inicializa la instancia de captura de video.

        Args:
            origen (int | str): Índice numérico para webcams locales (ej. 0, 1)
                               o URL de red para cámaras IP (ej. 'rtmp://...',
                               'srt://...', 'rtsp://...').
            ancho (int): Ancho deseado de captura en píxeles.
            alto (int): Alto deseado de captura en píxeles.
            fps_deseado (int): Cuadros por segundo objetivo.
            reintentar_reconexion (bool): Si es True, intenta reconectar si
                                          se pierde el flujo de red.
            intervalo_reintento (float): Segundos de espera entre reintentos.
        """
        self.origen: Union[int, str] = self._normalizar_origen(origen)
        self.ancho_deseado: int = ancho
        self.alto_deseado: int = alto
        self.fps_deseado: int = fps_deseado
        self.reintentar_reconexion: bool = reintentar_reconexion
        self.intervalo_reintento: float = intervalo_reintento

        # Estado del flujo y sincronización multihilo
        self.cap: cv2.VideoCapture | None = None
        self._proc_ffmpeg: subprocess.Popen | None = None
        self._frame_actual: np.ndarray | None = None
        self._grabado_ok: bool = False
        self._lock: threading.Lock = threading.Lock()
        self._activo: bool = False
        self._hilo: threading.Thread | None = None

        # Métricas operativas
        self.fps_reales: float = 0.0
        self.total_frames_leidos: int = 0
        self.ultimo_timestamp: float = 0.0
        self.conectado: bool = False
        self.error_ultimo: str = ""

    @staticmethod
    def _normalizar_origen(origen: Any) -> Union[int, str]:
        """
        Determina si el origen es un índice de webcam entera o una cadena/URL.

        Args:
            origen: Valor entrante (puede ser int, str numérico o URL).

        Returns:
            int si representa un índice local, str si es una URL de red.
        """
        if isinstance(origen, int):
            return origen
        origen_str = str(origen).strip()
        # Si es una cadena compuesta únicamente de dígitos (ej. "0", "1"), convertir a int
        if origen_str.isdigit():
            return int(origen_str)
        # Si no tiene protocolo especificado pero tiene formato de host/ip y puerto
        if "://" not in origen_str and ":" in origen_str:
            return f"srt://{origen_str}"
        return origen_str

    def es_stream_red(self) -> bool:
        """Indica si el origen configurado es un stream de red (RTMP, SRT, RTSP, HTTP)."""
        if isinstance(self.origen, str):
            origen_l = self.origen.lower()
            return any(origen_l.startswith(proto) for proto in ("rtmp://", "srt://", "rtsp://", "http://", "https://"))
        return False

    def _es_stream_srt(self) -> bool:
        """Indica si el origen utiliza el protocolo SRT."""
        return isinstance(self.origen, str) and self.origen.lower().startswith("srt://")

    def iniciar(self) -> bool:
        """
        Inicia el hilo de captura en segundo plano de manera asíncrona y no bloqueante.
        Permite que el servidor web principal arranque de inmediato sin depender
        del estado de la cámara física o flujo de red.

        Returns:
            bool: True si el hilo fue iniciado.
        """
        if self._activo:
            logger.warning("[CamaraStream] El hilo de captura ya se encuentra activo.")
            return True

        self._activo = True
        logger.info(f"[CamaraStream] Hilo de captura iniciado para: {self.origen}")
        self._hilo = threading.Thread(target=self._bucle_captura, name="Thread-CamaraStream", daemon=True)
        self._hilo.start()
        return True

    def _cerrar_handles(self) -> None:
        """Cierra de forma segura descriptores de OpenCV o subprocesos de FFmpeg."""
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

        if self._proc_ffmpeg is not None:
            try:
                self._proc_ffmpeg.terminate()
                self._proc_ffmpeg.wait(timeout=1.0)
            except Exception:
                try:
                    self._proc_ffmpeg.kill()
                except Exception:
                    pass
            self._proc_ffmpeg = None

    def _abrir_srt_ffmpeg(self) -> bool:
        """
        Inicia decodificación de stream SRT mediante subproceso FFmpeg de baja latencia
        y verifica la lectura del primer cuadro.
        """
        if not shutil.which("ffmpeg"):
            self.error_ultimo = "FFmpeg no encontrado en PATH del sistema para stream SRT."
            self.conectado = False
            return False

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "error",
            "-fflags", "nobuffer",
            "-flags", "low_delay",
            "-timeout", "4000000",
            "-i", str(self.origen),
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-vf", f"scale={self.ancho_deseado}:{self.alto_deseado}",
            "-an",
            "pipe:1"
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=self.ancho_deseado * self.alto_deseado * 3 * 2
            )
            bytes_por_frame = self.ancho_deseado * self.alto_deseado * 3
            datos_primer_frame = proc.stdout.read(bytes_por_frame)

            if len(datos_primer_frame) < bytes_por_frame:
                self.error_ultimo = "Flujo SRT sin cuadros disponibles o stream interrumpido."
                try:
                    proc.kill()
                except Exception:
                    pass
                self.conectado = False
                return False

            frame = np.frombuffer(datos_primer_frame, dtype=np.uint8).reshape(
                (self.alto_deseado, self.ancho_deseado, 3)
            )

            with self._lock:
                self._proc_ffmpeg = proc
                self._frame_actual = frame.copy()
                self._grabado_ok = True
                self.conectado = True
                self.error_ultimo = ""

            logger.info(f"[CamaraStream] Stream SRT conectado vía FFmpeg: {self.ancho_deseado}x{self.alto_deseado} px ({self.origen})")
            return True

        except Exception as e:
            self.error_ultimo = f"Error al abrir stream SRT con FFmpeg: {str(e)}"
            logger.error(f"[CamaraStream] {self.error_ultimo}")
            self.conectado = False
            return False

    def _abrir_dispositivo(self) -> bool:
        """
        Configura los parámetros de captura y abre el flujo de video.
        Usa FFmpeg para streams SRT y cv2.VideoCapture para webcams / RTMP / RTSP.

        Returns:
            bool: True si se abrió correctamente y entregó un primer cuadro.
        """
        self._cerrar_handles()

        if self._es_stream_srt():
            return self._abrir_srt_ffmpeg()

        try:
            # En Windows, para webcams DirectShow (CAP_DSHOW) es más rápido y confiable.
            # Para flujos de red (RTMP/RTSP), usamos el backend automático basado en FFmpeg.
            if isinstance(self.origen, int):
                cap = cv2.VideoCapture(self.origen, cv2.CAP_DSHOW)
            else:
                cap = cv2.VideoCapture(self.origen)

            if not cap.isOpened():
                self.error_ultimo = f"No se pudo abrir la fuente: {self.origen}"
                self.conectado = False
                return False

            # Configuración de optimización de búfer:
            # CAP_PROP_BUFFERSIZE = 1 minimiza la latencia interna de decodificación
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            # Intentar fijar resolución deseada (si el dispositivo lo permite)
            if not self.es_stream_red():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.ancho_deseado)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.alto_deseado)
                if self.fps_deseado > 0:
                    cap.set(cv2.CAP_PROP_FPS, self.fps_deseado)

            # Verificación de lectura del primer cuadro para asegurar flujo válido
            ok, frame = cap.read()
            if not ok or frame is None:
                self.error_ultimo = "Dispositivo abierto pero sin transmisión de cuadros."
                cap.release()
                self.conectado = False
                return False

            with self._lock:
                self.cap = cap
                self._frame_actual = frame.copy()
                self._grabado_ok = True
                self.conectado = True
                self.error_ultimo = ""
                alto, ancho = frame.shape[:2]

            logger.info(f"[CamaraStream] Conexión establecida con éxito: {ancho}x{alto} px ({self.origen})")
            return True

        except Exception as e:
            self.error_ultimo = f"Excepción al inicializar video: {str(e)}"
            logger.error(f"[CamaraStream] {self.error_ultimo}")
            self.conectado = False
            return False

    def _bucle_captura(self) -> None:
        """
        Ciclo de ejecución en segundo plano: lee continuamente desde la fuente activa
        y actualiza la referencia del último cuadro en memoria sin bloqueos.
        """
        conteo_fps = 0
        tiempo_fps = time.time()
        bytes_por_frame = self.ancho_deseado * self.alto_deseado * 3
        primera_vez = True

        while self._activo:
            # Caso 1: Flujo SRT vía FFmpeg
            if self._es_stream_srt():
                if self._proc_ffmpeg is None or self._proc_ffmpeg.poll() is not None:
                    if not primera_vez and self.reintentar_reconexion:
                        self.conectado = False
                        time.sleep(self.intervalo_reintento)
                        logger.info(f"[CamaraStream] Reintentando conexión SRT con: {self.origen}...")
                    primera_vez = False
                    if not self._abrir_dispositivo():
                        if not self.reintentar_reconexion:
                            break
                        continue

                raw_frame = self._proc_ffmpeg.stdout.read(bytes_por_frame)
                if len(raw_frame) < bytes_por_frame:
                    logger.warning("[CamaraStream] Frame SRT incompleto o flujo interrumpido.")
                    self.conectado = False
                    self._cerrar_handles()
                    continue

                frame = np.frombuffer(raw_frame, dtype=np.uint8).reshape(
                    (self.alto_deseado, self.ancho_deseado, 3)
                )

            # Caso 2: Flujo habitual vía cv2.VideoCapture
            else:
                if self.cap is None or not self.cap.isOpened():
                    if not primera_vez and self.reintentar_reconexion:
                        self.conectado = False
                        time.sleep(self.intervalo_reintento)
                        logger.info(f"[CamaraStream] Reintentando conexión con: {self.origen}...")
                    primera_vez = False
                    if not self._abrir_dispositivo():
                        if not self.reintentar_reconexion:
                            break
                        continue

                ok, frame = self.cap.read()
                if not ok or frame is None:
                    logger.warning("[CamaraStream] Cuadro nulo recibido o stream interrumpido.")
                    self.conectado = False
                    if self.cap is not None:
                        self.cap.release()
                        self.cap = None
                    continue

            # Actualización thread-safe del cuadro más reciente
            with self._lock:
                self._frame_actual = frame
                self._grabado_ok = True
                self.conectado = True
                self.ultimo_timestamp = time.time()
                self.total_frames_leidos += 1

            # Estimación periódica de cuadros por segundo reales
            conteo_fps += 1
            ahora = time.time()
            if ahora - tiempo_fps >= 1.0:
                self.fps_reales = conteo_fps / (ahora - tiempo_fps)
                conteo_fps = 0
                tiempo_fps = ahora

    def leer(self) -> Tuple[bool, np.ndarray | None]:
        """
        Devuelve el último cuadro capturado disponible de forma inmediata (sin latencia).

        Returns:
            Tuple[bool, np.ndarray | None]: (True, frame) si hay un cuadro disponible,
                                            (False, None) si no hay señal.
        """
        with self._lock:
            if not self._grabado_ok or self._frame_actual is None:
                return False, None
            return True, self._frame_actual.copy()

    def cambiar_origen(self, nuevo_origen: Union[int, str]) -> bool:
        """
        Permite conmutar la fuente de video en caliente (por ejemplo, alternar
        entre la webcam de prueba y la cámara IP de producción).

        Args:
            nuevo_origen: Nuevo índice o URL de streaming.

        Returns:
            bool: True si la conmutación se efectuó correctamente.
        """
        nuevo_normalizado = self._normalizar_origen(nuevo_origen)
        logger.info(f"[CamaraStream] Cambiando fuente de video de {self.origen} a {nuevo_normalizado}")

        with self._lock:
            self.origen = nuevo_normalizado
            self._cerrar_handles()
            self._grabado_ok = False
            self.conectado = False

        # El hilo de captura (_bucle_captura) detectará que las fuentes están cerradas y reconectará
        return True

    def detener(self) -> None:
        """Detiene el hilo de fondo y libera los recursos de captura."""
        logger.info("[CamaraStream] Deteniendo captura y liberando recursos...")
        self._activo = False
        if self._hilo is not None and self._hilo.is_alive():
            self._hilo.join(timeout=2.0)

        with self._lock:
            self._cerrar_handles()
            self.conectado = False
            self._grabado_ok = False
        logger.info("[CamaraStream] Recursos liberados con éxito.")

    def obtener_estado(self) -> dict:
        """Retorna un resumen de diagnóstico del estado del canal de video."""
        return {
            "origen": self.origen,
            "es_red": self.es_stream_red(),
            "conectado": self.conectado,
            "fps_reales": round(self.fps_reales, 1),
            "total_frames": self.total_frames_leidos,
            "error": self.error_ultimo,
        }
