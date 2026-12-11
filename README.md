# Alarmadediario
Detector de diario en puerta con open CV y numpy
Sistema de detección y monitoreo de imágenes con arquitectura modular, **Test Harness automatizado**, integración con **n8n** y soporte para **Agentes de IA**.

---

## 🚀 Inicio Rápido para Colaboradores

### 1. Clonar el repositorio e instalar entorno
```bash
# Clonar repositorio
git clone https://github.com/RubenArielArguello-ai/Alarmadediario.git
cd Alarmadediario

# (Opcional) Crear y activar entorno virtual
python3 -m venv venv
source venv/bin/activate  # En Windows: venv\Scripts\activate

# Instalar dependencias
python -m pip install -r hibrido/requirements.txt
```

<!-- scrum-master-ai:start -->
## Trabajar con Scrum Master AI

Este repo reporta avance a una instancia de Scrum Master AI. Para empezar, decile a
tu asistente de IA (Claude Code u otro) algo como:

> Leé la documentación de este proyecto.

Va a encontrar las instrucciones en `scrumDocs/EMPEZA-ACA-SEGUN-TU-ROL.md` y lo primero que te va
a pedir es tu **API key** de Scrum Master AI, para identificarte según tu rol (te la
genera tu Project Manager desde "Usuarios Activos"). Con eso ya puede empezar a
trabajar de forma interactiva contra la app -- no hace falta memorizar ningún
comando.
<!-- scrum-master-ai:end -->
🚀 Evolución: integración con Blink y Claude AI

Esta evolución incorpora una arquitectura híbrida que combina procesamiento local con inteligencia artificial en la nube.

Descripción general

El sistema utiliza OpenCV para detectar cambios de color o movimiento en una región de interés. Cuando identifica un cambio relevante, envía un recorte de la imagen a Claude mediante la API de Anthropic para validar si aparece el objeto buscado.

### Arquitectura y flujo de trabajo

```text
[Cámara Blink]
      |
      | Una consulta de imagen por intervalo configurado
      v
[OpenCV - Filtro de color y movimiento]
      |
      | Sin cambios: no consulta a Claude
      |
      | Con cambios relevantes
      v
[Claude AI - API de Anthropic]
      |
      v
[Validación del resultado]
      |
      v
[n8n]
      |
      v
[Notificación por Telegram]
```

Tecnologías utilizadas

* Python: lenguaje principal del backend.
* OpenCV: procesamiento y análisis de imágenes.
* Claude API (Anthropic): reconocimiento y validación de objetos.
* FastAPI y Uvicorn: servidor de la aplicación.
* BlinkPy: integración con cámaras Blink.
* Telegram: envío de notificaciones.
* n8n: automatización de procesos.
* Docker: ejecución del sistema en contenedores.
* HTML, CSS y JavaScript: interfaz web.

### Pruebas realizadas

En una prueba con cámara Blink se utilizó una pila AA como objeto de búsqueda.

* Sin cambios relevantes no se realizaron consultas a Claude.
* Cuando apareció un cambio, se envió una fotografía para su análisis.
* Tiempo de respuesta observado: entre 2,4 y 3 segundos.
* Claude reconoció la pila con una confianza reportada de 0,97.
* En la prueba inicial, un filtro posterior descartó la detección. Se corrigió ese comportamiento y, en la validación posterior, la detección de la pila AA activó la alarma.

La validación física de la entrega dio positivo con un lápiz, una pila AA y una moto de juguete. Los ensayos con diario usaron imágenes sintéticas o semisintéticas. Consultá los [resultados de QA](docs/pruebas/qa-deteccion-hibrida/RESULTADOS.md).

Configuración y despliegue

Configurá `ANTHROPIC_API_KEY` y `N8N_WEBHOOK_URL` en `hibrido/.env`. Consultá el [instructivo de Telegram](docs/integracion-telegram.md) para activar el workflow y configurar el respaldo directo.

El despliegue se realiza mediante Docker Compose. La versión probada por el equipo utilizó una máquina virtual Ubuntu 20.04, con dos núcleos de CPU y 3 GB de RAM, sin GPU.

Claude es el motor predeterminado. La [guía del detector](hibrido/README.md) detalla la configuración de las cámaras y el panel.


## Cómo ejecutar el proyecto

Después de clonar el repositorio e instalar las dependencias (ver *Inicio Rápido para Colaboradores*):

**1. Crear el archivo de configuración**

```bash
cp hibrido/.env.example hibrido/.env
```

En Windows: `copy hibrido\.env.example hibrido\.env`

**2. Completar las claves en `hibrido/.env`**

- `ANTHROPIC_API_KEY`: clave de la API de Anthropic.
- `N8N_WEBHOOK_URL`: dirección del webhook del flujo de n8n que reenvía el aviso a Telegram.
- Para el respaldo directo con el bot, completar también `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (ver el [instructivo de Telegram](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/integracion-telegram.md)).
- Si se usa la cámara Blink, cargar también sus datos de acceso en el `.env`.

> **Importante:** el archivo `.env` contiene claves privadas. No se sube al repositorio.

**3. Arrancar el sistema**

```bash
# Con Docker
docker compose up -d --build hibrido

# Sin Docker
python hibrido/server.py
```

El panel queda en <http://localhost:8000>. Desde ahí se elige la cámara (webcam del notebook o Blink), se marca la zona y se define el objeto a buscar. La [guía del detector](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/hibrido/README.md) detalla la configuración de las cámaras y del panel.

**4. Correr las pruebas**

```bash
# Harness sin modelo (solo el filtro de color): no gasta crédito
python harness/run_eval_hibrido.py

