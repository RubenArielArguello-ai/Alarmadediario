# Alarma de Diario — detector híbrido

Une los dos proyectos en un solo programa: la **diferencia de color en una zona
vigilada** decide *si apareció algo*, y un **modelo de visión** (YOLO-World u
OWLv2) decide *si eso es lo que buscamos*. Qué se busca se escribe en la web, en texto libre: un diario sobre la
alfombra de la entrada, o un lápiz sobre una hoja en un escritorio.

Nada del proyecto original se modificó. `detect_diario.py`, `harness/run_eval.py`
y el workflow de CI siguen exactamente como los dejó el otro equipo; todo lo
nuevo vive en esta carpeta.

---

## Instalación

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r hibrido/requirements.txt
python hibrido/descargar_modelo.py           # OWLv2 (el default): ~620 MB, una sola vez
python hibrido/descargar_modelo.py --todos   # además YOLO-World: ~375 MB más
```

Los pesos quedan en `hibrido/modelos_yolo/` (YOLO-World y su codificador de
texto CLIP) y `hibrido/modelos/` (OWLv2), los dos en `.gitignore`: no van al
repo. Después de bajarlos, todo funciona sin internet.

## Uso

**Con cámara, interfaz web:**

```bash
python hibrido/server.py
```

Abrí <http://localhost:8000> y, con la cámara fija:

1. **Zona a vigilar** → `Dibujar zona`: clic en las 4 esquinas de la hoja (o
   de la alfombra) y `Guardar zona`. Dejala vacía unos segundos: calibra
   solo.
2. **Qué busca el modelo**: escribí qué buscar **en inglés**, una descripción
   por línea (`a pencil`), o usá `Preset lápiz` / `Preset diario`, y
   `Cambiar objetivo`. Al cambiarlo se hace un chequeo enseguida.
3. **Frecuencia de chequeo**: por defecto cada 30 s. En 0 chequea sin pausa.

En cada chequeo se compara la zona contra cómo estaba vacía. Si cambió, se espera
a que quede quieta y se le pregunta al modelo; si el modelo reconoce el objeto
del prompt, suena la alarma. Si hay un objeto pero es otro, queda en
`descartado` y no suena.

**Sin cámara, comparando dos fotos:**

```bash
python hibrido/cli.py --fondo sin_diario.jpg --actual con_diario.jpg
python hibrido/cli.py --fondo hoja.jpg --actual hoja_con_lapiz.jpg --prompts "a pencil" --nombre lápiz
```

Agregá `--comparar` para correr también el `detect_diario.py` original y ver los
dos resultados lado a lado.

**Evaluación automática:**

```bash
python harness/run_eval_hibrido.py                # rápido, solo color
python harness/run_eval_hibrido.py --con-modelo   # pipeline completo
```

---

## Cómo funciona

```
frame de cámara (fija)
     |
[0] ¿toca chequear?  cada `intervalo_chequeo` s (30 por defecto, 0 = siempre)
     |   entre chequeos no se analiza nada
     v
[1] movimiento (gris, ~1 ms)
     |   ¿hay una mano o alguien pasando? -> esperar, no decidir nada
     v
[2] diferencia de color (LAB, ~5 ms)
     |   ¿cambió algo en la zona respecto de cuando estaba vacía?
     |   si no ve nada, acá se corta y el modelo nunca se despierta
     v
[3] modelo: OWLv2 local (~0.8 s a 320) o Claude en la nube
     |   ¿eso que hay ahí es lo que dice el prompt?
     |   recibe SOLO el recorte que marcó el color, no el frame entero
     v
