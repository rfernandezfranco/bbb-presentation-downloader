# Validación de la implementación inicial

Fecha: 2026-11-30. Entorno observado: Linux, Python 3.8.10, Node.js 22.23.2,
npm 10.9.8 y Google Chrome 151.0.7922.108. No se extrapolan estos resultados
a otros sistemas, navegadores o codecs.

## Pruebas automáticas

`python3 -m unittest discover -v`: **35 pruebas correctas**.

Cubren interpretación de enlaces, dependencias anidadas y derivadas,
subtítulos, XML UTF-8/16/32 y entidades rechazadas, integridad e inventario,
recursos ausentes, medios de pantalla compartida faltantes, recuperación de
transferencias, ETag cambiado, servidores que ignoran Range, 206 truncados sin
Content-Length, archivos ajenos al reanudar y bloqueo del destino. El servidor
se prueba con GET/HEAD, MIME, rangos, rutas inseguras y Host no permitido.

También se ejecutaron correctamente `python3 -m compileall -q
bbb_presentation_downloader tools tests`, `node --check tools/browser_smoke.mjs`
y la ayuda de la CLI.

## Reproductor

Se construyó el reproductor standalone fijado en `tools/player-lock.json`
mediante `tools/build_player.py`. El build incorpora assets locales y preserva
el checkout de origen. Una segunda construcción produjo los mismos nombres y
hashes de archivos JavaScript y CSS. Upstream produjo dos advertencias `no-redeclare` en
`src/utils/data/xml2json.js` y una advertencia por tamaño del bundle. No se
suprimieron ni se modificó código ajeno para ocultarlas.

## Grabaciones reales

Se descargaron las cinco muestras autorizadas de Scalelite y se verificó el
inventario de cada una. Dos declaran versiones 2.6.1 y 3.0.17; las tres restantes
mantienen versión desconocida. Las cinco pasaron la prueba básica de Chrome:

- Lanzador incluido en el paquete, ejecutado desde otro directorio.
- Carga del medio principal, reproducción/pausa y velocidad 1.5x.
- Saltos hacia adelante y atrás, incluyendo intervalos de pantalla compartida.
- Presentación, imágenes visibles y chat presentes.
- Sin excepciones JavaScript, recursos HTTP inesperadamente fallidos ni
  solicitudes externas observadas por la interceptación de red.

Esta ejecución inicial del smoke no registraba todavía todos los fallos CSP y
`Network.loadingFailed`. Esos controles se incorporaron posteriormente y se
ejercitaron con los fixtures descritos a continuación. No se declara por ello
una auditoría completa de las cinco grabaciones reales.

## Pizarras y pantalla compartida sintéticas

`tests/make_browser_fixtures.py` genera medios de 12 segundos usando FFmpeg
local, dos diapositivas, anotaciones temporales, chat, notas y subtítulos.
Produce variantes SVG, TLdraw v1 (metadatos 2.6.1) y TLdraw v2 (metadatos 4.0.0).

Las tres pasaron el smoke ampliado: anotación visible después de retroceder,
pantalla compartida decodificada y sincronizada a menos de 0.5 segundos del
medio principal, ausencia de solicitudes externas, fallos HTTP, fallos de
carga y errores CSP. Se inspeccionaron visualmente las capturas de ambas
variantes de TLdraw.

Las primeras ejecuciones SVG y TLdraw v1 tuvieron un timeout CDP durante
`Page.navigate`. Se repitió cada una una vez, sin cambios en sus datos, y ambas
pasaron. Se conservan los informes de ambos intentos en `.agent-work/`;
la causa de esos timeouts no está determinada.

El fixture TLdraw v2 también se empaquetó en ZIP y se extrajo en otro directorio:
la verificación de integridad pasó y el ZIP no contiene estados ni archivos
parciales de descarga. Su lanzador pasó el smoke ampliado después del traslado.

Para reproducir las pruebas, elegir directorios de salida/perfil nuevos:

```bash
python3 -m tests.make_browser_fixtures --output .agent-work/browser-fixtures --player-dir .agent-work/player
mkdir -p .agent-work/profiles .agent-work/browser-results
node tools/browser_smoke.mjs --archive .agent-work/browser-fixtures/svg --profile .agent-work/profiles/svg --output .agent-work/browser-results/svg.json --expected-selector '#presentation polyline'
node tools/browser_smoke.mjs --archive .agent-work/browser-fixtures/tldraw-v1 --profile .agent-work/profiles/v1 --output .agent-work/browser-results/v1.json --expected-text 'Offline annotation'
node tools/browser_smoke.mjs --archive .agent-work/browser-fixtures/tldraw-v2 --profile .agent-work/profiles/v2 --output .agent-work/browser-results/v2.json --expected-text 'Offline annotation'
```

El smoke requiere Node.js >=22 y Chrome ya disponibles; no instala herramientas
ni deshabilita el sandbox. Las capturas e informes contienen material de la
grabación y se guardan exclusivamente en los destinos locales indicados.

## Revisión y trabajo pendiente

Una revisión independiente de solo lectura identificó fallos de reanudación,
parsing XML e incorporación de archivos ajenos. Se corrigieron y se añadieron
regresiones; una segunda revisión no dejó bloqueantes pendientes en ese alcance.
El revisor también ejecutó siete regresiones dirigidas, todas correctas.

Faltan muestras reales con versión confirmada para BBB 2.3, 2.4, 2.5, 2.7 y 4.0;
comparación sistemática con el reproductor original; comprobación exhaustiva de
controles, búsqueda, zoom, notas, encuestas y subtítulos; y validación en otros
navegadores/sistemas. Una prueba de carga y sincronización no demuestra que
cada frame o cada función sean equivalentes al recurso original.
