# Alarmadediario — Integración con Telegram

## Objetivo

Documentar la configuración, ejecución y prueba del sistema de notificaciones de **Alarmadediario** hacia Telegram, tanto mediante el flujo principal en **n8n** como a través del **respaldo directo con el bot**.

---

## Arquitectura y Flujo de Notificaciones

El módulo de notificaciones (`hibrido/notificador_telegram.py`) funciona con un esquema híbrido de doble vía:

1. **Camino principal (vía n8n):** Cuando el sistema valida una detección, envía una petición HTTP `POST` al webhook configurado en `N8N_WEBHOOK_URL`. **n8n** procesa el payload y envía el mensaje mediante **@AlarmaDiario_bot** al chat o grupo configurado.
2. **Camino de respaldo (directo con Telegram):** Si `N8N_WEBHOOK_URL` no está definida o la instancia de n8n no responde, el sistema envía la notificación directamente a la API de Telegram utilizando `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.

---

## Requisitos Previos

* Un bot de Telegram creado mediante **@BotFather** (ej. `@AlarmaDiario_bot`) con su respectivo **Bot Token**.
* El bot agregado al grupo destino (ej. `"AlarmaDiario"`) con permisos para enviar mensajes, o una conversación iniciada de forma privada con el bot.
* *(Para el camino principal)* Una instancia activa de **n8n** con el workflow **`Webhook a Telegram - enviar-telegram.json`** importado.

---

## Paso 1: Configurar el Workflow en n8n (Camino Principal)

1. Ingresá a tu instancia de **n8n** y creá un nuevo workflow.
2. Hacé clic en el menú de opciones (`...`) arriba a la derecha, seleccioná **Import from File** y cargá el archivo `Webhook a Telegram - enviar-telegram.json` ubicado en la raíz del repositorio.
3. Abrí el nodo de **Telegram**, creá o seleccioná las credenciales cargando el `TELEGRAM_BOT_TOKEN` de tu bot y verificá que el **Chat ID** destino coincida con tu grupo o chat.
4. Activá el workflow (interruptor **Active** en verde).
5. Abrí el nodo **Webhook**, copiá la **Production URL** (termina en `/webhook/enviar-telegram`) y guardala para el siguiente paso.

---

## Paso 2: Configurar Variables de Entorno

El sistema y Docker Compose leen la configuración desde `hibrido/.env`. Creá ese archivo copiando la plantilla base:

```bash
cp hibrido/.env.example hibrido/.env
```

Editá `hibrido/.env` y completá los valores:

```env
# Token generado por @BotFather
TELEGRAM_BOT_TOKEN=tu_token_aqui

# ID del chat o grupo destino (los grupos comienzan con -100...)
TELEGRAM_CHAT_ID=tu_chat_id_aqui

# URL de producción del nodo Webhook en n8n (termina en /webhook/enviar-telegram)
# Si se deja vacía o n8n falla, el sistema usa el respaldo directo de Telegram
N8N_WEBHOOK_URL=https://n8n.cloud

# Clave de API de Anthropic para la validación con Claude
ANTHROPIC_API_KEY=tu_api_key_aqui
```

> **Nota de seguridad:** Nunca subas el archivo `hibrido/.env` con credenciales reales al repositorio (está excluido en `.gitignore`).

### Cómo obtener el `TELEGRAM_CHAT_ID` automáticamente

1. Enviá un mensaje de prueba al bot por privado o dentro del grupo donde lo agregaste.
2. Ejecutá el asistente incluido en el repositorio:
   ```bash
   python hibrido/notificador_telegram.py --chats
   ```
3. Copiá el número de ID mostrado en consola y pegalo en `TELEGRAM_CHAT_ID` dentro de `hibrido/.env`.

---

## Paso 3: Ejecución

### Opción A: Con Docker Compose (Recomendado)

Docker Compose carga automáticamente las variables desde `./hibrido/.env` mediante `env_file`:

```bash
docker compose up -d --build
```

### Opción B: Ejecución local con Python

Con el entorno virtual activado y las variables cargadas en `hibrido/.env`:

```bash
python hibrido/server.py --host 127.0.0.1
```

---

## Paso 4: Pruebas de Verificación

### 1. Prueba directa desde el módulo Python
Para comprobar que las credenciales de `hibrido/.env` funcionan y que el mensaje llega a Telegram (probando n8n y/o el respaldo directo), ejecutá:

```bash
python hibrido/notificador_telegram.py --help
```
*(Podés lanzar una prueba de envío directamente desde el script o iniciando el modo prueba con `docker compose --profile prueba up`).*

### 2. Prueba manual del Webhook de n8n con `curl`
Para verificar de forma aislada que **n8n** recibe peticiones y dispara el bot hacia Telegram:

```bash
curl -X POST https://n8n.cloud \
  -H "Content-Type: application/json" \
  -d '{"mensaje": "Prueba de integración desde Alarmadediario"}'
```

Si la configuración es correcta, n8n responderá con estado `200 OK` y el mensaje aparecerá inmediatamente en el chat o grupo de Telegram.