[4] fusión -> veredicto -> N confirmaciones seguidas -> ALARMA
```

La premisa, igual que en el proyecto original: **el objeto, una vez apoyado, no
se mueve**. Mientras hay movimiento no se decide nada, porque es una mano o una
persona pasando. Recién cuando la escena se queda quieta *y* además cambió
respecto de la zona vacía, tiene sentido preguntar.

### Chequeo periódico

Cada `intervalo_chequeo` segundos se abre un chequeo: comparar, esperar a que
quede quieto, preguntarle al modelo. Termina con un veredicto (`vigilando`,
`diario` o `descartado`) y se agenda el próximo. Si en `max_segundos_chequeo` no
pudo concluir porque había movimiento todo el tiempo, se abandona hasta el
siguiente.

Entre chequeos no se mira la cámara, así que al abrir cada chequeo se compara
la zona con cómo estaba cuando se llegó al último veredicto:

- **No cambió** → se reutiliza el veredicto sin volver a correr el modelo
  ("Lápiz presente", "Sigue el mismo objeto").
- **Cambió** (sacaron el lápiz y pusieron otra cosa mientras no mirábamos) →
  el veredicto anterior se descarta y se vuelve a preguntar. Si el objeto
  vuelve a coincidir con el prompt, es una alarma nueva.

Cambiar el prompt desde la web también descarta el veredicto y adelanta el
chequeo a ese momento.

### Validador 1 — color (`validador_color.py`)

El detector original comparaba en **escala de grises**. El problema es que en
gris una sombra y un diario se parecen demasiado. Este compara en espacio
**LAB**, que separa la luz (L) del color (a, b), y eso habilita dos cosas:

- **Descartar sombras.** Una sombra baja L pero casi no mueve a/b. Un objeto
  nuevo cambia el tono, o aclara la zona. La regla es: si se oscureció *sin*
  cambiar de tono *y conservando al menos el 45% de su luz*
  (`sombra_luz_min`), es sombra. Ese último límite es lo que permite ver
  objetos negros o grises sobre una hoja blanca: una birome negra baja la luz
  al ~10%, una sombra de mano al ~60%.
- **Medir si parece papel** (solo con `exigir_papel: true`, el perfil del
  diario). Score 0-1 que mezcla tres señales: poca saturación
  (el papel es acromático, una toalla roja no), buen brillo (el papel refleja
  más que casi cualquier alfombra) y mucho contraste interno (el texto impreso
  genera negros sobre blanco). Se mide **solo sobre los píxeles que cambiaron**,
  no sobre el rectángulo entero: un diario enrollado ocupa menos de la mitad de
  su bounding box y el resto es alfombra, que ensucia las tres medidas.
  Para cualquier otro objeto se deja apagado: un lápiz no parece papel, y qué
  objeto es lo decide el modelo con el prompt.

### Validador 2 — el modelo (`modelo.py`, `modelo_claude.py`, `modelo_yolo.py`)

Reciben el recorte de lo que cambió y deciden si es el objeto buscado. Qué se
busca se cambia desde la web, en caliente. Se elige el motor con
`modelo.motor` en `config.json`, o con `python hibrido/server.py --motor claude`:

| motor | dónde corre | tiempo por consulta* | prompt en español | costo |
|---|---|---|---|---|
| **`owlv2`** (default) a 320 | local | ~0.8 s | no | gratis |
| `claude` | API de Anthropic | a medir con tu clave | **sí** | por consulta |
| `openrouter` | OpenRouter (Claude, Gemini, GPT…) | a medir con tu clave | **sí** | por consulta |
| `yolo_world` | local | ~0.6 s | no | gratis |

\* Mac Intel i7-7567U de 2 núcleos.

**Medido con fotos reales** de un escritorio (cámara del iPhone), sobre el
recorte que arma el validador de color:

3 biromes (dos sobre la hoja y una sobre la mesa) contra anteojos, control
remoto, celular, mano y hoja vacía, con `a pen` + `a ballpoint pen`:

| OWLv2 | peor "sí" | peor "no" | separación | tiempo |
|---|---|---|---|---|
| 256 | 0.51 | 0.13 | 0.38 | 0.7 s |
| **320** (default) | **0.48** | **0.08** | **0.40** | 1.1 s |
| 352 | 0.36 | 0.12 | 0.24 | 1.4 s |
| 384 | 0.32 | 0.18 | 0.15 | 1.6 s |
| 640 (medido antes, 2 biromes) | 0.21 | 0.05 | 0.16 | 4–7 s |

YOLO-World S @ 640, `pen`: birome 0.04, anteojos **0.08**.

- **OWLv2 a 320** es la configuración que mejor separa: todo lo que no es
  birome da 0.08 o menos, las biromes 0.48–0.72. Umbral 0.30, en el medio.
  Con la foto *entera* 320 daba falsos positivos; con el recorte, es la mejor.
- **Más de una descripción ayuda**: con `a pen` solo, el peor "sí" baja de
  0.48 a 0.36.
- **El margen del recorte**: 40 px es el mejor. Con 20 px se pierde parte de
  la birome (0.19); con 60 px entra más contexto y empeora un poco.
- **Hilos de CPU**: uno por núcleo físico. Con 2 hilos tardó 1.10 s, con 4
  (los lógicos) 1.30 s.
- **YOLO-World no sirve para esto**: a unos anteojos les dio más puntaje de
  "pen" que a una birome real. Cuando lo equivocado puntúa más alto que lo
  correcto no hay umbral que lo arregle. Queda como opción, pero no se
  recomienda.
- **Los prompts de OWLv2 y YOLO-World van en inglés**: con OWLv2, `un lápiz`
  dio 0.02 contra 0.90 de `a pencil`.
- Límite de OWLv2 a 320, visto en simulación: distingue peor objetos parecidos
  (una birome negra, buscando un lápiz, dio 0.33).
- Ultralytics (YOLO-World) manda por defecto estadísticas de uso a Google
  Analytics; la app lo apaga al cargar el modelo, solo para su proceso.

#### El motor `claude`

Le manda el recorte a Claude con el objeto buscado y recibe un veredicto en
JSON validado contra un esquema: si está, con qué probabilidad, dónde y qué
ve. Entiende la descripción **en español** (`birome`, `lápiz`) y distingue
objetos parecidos. Modelo por defecto `claude-opus-5-5` con esfuerzo `low`;
se cambia en `modelo.claude` (Sonnet 5.5 o Haiku 5.5 son más baratos).

- **Necesita una clave de la API** en el entorno del servidor:
  `export ANTHROPIC_API_KEY=...` en la misma Terminal donde se arranca. Sin
  ella, el servidor avisa al arrancar. Nunca va en archivos del repo.
- **Las imágenes salen de la máquina**: cada consulta sube el recorte (no el
  video) a la API de Anthropic.
- **Cuesta por consulta**, pero solo se consulta cuando el color vio algo
  nuevo, y con una sola confirmación. El servidor imprime los tokens y una
  estimación del gasto de cada consulta.
- Un error de red o de la API **no** se toma como "no está": se registra y el
  chequeo se reintenta.
- Si el modelo declina una consulta, la API la reintenta en otro modelo
  (`fallbacks: "default"`); Haiku no tiene ese respaldo.

#### El motor `openrouter`

Lo mismo que `claude` (mismo prompt, mismo esquema, mismas validaciones), pero
la consulta va a [OpenRouter](https://openrouter.ai), que con **una sola
clave** da acceso a modelos de muchos proveedores. Sirve para comparar modelos
y quedarse con el más barato que acierte. Se elige el modelo en
`modelo.openrouter.modelo` (default `anthropic/claude-opus-5.5`, el mismo
Claude al mismo precio por token que directo).

- Necesita `OPENROUTER_API_KEY` en el entorno del servidor.
- El recorte pasa por OpenRouter **y** por el proveedor del modelo.
- No hay reintento automático en otro modelo si el modelo declina.
- El costo real de cada consulta lo informa OpenRouter en la respuesta, y el
  servidor lo imprime.
- Pide `require_parameters`: solo usa proveedores que respeten el formato JSON.

### Cuando cambia la escena

Tres reglas que evitan falsas alarmas vistas en la prueba real, con cualquier
motor:

- **Solo cuenta lo que está sobre lo nuevo.** Una detección del modelo vale
  si su centro cae dentro de la zona y su caja contiene al menos un 15% de
  todo lo que cambió (`deteccion.solape_minimo`). El recorte tiene margen y
  puede incluir cosas que ya estaban: una falsa alarma vino de un control
  remoto al borde de la hoja, que contiene 0% de lo nuevo. (Una primera
  versión medía "cuánto de la caja cambió" y descartaba biromes reales: el
  color solo ve la tapa, el 9% de la caja.)
- **Si lo nuevo es chico, el modelo ve más.** De una birome transparente el
  color solo detecta la tapa; el recorte se agranda hasta 288 px de lado
  (`deteccion.recorte_lado_minimo`) para que el modelo vea el objeto entero.
  Medido con fotos reales y ruido de cámara: birome detectada del 75% al 100%
  de las veces, anteojos 0% en los dos casos.
- **Si cambia casi toda la zona, se recalibra.** Más del 60%
  (`color.cobertura_maxima`) no es un objeto: se movió la hoja o la cámara, o
  cambió la luz. Se espera a que quede quieta y se recalibra.
- **Lo que no es el objeto y no se mueve pasa al fondo.** Si dos chequeos
  seguidos ven algo que no es lo buscado, y la zona no cambió entre medio, se
  incorpora a la referencia. Así se absorbe una cámara o una hoja que se
  corrió un poco, o algo que alguien dejó. Lo que sí es el objeto buscado
  nunca se absorbe, y tampoco algo sobre lo que el modelo dudó (alguna
  consulta llegó a la mitad del umbral): eso se vuelve a verificar. Sin esta
  salvedad, una birome que el modelo no confirmó a la primera pasaba al fondo
  y no se detectaba nunca más.

### Fusión (`fusion.py`)

| modo | qué hace | cuándo usarlo |
|---|---|---|
| `cascada` | el color filtra, el modelo decide. El modelo **solo corre** si el color vio algo | **default**. Lo más barato y lo que menos falsos positivos da |
| `and` | los dos tienen que coincidir | igual de estricto, pero el modelo corre siempre |
| `or` | con que uno diga que sí, alcanza | más sensible, más falsos positivos |
| `ponderado` | promedio pesado de los dos scores | si querés que una señal fuerte compense a la otra |
| `solo_color` | apaga el modelo | equivale al proyecto original, pero en color |
| `solo_modelo` | apaga la validación de color | para medir cuánto aporta el color |

Se cambia desde la UI o con `python hibrido/server.py --modo and`.

---

## Qué gana cada uno con el otro

**El color le recorta la escena al modelo.** En vez de mandarle el frame
entero, le manda solo la región que cambió, con un margen. El objeto pasa a
ocupar casi todo el cuadro y la confianza sube muchísimo:

| entrada a OWLv2 | resolución | confianza |
|---|---|---|
| foto entera | 960 (nativa, lenta) | 0.62 |
| foto entera | 640 | 0.32 |
| **recorte del validador de color** | **640** | **0.90** |

Medido sobre la foto real de la entrada. Es decir: con el recorte, a 640 se
obtiene *mejor* confianza que con la foto entera a 960, y bastante más rápido.

**El modelo tapa los falsos positivos del color.** El validador de color no
distingue un diario de una caja, un zapato o un paquete. Cuando el color dice
"apareció algo" pero el modelo dice "no es un diario", el sistema pasa al estado
`descartado` en vez de disparar la alarma.

## Resultados del harness

`python harness/run_eval_hibrido.py` (sin `--con-modelo`) — 8/8, precisión 1.00,
recall 1.00:

| caso | perfil | espera | ΔE | papel | resultado |
|---|---|---|---|---|---|
| diario sobre la alfombra | diario | sí | 55.0 | 0.78 | detecta |
| solo una sombra | diario | no | 0.0 | — | descarta |
| objeto rojo saturado | diario | no | 90.3 | 0.21 | descarta (cambió mucho, pero no es papel) |
| misma escena + ruido de sensor | diario | no | 0.0 | — | descarta |
| lápiz sobre hoja blanca | hoja | sí | 70.1 | 0.33 | detecta |
| birome negra sobre hoja blanca | hoja | sí | 83.4 | 0.24 | detecta |
| sombra de una mano sobre la hoja | hoja | no | 0.0 | — | descarta |
| hoja vacía + ruido de sensor | hoja | no | 0.0 | — | descarta |

El caso del objeto rojo es el interesante del perfil diario: el color cambió
muchísimo (ΔE 90) y aun así no dispara, porque el score de papel queda en 0.21
contra un umbral de 0.35. En el perfil hoja, los dos interesantes son el lápiz
(papel 0.33: con `exigir_papel` no habría disparado) y la birome negra, que con
la regla de sombras anterior (sin `sombra_luz_min`) se descartaba como sombra:
corriendo el harness con `sombra_luz_min: 0` da 7/8 y falla justo ese caso.

Los casos de hoja prueban **solo la etapa de color** (que el objeto se vea como
cambio y la sombra no). Qué objeto es lo decide el modelo con el prompt de la
web, y eso no se evalúa en el harness porque depende de cada prompt.

**Ojo con este número: valida solo el validador de color, no el pipeline
híbrido completo.** Sin `--con-modelo`, `run_eval_hibrido.py` fuerza el modo de
fusión a `solo_color` y OWLv2 nunca se instancia. Los 8 casos son sintéticos
(generados en código, no fotos reales) porque `data/pares/` no existe en el
repo. "1.00 / 1.00" es un buen resultado de regresión para la parte de color,
pero no es evidencia de que la fusión con el modelo funcione — para eso hay que
correr `--con-modelo` y, mejor todavía, agregar pares de fotos reales en
`data/pares/`. Como referencia, sí probamos la fusión completa (los 4 modos:
`cascada`, `and`, `or`, `ponderado`) con OWLv2 real sobre fotos reales de la
entrada — ver "Verificación" más abajo.

---

## Ajustes

Todo está en `config.json`, comentado con claves `_nota`. Los que más importan:

- `deteccion.intervalo_chequeo` (30) — cada cuántos segundos se chequea la zona.
  0 = sin pausa. También se cambia desde la web.
- `deteccion.max_segundos_chequeo` (30) — tope de un chequeo que no puede
  concluir porque hay movimiento.
- `deteccion.cooldown_alarma` (30) — segundos mínimos entre dos alarmas. Igual
  al intervalo, para que sacar y volver a poner el objeto vuelva a avisar en el
  chequeo siguiente.
- `color.delta_e_minimo` (16) — cuánto tiene que cambiar el color. ΔE 2.3 es lo
  mínimo que ve el ojo; por debajo de 10 es ruido de sensor.
- `color.exigir_papel` (false) — `true` solo para el diario. Para cualquier otro
  objeto, `false`.
- `color.papel_minimo` (0.35) — si se exige papel, cuán "papel" tiene que
  parecer. Diario real: 0.59. Objeto rojo: 0.21.
- `color.sombra_luz_min` (0.45) — una zona que se oscurece sin cambiar de tono
  cuenta como sombra solo si conserva al menos esta fracción de su luz.
- `modelo.motor` (`owlv2`) — qué modelo reconoce el objeto: `owlv2`,
  `claude`, `openrouter` o `yolo_world`. Lo común (prompts, nombre, device)
  está en `modelo`; el umbral y la resolución, en la sección de cada motor.
- `modelo.owlv2.resolucion` (320) y `modelo.owlv2.confianza_minima` (0.30) —
  ver el barrido de arriba. **Los scores de OWLv2 no son probabilidades**:
  si cambiás la resolución, recalibrá el umbral.
- `modelo.owlv2.hilos` (0) — hilos de CPU; 0 = uno por núcleo físico.
- `deteccion.confirmaciones_necesarias` (2) — veredictos positivos seguidos
  antes de disparar. `deteccion.segundos_entre_inferencias` (1) — pausa entre
  esas consultas.

## Estados

| estado | significa |
|---|---|
| `calibrando` | aprendiendo cómo es la zona vacía (15 frames, se usa la mediana para que una persona que cruce no arruine la referencia) |
| `vigilando` | todo normal |
| `movimiento` | algo se mueve, no se decide nada |
| `estabilizando` | apareció algo, esperando que se quede quieto |
| `verificando` | consultando al modelo |
| `diario` | el objeto del prompt, confirmado por los dos validadores → alarma. El nombre quedó de cuando solo se buscaba el diario; la web muestra el nombre del objeto |
| `descartado` | hay un objeto en la zona, pero no es el del prompt |

## Salidas

- `hibrido/capturas/` — foto anotada de cada alarma (cian = color, verde = modelo)
- `hibrido/capturas/detecciones.csv` — una fila por alarma con las dos señales
- webhook a n8n — desactivado por defecto; se prende en `config.json`
  (`webhook.activo`). Es el mismo endpoint que usaba `detect_diario.py`.
- aviso por Telegram — desactivado por defecto. Manda la foto anotada de la
  alarma a un chat o grupo. Ver abajo.

## Aviso por Telegram

1. **Crear el bot.** En Telegram, hablarle a `@BotFather`, mandarle `/newbot` y
   seguir los pasos. Al final da el token del bot.
2. **Guardar las credenciales.** Copiar `hibrido/.env.example` a `hibrido/.env` y
   completar `TELEGRAM_BOT_TOKEN`. `hibrido/.env` no se sube a GitHub: el token
   nunca va en `config.json`.
3. **Sacar el chat.** Escribirle algo al bot (o agregarlo al grupo y escribir en
   el grupo) y correr `python hibrido/notificador_telegram.py --chats`. Copiar el
   número a `TELEGRAM_CHAT_ID` en `hibrido/.env`.
4. **Probar.** `python hibrido/notificador_telegram.py --prueba` tiene que dejar
   un mensaje en el chat.
5. **Prender.** En `config.json`, `telegram.activo` en `true`, y reiniciar el
   servidor. Al arrancar muestra `[telegram] activo, al chat ...`.

Cada alarma nueva manda la foto con el texto de `telegram.mensaje`. El envío va
en un hilo aparte: si Telegram tarda o no responde, el video no se frena, y el
error queda en la terminal como `[telegram] ...`.

Si en vez de hablar directo con Telegram se quiere usar la API
`Alarmadediario-notificador` del equipo, completar `telegram.notificador_url`
(ej. `http://localhost:8001/api/notificarTelegram`). En ese caso se manda solo el
texto y las credenciales las tiene esa API. Ojo: esa API también usa el puerto
8000 por defecto, así que hay que levantarla en otro (`--port 8001`).

