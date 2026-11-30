# Compatibilidad

El rango BBB 2.3–4.0 inclusive es un requisito, no una garantía ya validada.
No se deduce la versión del servidor de `/playback/presentation/2.3/`, del año
de una grabación ni del servidor que ahora la aloja. Scalelite puede almacenar
grabaciones generadas por servidores y versiones diferentes.

| Versión de origen | Evidencia real disponible | Estado |
| --- | --- | --- |
| 2.3 | Sin versión confirmada | Pendiente |
| 2.4 | Sin versión confirmada | Pendiente |
| 2.5 | Sin versión confirmada | Pendiente |
| 2.6 | Una muestra declara `bbb_version=2.6.1` | Descarga, integridad y prueba básica offline en Chrome correctas; sin dibujos en esta muestra |
| 2.7 | Sin versión confirmada | Pendiente |
| 3.0 | Una muestra declara `bbb_version=3.0.17` | Descarga, integridad y prueba básica offline en Chrome correctas; sin dibujos en esta muestra |
| 4.0 | Fixture sintético con anotación TLdraw v2 y metadatos 4.0.0 | Prueba sintética offline correcta; sin muestra real |
| Desconocida | Tres muestras reales con pizarra anterior y sin `tldraw.json` | Descarga, integridad y prueba básica offline en Chrome correctas; no se les asigna una versión |

Las cinco muestras autorizadas están almacenadas en Scalelite y cubren fechas
de 2022 en adelante. Se mantienen fuera de Git; esta tabla registra solo la
evidencia técnica, sin datos personales ni enlaces a las reuniones.

## Variantes que debe cubrir la validación

- Pizarra SVG anterior a TLdraw, TLdraw v1 y TLdraw v2.
- Diapositivas PNG y SVG, miniaturas y fuentes de anotaciones.
- Disposición con `layout.xml` y grabaciones anteriores sin ese archivo.
- Cámara/audio principal, audio alternativo y pantalla compartida MP4/WebM.
- Chat, búsqueda de texto, notas, subtítulos y encuestas cuando estén presentes.
- Recursos opcionales ausentes frente a recursos requeridos inaccesibles.
- Enlaces antiguos, enlaces actuales, prefijos de instalación y grabaciones
  antiguas migradas a infraestructura más nueva.

Los tests sintéticos prueban contratos de archivos, descarga y HTTP local.
No acreditan por sí solos la reproducción de medios ni paridad funcional.

Ver [resultados y alcance de validación](validation.md) para los comandos,
resultados y límites de las pruebas realizadas.
