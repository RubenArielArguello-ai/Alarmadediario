# RF-02 — Integración y verificación del detector híbrido

Guía de integración de HU-01 para el sistema final en `dev`. Cubre el arranque
del servidor, el chequeo periódico de la cámara y la alarma en el panel.

## Preparar cámara y aplicación

1. Instalá las dependencias según [RF-01](RF-01-validacion-deteccion.md#preparación-una-sola-vez)
   y configurá `ANTHROPIC_API_KEY` en `hibrido/.env`.
2. Con una cámara local, ejecutá `python hibrido/server.py`. Para usar una cámara
   Blink con sesión configurada, ejecutá `python hibrido/server.py --blink`.
3. Abrí [el panel local](http://localhost:8000), verificá que se vea la imagen y
   que la vigilancia esté activa. Dibujá la zona y calibrala con la superficie
   vacía.
4. Elegí la frecuencia de chequeo en el panel. Esperá un chequeo con la zona vacía
   antes de presentar el objeto. En Blink el próximo cuadro también depende
   del intervalo de captura.

## Repetir los casos físicos

Para cada fila, escribí el nombre y la descripción en **Qué busca el modelo**,
pulsá **Cambiar objetivo** y colocá el objeto dentro de la zona. Retirá la mano
y esperá el chequeo. Entre casos, retiralo y dejá que la zona vuelva a estar vacía.

| Caso | Objetivo en el panel | Resultado reportado |
|---|---|---|
| RF-02-A | Lápiz | Detección positiva |
| RF-02-B | Pila AA | Detección positiva y alarma tras corregir el filtro posterior |
| RF-02-C | Moto de juguete | Detección positiva |

En una repetición exitosa, verificá el aviso con el nombre del objeto y la
entrada correspondiente en `hibrido/capturas/detecciones.csv`. Si Telegram
está habilitado, el flujo de notificación se comprueba por separado según el
[instructivo de n8n y Telegram](../../integracion-telegram.md).

El equipo usó estos tres objetos para la validación física. Los resultados con
diario corresponden a imágenes sintéticas o semisintéticas. El [informe de
resultados](../qa-deteccion-hibrida/RESULTADOS.md) registra ambos tipos de ensayo.