### Vía n8n, con respaldo directo

El camino principal es el workflow de n8n `Webhook a Telegram - enviar-telegram.json`
(en la raíz del repo). Completar `N8N_WEBHOOK_URL` en `hibrido/.env` con la URL de
producción de su nodo Webhook (termina en `/webhook/enviar-telegram`). Cada alarma
le manda `{"mensaje": "<b>...</b> ...", "imagen": "data:image/jpeg;base64,..."}` (texto en HTML,
foto como data URI) y n8n la reenvía al
grupo. Si n8n no contesta o responde error, el aviso sale directo con el bot de
`hibrido/.env`. Al arrancar se ve `[telegram] activo, vía n8n; si falla, directo al chat ...`.

## Cámara Blink

En vez de la webcam, el detector puede usar una cámara Blink, conectada a
cualquier WiFi (todo pasa por la nube de Blink):

1. `pip install blinkpy` (necesita Python 3.10 o más).
2. `python hibrido/camara_blink.py --login`: pide el mail, la clave y el código que
   manda Blink. Deja la sesión en `hibrido/.blink_sesion.json` (no se sube a GitHub).
3. `python hibrido/camara_blink.py --foto "Oficina"`: prueba una foto.
4. `python hibrido/server.py --blink` (o `camara.tipo: "blink"` en `config.json`).

