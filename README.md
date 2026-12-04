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
pip install -r requirements.txt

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

Arquitectura y flujo de trabajo

[Cámara Blink]
      |
      | Una fotografía aproximadamente por minuto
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

Pruebas realizadas

En una prueba con cámara Blink se utilizó una pila AA como objeto de búsqueda.

* Sin cambios relevantes no se realizaron consultas a Claude.
* Cuando apareció un cambio, se envió una fotografía para su análisis.
* Tiempo de respuesta observado: entre 2,4 y 3 segundos.
* Claude reconoció la pila con una confianza reportada de 0,97.
* Un filtro posterior descartó la detección y no se disparó la alarma. Este comportamiento quedó identificado como un punto pendiente de corrección.

Configuración y despliegue

La integración utiliza una clave ANTHROPIC_API_KEY y las credenciales de Telegram configuradas mediante variables de entorno.

El despliegue se realiza mediante Docker Compose. La versión probada por el equipo utilizó una máquina virtual Ubuntu 20.04, con dos núcleos de CPU y 3 GB de RAM, sin GPU.

Estado de esta evolución

La integración con Blink y Claude se encuentra en la rama feature/n8n-blink, asociada al Pull Request #12. Esta versión debe distinguirse de main, que conserva la configuración anterior con OWLv2 por defecto.