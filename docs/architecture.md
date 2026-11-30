# Arquitectura y contrato del producto

## Objetivo

Preservar la experiencia de reproducción de una grabación publicada de BBB en
un respaldo portable, independiente del servidor original y de Scalelite.
El alcance obligatorio incluye grabaciones generadas con BBB 2.3, 2.4, 2.5,
2.6, 2.7, 3.0 y 4.0. Las funciones requeridas son las disponibles en el recurso
original: audio, cámaras, pantalla compartida, diapositivas, pizarra, cursor,
zoom, chat, notas, subtítulos, encuestas y controles de reproducción.

La herramienta no reconstruye datos que no estén publicados ni proporciona
funciones de una reunión en vivo. Un MP4 puede ser una exportación futura;
el respaldo interactivo conserva los recursos separados.

## Flujo

1. `recording.py` interpreta la URL, conserva prefijos de instalación y determina
   el endpoint de publicación. La versión del servidor puede ser desconocida.
2. `transfer.py` descarga a archivos parciales, valida rangos/ETag y finaliza
   mediante renombrado. Verifica TLS y no permite redirecciones HTTPS a HTTP.
3. `recording.py` interpreta documentos limitados en tamaño y descubre las
   referencias necesarias. Las referencias externas se informan sin sus URLs.
4. `archive.py` controla dependencias, detecta medios faltantes, incluye una
   compilación standalone y genera el manifiesto.
5. `server.py` sirve únicamente el inventario de la grabación sobre loopback,
   con HEAD, rangos, MIME y una política que impide conexiones remotas.
6. `cli.py` ofrece descarga, información, verificación, reproducción y ZIP.

## Formato del respaldo (esquema 1)

```text
respaldo/
  manifest.json
  LICENSE
  play.py
  runtime/bbb_presentation_downloader/*.py
  recording/
    metadata.xml, shapes.svg, ...
    presentation/, video/, deskshare/, ...
    index.html, static/, offline-assets/
    player.json
    licenses/, sources/
```

Los recursos descargados se conservan sin modificación. Se impiden colisiones
con el reproductor. `sources/` contiene la aplicación modificada y su lockfile;
`licenses/` conserva avisos de terceros. El runtime permite trasladar el respaldo
a otro equipo con Python sin instalar el proyecto.

Durante la descarga se usan `.transfer/` y `.download-state.json`, fuera del
árbol servido. Estos archivos de trabajo no entran en el ZIP.

El manifiesto registra esquema, ID, fecha de descarga, versión respaldada por
metadatos cuando exista, reproductor exacto, archivos/tamaños/hashes,
capacidades, recursos ausentes y problemas. Su integridad no es una firma de
autenticidad. La verificación funcional y el inventario son estados separados.

## Decisiones y límites actuales

- Biblioteca estándar de Python para el núcleo; no se exige FFmpeg para
  descargar o reproducir medios originales.
- Reproductor oficial fijado por commit y lockfile, no JavaScript descargado de
  una instancia BBB. La compilación incorpora assets locales de ambas pizarras.
- Detección por capacidades. Presencia de archivos no demuestra que contengan
  eventos; las capacidades del manifiesto describen recursos detectados.
- No se realizan transformaciones para ocultar incompatibilidades. Si una sola
  compilación no cubre la matriz real, se agregarán perfiles documentados.
- Autenticación federada, normalización de URLs absolutas y videos externos,
  descarga por lotes, GUI y ejecutables nativos son trabajo pendiente.
- La matriz de formatos y navegadores debe verificarse con saltos temporales
  hacia adelante/atrás, cambios de velocidad y alternancia entre presentación
  y pantalla compartida, incluyendo anotaciones de distintas generaciones.

## Criterios de aceptación para compatibilidad completa

- Evidencia con muestras autorizadas y versión conocida para cada rama requerida.
- Conservación de todas las funciones disponibles en cada muestra original.
- Reproducción con las solicitudes externas bloqueadas, sin errores de recursos
  necesarios, y comparación de estado visual/temporal con el original.
- Traslado del paquete a otra ubicación y ejecución sin el repositorio original.
- Fallos, medios incompatibles y respaldos parciales identificados claramente.
- Revisión independiente y validación de empaquetado/licencias antes de distribuir
  una versión del producto como compatible con todo el rango.
