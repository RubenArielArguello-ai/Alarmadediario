# Alarmadediario — Integración con Telegram

El detector híbrido llama al workflow **Webhook a Telegram** cuando confirma una alarma. Envía un `POST` con `mensaje` en HTML y, si hay una captura, `imagen` como data URI en base64. El workflow reenvía el aviso al grupo AlarmaDiario.

## Paso 2: Configurar Variables de Entorno (`hibrido/.env`)

1. Importá [el workflow de n8n](../Webhook%20a%20Telegram%20-%20enviar-telegram.json), asigná las credenciales del bot en los nodos de Telegram y seleccioná el chat de destino. El bot debe tener permiso para publicar en ese chat.
2. Activá el workflow y copiá la URL de producción del nodo Webhook a `N8N_WEBHOOK_URL` en `hibrido/.env`. Usá [`hibrido/.env.example`](../hibrido/.env.example) como referencia.
3. Activá `telegram.activo` en `hibrido/config.json`. Dejá `telegram.notificador_url` vacío para que el notificador use n8n.
4. Para habilitar el respaldo directo cuando n8n falla, configurá también `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `hibrido/.env`.
5. Reiniciá el servicio para que lea las variables. Docker Compose las carga con `env_file`.

El detector llama a [`hibrido/notificador_telegram.py`](../hibrido/notificador_telegram.py) desde [`hibrido/server.py`](../hibrido/server.py). Las credenciales se guardan en n8n y en el archivo local `hibrido/.env`.

## Prueba

Generá una alarma con un objeto configurado. Verificá la ejecución del workflow, el mensaje con foto en el grupo y la línea `[telegram] aviso enviado vía n8n` en el registro de la aplicación.

El equipo reportó que el webhook respondió correctamente y el grupo recibió el aviso con foto. La [validación física del detector](pruebas/qa-deteccion-hibrida/RESULTADOS.md) dio positivo con un lápiz, una pila AA y una moto de juguete. [Prueba de integración en el PR #12](https://github.com/RubenArielArguello-ai/Alarmadediario/pull/12).
