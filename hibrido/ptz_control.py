"""
===============================================================================
MÓDULO DE CONTROL PTZ MANUAL PARA CÁMARAS IP (Pan / Tilt / Zoom)
Proyecto: Alarma de Diario - Diplomatura en Inteligencia Artificial
===============================================================================
"""

from __future__ import annotations

import logging
import threading
import urllib.parse
from typing import Optional

import requests

logger = logging.getLogger("PTZControl")


class ControladorPTZ:
    """
    Controlador para cámaras IP con interfaz CGI PTZ (como 192.168.10.188).
    Permite movimientos manuales de rotación (Pan), inclinación (Tilt) y Zoom.
    """

    def __init__(
        self,
        ip: str = "192.168.10.188",
        puerto: int = 80,
        usuario: str = "admin",
        clave: str = "admin",
        timeout: float = 2.0,
    ) -> None:
        self.ip = ip
        self.puerto = puerto
        self.usuario = usuario
        self.clave = clave
        self.timeout = timeout
        self.base_url = f"http://{self.ip}:{self.puerto}"
        self._session: requests.Session | None = None
        self._lock = threading.Lock()

    def _obtener_sesion(self) -> requests.Session:
        if self._session is None:
            s = requests.Session()
            s.headers.update({
                "User-Agent": "AlarmaDeDiario-PTZ/1.0",
                "Connection": "close",
            })
            s.auth = (self.usuario, self.clave)
            self._session = s
        return self._session

    def _asegurar_autenticacion(self, session: requests.Session) -> bool:
        """Verifica y asegura la cookie CGISESSION requerida por el firmware."""
        try:
            r = session.get(f"{self.base_url}/", timeout=self.timeout)
            if r.status_code == 401 and "CGISESSION" in session.cookies:
                # Segundo intento con la cookie obtenida
                r = session.get(f"{self.base_url}/", timeout=self.timeout)
            return r.status_code == 200
        except Exception as e:
            logger.debug(f"[PTZ] Error asegurando sesion: {e}")
            return False

    def enviar_comando(self, ruta_cgi: str) -> bool:
        """Envía una instrucción HTTP GET a la cámara en el path indicado."""
        with self._lock:
            session = self._obtener_sesion()
            url = f"{self.base_url}/{ruta_cgi.lstrip('/')}"
            try:
                res = session.get(url, timeout=self.timeout)
                if res.status_code in (200, 204):
                    return True
                if res.status_code == 401:
                    # Sesión expirada, reautenticar y reintentar
                    self._asegurar_autenticacion(session)
                    res = session.get(url, timeout=self.timeout)
                    return res.status_code in (200, 204)
                logger.warning(f"[PTZ] Respuesta no esperada {res.status_code} para {url}")
                return False
            except Exception as e:
                logger.error(f"[PTZ] Error de comunicación al enviar comando PTZ: {e}")
                return False

    def mover(self, direccion: str, velocidad: int = 5) -> bool:
        """
        Ejecuta movimiento direccional o parada.

        Args:
            direccion: 'up', 'down', 'left', 'right', 'left_up', 'right_up',
                       'left_down', 'right_down', 'home', 'stop' (o 'ptzstop').
            velocidad: Rango de 1 a 10 (default 5).
        """
        dir_clean = direccion.strip().lower()
        if dir_clean in ("stop", "parar", "ptzstop"):
            cmd = "ptzstop"
        elif dir_clean in ("home", "inicio", "centrar"):
            cmd = "home"
        elif dir_clean in ("up", "down", "left", "right", "left_up", "right_up", "left_down", "right_down"):
            cmd = dir_clean
        else:
            logger.warning(f"[PTZ] Dirección de movimiento desconocida: {direccion}")
            return False

        vel = max(1, min(10, int(velocidad)))
        ruta = f"cgi-bin/ptzctrl.cgi?ptzcmd&{cmd}&{vel}&{vel}"
        return self.enviar_comando(ruta)

    def detener(self) -> bool:
        """Detiene cualquier movimiento o zoom en curso."""
        ok_ptz = self.mover("stop")
        ok_zoom = self.zoom("zoomstop")
        return ok_ptz or ok_zoom

    def zoom(self, accion: str, velocidad: int = 5) -> bool:
        """
        Controla el acercamiento óptico/digital.

        Args:
            accion: 'zoomin' (acercar), 'zoomout' (alejar), 'zoomstop' o 'stop' (detener).
            velocidad: Rango de 1 a 10 (default 5).
        """
        acc_clean = accion.strip().lower()
        if acc_clean in ("in", "zoomin", "acercar", "+"):
            cmd = "zoomin"
        elif acc_clean in ("out", "zoomout", "alejar", "-"):
            cmd = "zoomout"
        elif acc_clean in ("stop", "zoomstop", "parar"):
            cmd = "zoomstop"
        else:
            logger.warning(f"[PTZ] Acción de zoom desconocida: {accion}")
            return False

        vel = max(1, min(10, int(velocidad)))
        ruta = f"cgi-bin/ptzctrl.cgi?ptzcmd&{cmd}&{vel}"
        return self.enviar_comando(ruta)
