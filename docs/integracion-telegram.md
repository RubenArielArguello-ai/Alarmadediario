# Alarmadediario — Integración con Telegram

## Objetivo

Documentar la configuración, ejecución y prueba del sistema de notificaciones de **Alarmadediario** hacia Telegram, utilizando **n8n** como canal principal y el **envío directo mediante el bot** como respaldo automático.

---

## Arquitectura y Flujo de Notificaciones

El módulo de notificaciones (`hibrido/notificador_telegram.py`) funciona con un esquema híbrido de doble vía:

1. **Camino principal (vía n8n):** Cuando se confirma una detección (`estado = diario`), el sistema envía una petición HTTP `POST` a la URL configurada en `N8N_WEBHOOK_URL` con el siguiente formato JSON:
   ```json
   {
     "mensaje": "<b>Alarma:</b> Objeto detectado...",
     "imagen": "data:image/jpeg;base64,..."
   }
   ```
   **n8n** procesa la solicitud y envía el texto junto con la foto anotada a través de `@AlarmaDiario_bot` hacia el chat o grupo destino.
2. **Camino de respaldo (directo con Telegram):** Si `N8N_WEBHOOK_URL` no está configurada o la instancia de n8n no responde / devuelve error, el sistema envía automáticamente el aviso y la imagen directamente a la API de Telegram usando `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`.

---

## Requisitos Previos

* Un bot de Telegram creado mediante **@BotFather** (ej. `@AlarmaDiario_bot`) con su respectivo **Bot Token**.
* El bot agregado al grupo destino (ej. `"AlarmaDiario"`) con permisos para enviar mensajes, o una conversación iniciada de forma privada con el bot.
* *(Para el camino principal)* Una instancia activa de **n8n** con el workflow **`Webhook a Telegram - enviar-telegram.json`** importado.

---

## Paso 1: Configurar el Workflow en n8n (Camino Principal)

1. Ingresá a tu instancia de **n8n** y creá un nuevo workflow.
2. En el menú superior derecho (`...`), seleccioná **Import from File** y cargá el archivo `Webhook a Telegram - enviar-telegram.json` ubicado en la raíz del repositorio.
3. Abrí el nodo de **Telegram**, vinculá las credenciales con tu `TELEGRAM_BOT_TOKEN` y verificá que el **Chat ID** destino corresponda a tu grupo o chat.
4. Activá el workflow (interruptor **Active** en verde).
5. Abrí el nodo **Webhook**, copiá la **Production URL** (termina en `/webhook/enviar-telegram`) y guardala para el siguiente paso.

---

## Paso 2: Configurar Variables de Entorno (`hibrido/.env`)

El sistema y Docker Compose leen las credenciales desde `hibrido/.env`. Creá ese archivo a partir de la plantilla:

```bash
cp -n hibrido/.env.example hibrido/.env
```

Editá `hibrido/.env` y completá las siguientes variables:

```env
# 1. Token generado por @BotFather (obligatorio para el respaldo directo)
TELEGRAM_BOT_TOKEN=tu_token_aqui

# 2. ID del chat o grupo destino (los grupos empiezan con -100...)
TELEGRAM_CHAT_ID=tu_chat_id_aqui

# 3. URL de producción del Webhook en n8n (termina en /webhook/enviar-telegram)
# Si queda vacía o n8n falla, el aviso sale directo con el bot de arriba
N8N_WEBHOOK_URL=https://n8n.cloud

# 4. Clave de API de Anthropic para el motor Claude
ANTHROPIC_API_KEY=tu_api_key_aqui
```

> **Nota de seguridad:** Por razones de seguridad no se incluyen tokens, claves ni IDs reales en este documento. Nunca subas `hibrido/.env` al repositorio (está excluido en `.gitignore`).

### Cómo obtener el `TELEGRAM_CHAT_ID` automáticamente

1. Escribile un mensaje al bot por privado o dentro del grupo donde lo agregaste.
2. Ejecutá el comando de descubrimiento incluido en el proyecto:
   ```bash
   python hibrido/notificador_telegram.py --chats
   ```
3. Copiá el número de ID que devuelve en consola y pegalo en `TELEGRAM_CHAT_ID` dentro de `hibrido/.env`.

---

## Paso 3: Activar las Notificaciones en `config.json`

Por defecto, las notificaciones están apagadas. Para habilitarlas, abrí `hibrido/config.json` y asegurate de configurar la sección `telegram` en `true`:

```json
"telegram": {
  "activo": true,
  "mensaje": "Alarma de diario detectada"
}
```

---

## Paso 4: Ejecución

### Opción A: Con Docker Compose (Recomendado)

Docker Compose monta `hibrido/config.json` y carga automáticamente las variables desde `./hibrido/.env`:

```bash
docker compose up -d --build hibrido
```

Al iniciar, la consola confirmará el modo activo:
`[telegram] activo, vía n8n; si falla, directo al chat ...`

### Opción B: Ejecución local con Python

Con el entorno virtual activado:

```bash
python hibrido/server.py
```

---

## Paso 5: Pruebas de Verificación

### 1. Prueba integrada del módulo Python
Para validar que `hibrido/.env` funciona y enviar un mensaje real de prueba (verificando n8n y/o el respaldo directo):

```bash
python hibrido/notificador_telegram.py --prueba
```
Si todo está bien configurado, recibirás inmediatamente un mensaje de prueba en el chat o grupo de Telegram.

### 2. Prueba aislada del Webhook de n8n con `curl`
Para verificar únicamente que **n8n** recibe peticiones HTTP y dispara el bot hacia Telegram:

```bash
curl -X POST https://n8n.cloud \
  -H "Content-Type: application/json" \
  -d '{"mensaje": "<b>Prueba:</b> Webhook n8n funcionando"}'
```
Si la configuración es correcta, n8n responderá con estado `200 OK` y enviará el mensaje al chat configurado.