**Solo dos cámaras:** la app ofrece únicamente la webcam de la notebook
(`camara.indice`) y la Blink de `camara.blink.nombre` ("Oficina"). Las demás
cámaras de la cuenta Blink no se pueden elegir, ni desde la UI ni con `--blink`
(un nombre distinto corta el arranque). Para habilitar otra, se cambia el nombre
en `config.json`.

**Cambiar de cámara sin reiniciar:** en la UI, panel **Cámara**, elegir "Cámara de
la notebook" o "Blink «Oficina»" y tocar **Usar esta cámara**. Si la nueva no
abre, sigue la anterior y se ve el motivo. Cada cámara recuerda su propia zona
(`roi_por_camara` en `config.json`) y su resolución del modelo (320 la webcam,
640 la Blink, en `owlv2.resolucion_por_camara`).

**Credenciales:** la sesión de Blink (`hibrido/.blink_sesion.json`) se guarda
sin la clave, solo con permisos para tu usuario, y está en `.gitignore`. Cada
integrante del equipo usa su propia cuenta Blink con su propio `--login`: el
repo no lleva ningún dato de la cuenta, solo el nombre de la cámara.

Blink no da video en vivo: el detector le pide una foto cada
`camara.blink.intervalo_s` segundos (60, el mínimo que conviene para no chocar
con los límites de Blink) y analiza siempre la última. Volver a marcar la zona
(ROI), porque la imagen es otra. Si la cámara falla `fallas_para_avisar` veces
seguidas, avisa por Telegram que no responde. Si al arrancar está offline, el
servidor no levanta y lo dice.

