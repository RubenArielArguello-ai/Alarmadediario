# Resultados de las pruebas — Alarma de Diario

QA: Juan · Pruebas corridas el 04/12/2026 sobre la rama `feature/n8n-blink` (PR #12),
con `main` integrado. El informe completo, con la instalación, la cámara IP, n8n y los
hallazgos, está en [`informe_QA_2026-12-04.pdf`](informe_QA_2026-12-04.pdf).

## Validación física de la entrega

| Objeto | Detección |
|---|---|
| Lápiz | Positiva |
| Pila AA | Positiva |
| Moto de juguete | Positiva |

El equipo usó estos tres objetos para la validación física. El caso de la pila AA
se validó después de corregir el filtro que descartaba la detección. Los ensayos
con diarios se hicieron con imágenes sintéticas o semisintéticas. Las métricas
de abajo corresponden a la evaluación del 04/12.

## 1. Los números

**Motor:** Claude (`claude-opus-5-5`, esfuerzo `low`, umbral de confianza 0.60), en modo
cascada. Primero el validador de color compara contra la zona vacía. Solo si ve un cambio,
se le pregunta a Claude por ese recorte. Si el color no ve nada, no hay consulta y no hay costo.

| Conjunto | Imágenes evaluadas | Aciertos | Falsos positivos | Falsos negativos |
|---|---|---|---|---|
| Fotos de la cámara con Claude (`hibrido/cli.py`) | 4 | 4 | 0 | 0 |
| Harness sintético, solo color (`run_eval_hibrido.py`) | 8 | 8 | 0 | 0 |
| Harness sintético con Claude (`--con-modelo`) | 8 | 7 | 0 | 1 |
| Instalación real: foto de la Blink, Claude real (30/11) | 2 | 2 | 0 | 0 |
| **Total** | **22** | **21 (95 %)** | **0** | **1** |

El único falso negativo es un "diario" dibujado por código (un rectángulo con rayas). Ver el punto 4.

**Tiempo por imagen:**

- **Con consulta a Claude:** 1,9 a 2,4 s por imagen, medido en 6 consultas. Cuesta unos US$ 0,005 por consulta.
- **Sin consulta:** cuando el color no ve un cambio no se llama a Claude, así que no suma ese tiempo ni cuesta nada.
- **Con la cámara Blink:** cada foto tarda de 11 a 13 s en llegar desde la nube de Blink. Se pide una foto cada 30 s.
  Entre que aparece el diario y llega el aviso pasan entre ~15 s y ~45 s.

**Comparación con el motor anterior:** el mismo diario dio confianza **0.97** con Claude y
0.41 con OWLv2 (informe del 20/10/2026).

## 2. Casos de prueba: resultado esperado contra obtenido

Fotos de prueba: `docs/pruebas/hu-01-deteccion-automatica-del-diario/datos/` del PR #7
(`alfombra_vacia.jpg` como fondo de referencia).

| ID | Caso | Objeto buscado | Esperado | Obtenido | Resultado |
|---|---|---|---|---|---|
| D1 | Diario sobre la alfombra (foto semi-sintética, ver punto 4) | diario | Alarma | Alarma. Claude: presente, conf 0.97, «Diario enrollado con una banda elástica sobre una alfombra azul tejida» | ✅ VP |
| D2 | Sombra sobre la alfombra | diario | Sin alarma | Sin alarma. El color no ve nada nuevo; no se consulta a Claude | ✅ VN |
| D3 | Alfombra vacía | diario | Sin alarma | Sin alarma, score 0.000, sin consulta | ✅ VN |
| D4 | Hay un objeto nuevo pero no es el buscado (hay un diario) | lápiz | Sin alarma | Sin alarma. Claude: no presente, conf 0.03, «no se ve ningún lápiz» | ✅ VN |
| H1 | Harness: diario sintético | diario | Alarma | Sin alarma (conf 0.20: «parece una rejilla de ventilación») | ❌ FN |
| H2–H8 | Harness: sombra, objeto rojo, escena con ruido, lápiz, birome, sombra de mano, hoja vacía | — | Según el caso | Igual a lo esperado | ✅ 7/7 |
| R1 | Blink, zona marcada sobre una pila | pila | Presente | Presente, conf 0.85 | ✅ VP |
| R2 | Blink, misma foto, zona marcada en un lugar vacío | pila | No presente | No presente, conf 0.05 («la pila está fuera del rectángulo») | ✅ VN |

## 2b. Cámara IP: probada y descartada

Se probó el módulo de cámara IP (`camara_stream.py`, PR #14) el 04/12, sin cámara física:
un servidor local transmitía un video MJPEG que simulaba la cámara. **No forma parte de la
versión final:** el equipo decidió usar solo la webcam para la app local y la Blink para la
VM publicada (11/12/2026). El módulo se sacó del repositorio en el PR #17. Sigue en el
historial de git.

| ID | Prueba | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| IP1 | Reconoce el tipo de origen | Webcam, SRT o RTSP | `"0"` → webcam; `192.168.0.50:9000` → `srt://…`; `rtsp://` queda igual | ✅ OK |
| IP2 | Se conecta a un stream y entrega cuadros | Cuadro en pocos segundos | Primer cuadro en 0,2 s (640×360); 598 cuadros sin errores | ✅ OK |
| IP3 | Los cuadros entran al validador de color | Escena vacía sin cambio; objeto con cambio | 57 cuadros: 1 sin cambio y 56 con el objeto detectado | ✅ OK |
| IP4 | Cámara inexistente | No se cae; reintenta | Devuelve error y el hilo sigue reintentando | ✅ OK |
| IP5 | Webcam local fuera de Windows | Abre la webcam | Usa `CAP_DSHOW`, que solo existe en Windows: no abre en Mac ni en la VM Linux | ❌ Falla |
| IP6 | Integración con el servidor de la alarma | Elegir la cámara IP en el panel | `server.py` no usa el módulo | ❌ Falla |

Las dos fallas quedan sin corregir porque el módulo se descartó.

## 3. Evidencia

El [informe de QA del 04/12](informe_QA_2026-12-04.pdf) reúne la evidencia de esa evaluación.

## 4. Limitaciones

- **Sin prueba con un diario real:** el equipo decidió no hacerla. La detección se validó con
  objetos reales en la Blink (pila, lápiz y moto), que dispararon la alarma correctamente.
- **Caso D1:** la imagen es semisintética. La foto corresponde a una alfombra real con la imagen de un diario añadida. En el PDF del 04/12 figura como «diario real».
- **Objetos parecidos a un diario:** no se probaron revistas, sobres, folletos ni bolsas
  claras. Claude distinguió el diario de un lápiz (D4) y no confundió un rectángulo rayado con
  un diario (H1). Pero ese rigor también tiene un costo: un diario muy doblado, mojado o
  tapado podría no reconocerse.
- **Luz:**
    - Las sombras no disparan la alarma (D2), porque el validador de color separa sombra de objeto.
    - No se probaron de noche ni con la imagen infrarroja de la Blink.
    - Si cambia más del 60 % de la zona (luz o cámara movida), no se consulta a Claude: la zona se recalibra.
- **Ángulo:** la cámara tiene que estar fija y apuntando siempre a la misma zona. Si se
  mueve, hay que volver a marcar la zona y dejar que se recalibre.
- **Muestra chica:** 4 fotos de cámara, 8 casos sintéticos y 2 fotos de la Blink.
- **Respuestas no idénticas:** Claude puede variar algunos centésimos de confianza entre una
  corrida y otra.