# Harness con modelo (consulta a Claude): requiere ANTHROPIC_API_KEY
python harness/run_eval_hibrido.py --con-modelo

# Detección sobre un par de fotos (zona vacía y zona con el objeto)
python hibrido/cli.py --fondo alfombra_vacia.jpg --actual alfombra_con_diario.jpg --motor claude --nombre diario --prompts "a newspaper"
```

## Modelo utilizado y requisitos

| Componente | Para qué se usa | Requisitos |
|---|---|---|
| **OpenCV** | Filtro de color y movimiento sobre la zona marcada | Corre en CPU, sin GPU |
| **Claude** (`claude-opus-5-5`, esfuerzo `low`, umbral de confianza 0,60) | Confirmar si el recorte contiene el objeto buscado | Clave de la API de Anthropic y conexión a internet |

- **Costo:** unos US$ 0,005 por consulta. Solo se consulta cuando el filtro detecta un cambio.
- **Privacidad:** a la API se envía el recorte de la zona que cambió, no la imagen completa.
- **Equipo probado:** máquina virtual Ubuntu 20.04, con 2 núcleos y 3 GB de RAM, sin GPU.

**Modelos descartados.** Antes se probaron dos modelos locales, y se descartaron porque reconocían mal el objeto (por ejemplo, YOLO-World confundió unos anteojos con una birome):

| Modelo | Versión | Pesos | Tiempo por consulta* |
|---|---|---|---|
| OWLv2 | `google/owlv2-base-patch16-ensemble` | ~620 MB | ~0,8 s |
| YOLO-World | `yolov8s-worldv2.pt` | ~375 MB | ~0,6 s |

\* Medido en una Mac Intel i7 de 2 núcleos, sin GPU.

## Resultados del informe de QA (04/12/2026)

Informe de Juan Meneguzzi. Configuración evaluada: Claude en modo cascada. Primero el filtro de color compara contra la zona vacía y solo si ve un cambio se consulta a Claude.

| Conjunto | Imágenes | Aciertos | Falsos positivos | Falsos negativos |
|---|---|---|---|---|
| Fotos de la cámara con Claude | 4 | 4 | 0 | 0 |
| Harness sintético, solo color | 8 | 8 | 0 | 0 |
| Harness sintético con Claude | 8 | 7 | 0 | 1 |
| Instalación real: foto de la Blink con Claude | 2 | 2 | 0 | 0 |
| **Total** | **22** | **21 (95 %)** | **0** | **1** |

- El único falso negativo es un "diario" dibujado por código (un rectángulo con rayas), que Claude no reconoce como diario.
- Con consulta a Claude: 1,9 a 2,4 s por imagen. Sin cambios en la zona no hay consulta ni costo.
- La misma foto dio confianza 0,97 con Claude y 0,41 con OWLv2.
- La foto del caso del diario es **semisintética**: un diario real recortado y pegado sobre la foto real de la alfombra.

Detalle completo: [RESULTADOS.md](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/qa-deteccion-hibrida/RESULTADOS.md) y el [informe de QA en PDF](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/qa-deteccion-hibrida/informe_QA_2026-12-04.pdf), con capturas.

## Limitaciones conocidas

- **Todavía no hay una prueba con un diario real fotografiado.** Los ensayos con diario usaron imágenes sintéticas o semisintéticas.
- **Objetos parecidos a un diario:** no se probaron revistas, sobres, folletos ni bolsas claras. Un diario muy doblado, mojado o tapado podría no reconocerse.
- **Luz:** las sombras no disparan la alarma. No se probó de noche ni con la imagen infrarroja de la Blink. Si cambia más del 60 % de la zona, no se consulta a Claude y la zona se recalibra.
- **Ángulo:** la cámara tiene que estar fija y apuntando siempre a la misma zona.
- **Muestra chica:** 4 fotos de cámara, 8 casos sintéticos y 2 fotos de la Blink.
- **Respuestas no idénticas:** Claude puede variar algunos centésimos de confianza entre una corrida y otra.
- **Depende de internet y de la API de Anthropic.** Sin conexión o sin clave, el modelo no responde.
- **No es instantáneo:** cada foto tarda de 11 a 13 s en llegar desde la nube de Blink.
- **Objetos que nunca se quedan quietos** (por ejemplo, hacienda) no se consultan, salvo que se active `objetos_en_movimiento`, que solo se probó en simulación.
- **Cámara IP:** se conecta por SRT con IP fija y puerto, pero solo funcionó en la computadora de uno de los integrantes. Por eso se usa la webcam del notebook o la Blink.
- **Webcam:** según el informe de QA del 04/12, la webcam local se abre con `CAP_DSHOW`, que solo existe en Windows.

## Guías e informes

- [Guía RF-01: validación de la detección](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/hu-01-deteccion-automatica-del-diario/RF-01-validacion-deteccion.md): cómo preparar todo y repetir las pruebas con las imágenes de ejemplo.
- [Guía RF-02: integración del detector híbrido](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/hu-01-deteccion-automatica-del-diario/RF-02-integracion-detector-hibrido.md): cómo arrancar el servidor con la cámara y la alarma en el panel, y la prueba con objetos reales.
- [Instructivo de Telegram](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/integracion-telegram.md): cómo importar el workflow de n8n y configurar `N8N_WEBHOOK_URL`.
- [Guía del detector](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/hibrido/README.md): configuración de las cámaras y del panel.
- [Resultados de QA](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/qa-deteccion-hibrida/RESULTADOS.md) e [informe de QA en PDF](https://github.com/RubenArielArguello-ai/Alarmadediario/blob/main/docs/pruebas/qa-deteccion-hibrida/informe_QA_2026-12-04.pdf).