## Verificación (rama `fix/hibrido-robustez`)

Se corrigieron dos bugs reales encontrados en revisión de código, y se
verificó todo con ejecuciones reales (no solo lectura), sobre `detector.py`:

**1. `cooldown_alarma` no frenaba nada.** El estado pasaba a `diario` sin
mirar el cooldown; solo se usaba para decidir si actualizar el reloj interno.
Si el diario se sacaba y se volvía a poner (o alguien probaba el sistema
moviéndolo), cada ciclo disparaba una alarma nueva sin importar el tiempo
mínimo configurado. Afectaba **dos** caminos del código: el de
`resolver_inferencia()` (con modelo) y el síncrono de `solo_color` — cada uno
tenía su propia copia del bug. Se centralizó en `_puede_entrar_diario()` y se
verificó con un test que simula: aparece el diario (alarma 1) → se retira → 
reaparece enseguida (NO debe generar alarma 2, sigue en cooldown) → se espera
el cooldown → reaparece (ahora sí, alarma 2). Resultado: `2 alarmas nuevas`,
como se esperaba.

**2. Estado compartido sin lock entre hilos.** `procesar()` corre en un hilo
del pool (`asyncio.to_thread`, llamado en cada frame) mientras
`resolver_inferencia()` se llama desde el loop de eventos cuando termina una
inferencia que corrió en OTRO hilo. Los dos leían y escribían `self.estado`,
`self.confirmaciones`, `self._ultimo_color`, etc. sin ninguna sincronización.
Se agregó un `threading.RLock()` que protege ambos caminos, dejando **fuera**
del lock la parte lenta (la inferencia de OWLv2 en sí, que puede tardar varios
segundos) para no bloquear la captura de video.

