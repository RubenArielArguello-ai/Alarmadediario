# Alarmadediario — Integración con Telegram

## Objetivo
Documentar cómo **Alarmadediario** envía reportes por Telegram a través de **n8n** hacia el grupo **"AlarmaDiario"** cuando el sistema detecta un evento.

---

## Funcionamiento
La integración conecta el módulo de detección de objetos desarrollado por **Juan** con el flujo de notificaciones en Telegram desarrollado por **Ari** mediante un webhook expuesto en la instancia de **n8n** (`alarmadiario`).

### Flujo esperado
1. **El sistema detecta un evento:** El módulo de detección identifica un objeto.
2. **Se genera el reporte:** Se construye el reporte con los datos del evento detectado y se envía mediante una petición HTTP `POST` al endpoint expuesto en **n8n**.
3. **El reporte se envía por Telegram:** **n8n** procesa la solicitud y dispara el mensaje a través de `@AlarmaDiario_bot` hacia el grupo **"AlarmaDiario"**.
4. **El usuario recibe la notificación:** Los miembros del grupo **"AlarmaDiario"** reciben el reporte en tiempo real.

---

## Configuración

> **Nota de seguridad:** Por razones de seguridad, no se incluyen tokens, claves ni credenciales reales en este documento.

### Requisitos para configurar Telegram y n8n
* Una instancia activa de **n8n Cloud** (`alarmadiario`).
* El bot de Telegram **`@AlarmaDiario_bot`** creado previamente mediante `@BotFather` (con su correspondiente Bot Token configurado de forma privada).
* El grupo de Telegram **"AlarmaDiario"** creado, con `@AlarmaDiario_bot` agregado como miembro y con permisos para enviar mensajes.
* El **Chat ID** del grupo **"AlarmaDiario"**: `8946100407`.

### Variables de entorno y archivos de configuración
En el sistema que detecta los objetos (archivo `.env` o configuración del servidor, tomando como referencia `.env.example`):

```env
N8N_TELEGRAM_WEBHOOK_URL=https://alarmadiario.app.n8n.cloud/webhook/
N8N_API_KEY=enviar-telegram 
