# BBB Presentation Downloader

Herramienta en desarrollo para respaldar grabaciones publicadas de BigBlueButton
y reproducirlas localmente con el reproductor oficial incluido en cada respaldo.
Basada en el enfoque de descarga de [bbb-dl](https://github.com/C0D3D3V/bbb-dl)
y en [bbb-playback](https://github.com/bigbluebutton/bbb-playback).

**Objetivo de compatibilidad: BBB 2.3 a 4.0 inclusive. Todavía no se acredita
paridad funcional para todo ese rango.** Consultar la
[matriz de compatibilidad](docs/compatibility.md) y la
[arquitectura](docs/architecture.md).

## Estado y requisitos

- CLI con descarga, reanudación HTTP con validadores, inventario SHA-256,
  verificación, empaquetado ZIP y reproducción por HTTP local.
- Descubrimiento de diapositivas, miniaturas, referencias anidadas, chat,
  subtítulos, pizarra SVG/TLdraw y disposición del reproductor.
- Python 3.8 o posterior, sin paquetes externos para ejecutar la CLI o un respaldo.
- Para construir el reproductor: Git, Node.js >=22 y npm, según el manifiesto
  upstream fijado. La construcción y descarga inicial requieren Internet.
- El destinatario de un respaldo necesita Python y un navegador con soporte para
  sus codecs. Los ejecutables sin Python y una interfaz gráfica están pendientes.
- Acceso público a los recursos de la grabación. Todavía no se implementó
  importación de sesiones autenticadas de Moodle/Greenlight.

## Preparar el reproductor

Ejecutar desde la raíz del repositorio. Estos comandos clonan fuentes públicas
y construyen localmente; no publican ni despliegan nada. `.agent-work/` es local
y efímero; los directorios de trabajo y salida del build deben estar libres.

```bash
mkdir -p .agent-work/upstream
git clone --branch v5.5.0 --depth 1 https://github.com/bigbluebutton/bbb-playback.git .agent-work/upstream/bbb-playback
python3 tools/build_player.py --source .agent-work/upstream/bbb-playback --work-dir .agent-work/player-build --output .agent-work/player
```

El script verifica el commit y el lockfile upstream, descarga assets con
integridad SHA-512 fijada y reemplaza las fuentes remotas de TLdraw por archivos
locales. Incluye las fuentes modificadas del reproductor y avisos de terceros.
No modifica el checkout suministrado. Para repetir el build, elegir nuevos
directorios de trabajo/salida o retirar únicamente los artefactos propios.

## Descargar y reproducir

El siguiente enlace es ficticio: sustituirlo por el enlace autorizado de una
grabación. Se admiten enlaces con ID en la ruta o `playback.html?meetingId=...`.

```bash
python3 -m bbb_presentation_downloader download 'https://bbb.example.org/playback/presentation/2.3/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-1600000000000' --output recordings/clase --player-dir .agent-work/player
python3 -m bbb_presentation_downloader verify recordings/clase
python3 -m bbb_presentation_downloader info recordings/clase
python3 -m bbb_presentation_downloader play recordings/clase
python3 -m bbb_presentation_downloader pack recordings/clase --output recordings/clase.zip
```

Si se interrumpe la descarga, repetir el mismo comando con `--resume`. Se
reutilizan archivos verificados; las transferencias parciales solo continúan
con un ETag fuerte y una respuesta de rango coherente. El programa no adopta
directorios existentes que no pertenezcan a la misma descarga.

Para reproducir una copia distribuida, descomprimir el ZIP y ejecutar:

```bash
python3 play.py
```

`play.py` incluye el código de ejecución necesario y no necesita este repositorio,
Node.js ni una instalación del descargador. Se abre un servidor en
`127.0.0.1` y un navegador. Se puede usar `--no-browser` y `--port 8765`.
Detenerlo con Ctrl+C. No abrir `index.html` directamente mediante `file://`.

## Integridad, autonomía y límites

`manifest.json` separa tres conceptos:

- `status=complete`: se descargaron los recursos necesarios descubiertos y se
  incluyó el reproductor. No certifica paridad funcional.
- `compatibility=unverified`: ninguna fecha ni ruta del reproductor acredita la
  versión del servidor ni la compatibilidad de una grabación.
- `offline_audit=unverified`: la auditoría real en navegador es independiente de
  la comprobación de hashes. El servidor local bloquea conexiones externas.

Los recursos opcionales que responden 404/410 se registran como ausentes.
Un 401/403, una respuesta inválida, una dependencia faltante o un video externo
impiden declarar la descarga completa. Los enlaces externos y referencias
absolutas/codificadas todavía no se localizan automáticamente. El programa
conserva el material descargado y el informe para diagnóstico.

La verificación comprueba bytes e inventario; no demuestra autenticidad del
origen. El material puede contener chat, nombres y enlaces privados. El respaldo
conserva los archivos originales: revisar su contenido antes de distribuirlo.
El manifiesto y los mensajes de error no incluyen URLs privadas de origen.

## Desarrollo

```bash
python3 -m unittest discover -v
python3 -m compileall -q bbb_presentation_downloader tools
python3 -m bbb_presentation_downloader --help
```

Los tests usan datos sintéticos y HTTP sobre loopback. Las grabaciones reales,
perfiles de navegador, fuentes descargadas y notas de trabajo permanecen en
`.agent-work/`, excluido mediante `.git/info/exclude`; no se versionan.

Ver [procedencia y licencias](docs/upstream.md). El código propio usa MIT;
el reproductor y sus dependencias mantienen sus licencias originales.

Los comandos y resultados de pruebas, incluidas las limitaciones conocidas,
se detallan en [validación](docs/validation.md).