**Integración color + modelo**, probada con OWLv2 real sobre las fotos reales
de la entrada, en los 4 modos de fusión:

| modo | estado | color_ok | modelo_ok | confianza | cajas |
|---|---|---|---|---|---|
| `cascada` | diario | sí | sí | 0.81 | 2 |
| `and` | diario | sí | sí | 0.81 | 2 |
| `or` | diario | sí | sí | 0.81 | 2 |
| `ponderado` | diario | sí | sí | 0.83 (0.35·color + 0.65·modelo) | 2 |

Y sobre la foto vacía (repetida, sin objeto nuevo): `estado=vigilando`, sin
alarma, en los 4 modos.

## Verificación del chequeo periódico (hoja blanca + lápiz)

Simulación de una sesión con la cámara fija, recuadro sobre la hoja, chequeo
cada 30 s, el modelo real y el prompt `a pencil` / `a yellow pencil`. Las escenas
son sintéticas (un lápiz y una birome dibujados sobre una hoja), y el reloj es
simulado: avanza 0.1 s por frame pero no mientras corre una inferencia.

| t (s) | qué pasa | qué hizo el sistema |
|---|---|---|
| 0 | hoja vacía | calibra en 1.4 s; chequeo a 1.5 s: sin cambios |
| 20 | una mano pasa por encima | nada: fue entre chequeos |
| 21 | se apoya el lápiz | chequeo a 31.5 s: cambio → 3 s quieto → conf 0.93 ×2 → **alarma a 36.6 s** |
| 50 | entre chequeos cambian el lápiz por una birome negra | chequeo a 66.6 s: la zona no es la del veredicto, vuelve a preguntar → conf 0.00 ×2 → `descartado`, sin alarma |
| — | la birome sigue ahí | chequeo a 101.5 s: "Sigue el mismo objeto", **sin correr el modelo** |
| 110 | se saca la birome | chequeo a 131.5 s: sin cambios |
| 140 | se vuelve a apoyar el lápiz | **segunda alarma a 166.6 s** |

