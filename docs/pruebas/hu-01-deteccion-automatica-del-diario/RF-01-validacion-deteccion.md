# RF-01 — Validación de la detección automática del diario

Guía de pruebas de integración de HU-01 para la versión final. Las imágenes del
diario son sintéticas o semisintéticas. La validación física con lápiz, pila AA y
moto de juguete está en [RF-02](RF-02-integracion-detector-hibrido.md).

## Preparación (una sola vez)

Desde la raíz de un clon de `dev`, con Python 3.11 o 3.12:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r hibrido/requirements.txt
```

Para el paso 1, configurá `ANTHROPIC_API_KEY` en el entorno de la terminal.
El detector usa el filtro de color y consulta a Claude en modo cascada cuando
la zona cambia. El umbral de Claude en la configuración de entrega es 0,60.

## Datos de prueba

| Archivo | Caso |
|---|---|
| [alfombra_vacia.jpg](datos/alfombra_vacia.jpg) | Zona vacía de referencia. |
| [alfombra_con_diario.jpg](datos/alfombra_con_diario.jpg) | Composición semisintética. Imagen de un diario sobre la foto de la alfombra. |
| [alfombra_con_sombra.jpg](datos/alfombra_con_sombra.jpg) | La misma zona con una sombra. |

## Paso 1 — Detectar el diario en la imagen de prueba

```bash
datos=docs/pruebas/hu-01-deteccion-automatica-del-diario/datos
python hibrido/cli.py --motor claude --modo cascada --nombre diario --prompts 'un diario enrollado' \
  --fondo "$datos/alfombra_vacia.jpg" --actual "$datos/alfombra_con_diario.jpg"
```

Esperado: Claude identifica el diario por encima del umbral, la consola muestra
`ALARMA: diario` y guarda la imagen marcada. El informe de la entrega registra
0,97 en ese caso. La confianza puede variar entre ejecuciones.

## Paso 2 — Descartar una sombra

```bash
datos=docs/pruebas/hu-01-deteccion-automatica-del-diario/datos
python hibrido/cli.py --motor claude --modo cascada --nombre diario --prompts 'un diario enrollado' \
  --fondo "$datos/alfombra_vacia.jpg" --actual "$datos/alfombra_con_sombra.jpg"
```

Esperado: `No hay diario`. El filtro de color descarta la sombra y el flujo
omite la consulta a Claude. El comando devuelve el código 1 para este
resultado sin alarma.

## Paso 3 — Generar y revisar el reporte de regresión

```bash
python harness/run_eval_hibrido.py
```

El banco sintético del filtro de color debe obtener **8/8** con el repositorio
limpio de pares adicionales. En `harness/reporte_hibrido.json`, revisá las
ocho entradas de `detalles` y sus campos `esperado`, `obtenido` y `resultado`.
El proceso devuelve un error si falla algún caso.

## Paso 4 — Revisar hallazgos y evidencia

- [Resultados de la versión con Claude](../qa-deteccion-hibrida/RESULTADOS.md).
  Incluyen los falsos positivos, falsos negativos y las limitaciones de la evaluación.
- [Informe histórico RF-01](RF-01-informe-QA.pdf) y [capturas del ensayo con OWLv2](imagenes/).
  Conservan la evidencia de las comparaciones anteriores con OWLv2 y YOLO-World.