La tabla es con OWLv2. Con YOLO-World (umbral 0.03) el resultado es el mismo:
las dos alarmas en los mismos instantes, la birome descartada (0.000) y el
atajo sin modelo; el lápiz dio 0.042.

Seis inferencias en total, que en la simulación no cuentan tiempo. En la vida
real cada una tardó entre 6 y 30 s con OWLv2 a 640 (la alarma llega 15–60 s
más tarde de lo que muestra la tabla) y entre 0.7 y 3.6 s con YOLO-World.

## Límite conocido

La etapa de movimiento sigue usando escala de grises con un umbral fijo de 25,
heredada del proyecto original. Es barata y alcanza para lo que hace, pero no ve
un objeto que tenga la misma luminancia que la alfombra aunque sea de otro
color. No es un problema en la práctica porque la etapa 2 sí lo ve —
simplemente ese frame no se marca como "movimiento".

## Docker

La imagen instala `hibrido/requirements.txt` sobre Python 3.11.15 y copia el
código y la interfaz web. `.dockerignore` excluye `config.json`, archivos de
entorno y credenciales, entornos virtuales, pesos, capturas e imágenes locales;
no se copian esos datos a la imagen. Compose monta el `config.json` existente
del host para que la aplicación pueda leerlo. El servicio de prueba lo monta
como solo lectura, para que una prueba web no pueda sobrescribirlo. El servicio
normal lo monta con escritura para conservar los ajustes cambiados desde la UI.

Los pesos permanecen fuera de la imagen, en volúmenes persistentes que coinciden
con las rutas `hibrido/modelos` (OWLv2) y `hibrido/modelos_yolo` (YOLO-World)
del código. Las capturas y el CSV se guardan en `hibrido/capturas` en el host.

Desde la raíz del repositorio:

```bash
docker compose build hibrido
```

La imagen local resultante se llama `alarmadediario-hibrido:latest`. El
repositorio no define un registro ni un flujo CI de publicación. Para publicarla,
primero autenticá Docker mediante el mecanismo aprobado por el equipo y usá el
nombre real del registro y namespace:

```bash
docker image tag alarmadediario-hibrido:latest "${REGISTRY}/${NAMESPACE}/alarmadediario-hibrido:${TAG}"
docker image push "${REGISTRY}/${NAMESPACE}/alarmadediario-hibrido:${TAG}"
```

No guardes credenciales del registro en el repositorio ni en la imagen. No se
ejecutó `docker push`.

### Prueba web, sin cámara ni carga de modelos

Este modo sirve FastAPI, pero no carga pesos, no abre la cámara ni inicia la
captura. Ejecutalo y mantené esa terminal abierta:

```bash
docker compose run --rm --publish 127.0.0.1:8000:8000 hibrido-prueba
```

En otra terminal, verificá la página HTTP:

```bash
curl -fsS http://127.0.0.1:8000/
```

Abrí <http://127.0.0.1:8000/> en el navegador. Para detener la prueba, usá
`Ctrl+C` en la terminal donde corre `docker compose run`; el contenedor se
elimina automáticamente. La configuración está montada como solo lectura y
este servicio no monta rutas de capturas ni de pesos.

### Ejecución real

La ejecución normal carga el modelo y luego abre la cámara. No la inicies hasta
tener un modelo disponible y un dispositivo de cámara accesible desde el
contenedor:

```bash
docker compose up hibrido
```

La UI se publica solo en la máquina local, en <http://127.0.0.1:8000/>. Para
detener y retirar el contenedor:

```bash
docker compose down
```

Los volúmenes de pesos no se eliminan con `docker compose down`. Si los pesos
locales no están disponibles, el motor OWLv2 puede intentar descargarlos al
iniciar. Para descargarlos deliberadamente al volumen correspondiente:

```bash
docker compose run --rm hibrido python descargar_modelo.py
```

Para descargar ambos modelos locales:

```bash
docker compose run --rm hibrido python descargar_modelo.py --todos
```

Estos comandos requieren internet y descargan pesos; no son necesarios para la
prueba web. La imagen usa la arquitectura nativa de Docker y no instala CUDA;
dentro del contenedor Linux no está disponible el backend MPS de Apple Silicon.

**Limitación de cámara en macOS:** el servidor abre un índice de cámara mediante
`cv2.VideoCapture` y un índice entero (`--camara`). No hay implementación para
URLs RTSP ni cámaras IP. Docker Desktop en macOS no expone automáticamente ni
garantiza el acceso del contenedor a la cámara integrada del Mac; por eso la
ejecución real con esa cámara no está validada y puede fallar aunque el
contenedor y el modelo estén disponibles. Para usar esa cámara desde Docker en
Mac falta un puente que presente la captura como un dispositivo V4L2 accesible
desde la VM Linux de Docker Desktop; ese puente no forma parte de este proyecto.
La alternativa disponible es ejecutar el servidor nativamente en macOS. En un
host Linux con una cámara V4L2, la adaptación concreta consiste en mapear el
dispositivo al contenedor (por ejemplo, `/dev/video0:/dev/video0`) y usar el
índice entero correspondiente con `--camara 0`; ese mapeo no se añade por
defecto porque no es portable a macOS y no ha sido probado aquí. No se configura
ni se afirma soporte automático para cámaras USB, IP o RTSP.

La prueba web escucha en el puerto 8000, publicado solo en `127.0.0.1`. El
Compose normal puede cambiar los ajustes de `config.json`, porque la UI persiste
los cambios allí; revisá ese archivo antes de iniciar el servicio real. El
servicio `hibrido-prueba` lo protege con un montaje de solo lectura.

La UI y sus endpoints de configuración no tienen autenticación. El binding a
`127.0.0.1` evita publicarlos en otras interfaces del host en esta configuración
de Compose, pero no es protección suficiente para un despliegue accesible desde
Internet o una red compartida. No cambies el puerto a una interfaz pública ni
publiques el servicio hasta proteger la UI y todos sus endpoints con
autenticación y transporte seguro. `/api/config` devuelve la configuración de
la aplicación; no guardes credenciales en `config.json`.

Uvicorn escucha en `0.0.0.0:8000` dentro del contenedor para que Docker pueda
alcanzarlo; Compose publica el puerto del host únicamente en `127.0.0.1:8000`.
Esto es una configuración local segura, no un ingreso remoto a una nube privada.
Para un despliegue privado, mantené la aplicación en una red privada de
contenedores y permití el acceso solo desde un gateway/reverse proxy confiable
que aplique autenticación y TLS. Este repositorio no incluye ni configura ese
gateway; no publiques directamente el puerto 8000 ni lo enlaces a `0.0.0.0`.

La implementación híbrida disponible todavía abre la cámara por índice y no
acepta cámara IP/RTSP/SRT. La integración atribuida a Matías y su documento
explicativo no aparecen en el código, historial ni ramas remotas disponibles al
revisar este repositorio. No se agregan dependencias FFmpeg/SRT sin una ruta de
código que las use. Docker no puede usar esa cámara hasta integrar y verificar
la implementación real y definir cómo inyectar cualquier credencial como
secreto de ejecución, sin incluirla en configuración, imagen, argumentos o
logs.

La imagen se puede construir y publicar en el registro que el equipo elija, pero
esta configuración de Compose no es un despliegue público listo: los endpoints
de la UI y configuración no tienen autenticación. Mantené el puerto enlazado a
localhost o protegé todos los endpoints con autenticación y transporte seguro
antes de exponerlos en una red compartida o en Internet.

### Servidor privado (preparación)

El servicio normal conserva el reinicio automático (`unless-stopped`) y sigue
publicando el puerto únicamente en `127.0.0.1` del servidor. `WEB_PORT` es la
única variable de Compose: es opcional, debe ser un puerto disponible del host
y por defecto vale `8000`. Se puede definir en el entorno del comando o en un
archivo `.env` local no versionado; no cambia la dirección de escucha, que
permanece en localhost. No hay variables obligatorias ni datos de cámara
configurados para el despliegue.

En un servidor nuevo hay que preparar el `hibrido/config.json` de forma segura
en el host y conservarlo fuera de la imagen; Compose lo monta porque la UI
guarda allí los ajustes. Las capturas usan `hibrido/capturas` y los modelos
persisten en volúmenes Docker. No copies credenciales a `config.json`, al
archivo `.env` ni a la imagen. La aplicación no tiene autenticación: para
administrarla remotamente, mantené el puerto en localhost y accedé mediante un
túnel SSH o una solución de acceso privado que autentique y cifre la conexión;
no publiques `8000` ni lo enlaces a `0.0.0.0`.

La configuración permite construir y mantener el contenedor en el servidor,
pero todavía no habilita la ejecución real de detección allí: el código abre
una cámara por índice local y no implementa SRT. No ejecutes el servicio normal
hasta integrar y verificar la implementación de cámara real. El servicio
`hibrido-prueba` sirve únicamente para web sin detector, modelo ni cámara y no
certifica la integración.
