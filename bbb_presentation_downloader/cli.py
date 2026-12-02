import argparse
import json
import sys

from .archive import download, pack, verify, load_manifest
from .importer import import_recording
from .errors import ArchiveError
from .limits import STANDARD, EXTENDED
from .server import play


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        from .app import run_app
        run_app()
        return 0
    parser = argparse.ArgumentParser(description="Respaldo y reproducción local de grabaciones BigBlueButton.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("download", help="Descargar una grabación publicada.")
    fetch.add_argument("url")
    fetch.add_argument("--output", help="Carpeta de destino; por defecto se guarda en Descargas/BBB Recordings.")
    fetch.add_argument("--player-dir", help="Reproductor personalizado (opción avanzada); se incluye uno por defecto.")
    fetch.add_argument("--resume", action="store_true")
    fetch.add_argument("--data-only", action="store_true",
                       help="Create an experimental data-only schema-2 recording for this application; no player or launchers are included.")
    fetch.add_argument('--extended-limits', action='store_true', help='Use bounded larger limits for this operation only (128 GiB, 50,000 resources, 48 hours).')
    fetch.add_argument('--approve-origin', help='Authorize this exact HTTP or internal origin for this download only, e.g. http://bbb.internal:8080')
    importer = commands.add_parser("import", help="Import an experimental data-only recording ZIP or extracted folder.")
    importer.add_argument("path")
    importer.add_argument("--library-dir")
    for command in ("verify", "info", "play", "pack"):
        sub = commands.add_parser(command)
        sub.add_argument("directory")
        if command == "play":
            sub.add_argument("--port", type=int, default=0)
            sub.add_argument("--no-browser", action="store_true")
        if command == "pack":
            sub.add_argument("--output", required=True)
            sub.add_argument('--extended-limits', action='store_true', help='Use bounded larger limits for this export only.')
    args = parser.parse_args(argv)
    try:
        if args.command == "download":
            result = download(args.url, output=args.output, player_dir=args.player_dir, resume=args.resume,
                              progress=lambda name: print("Descargando " + name, file=sys.stderr), approved_origin=args.approve_origin,
                              limits=EXTENDED if args.extended_limits else STANDARD,
                              data_only=args.data_only)
            print(json.dumps({"schema_version": result.get("schema_version", 1), **{key: result[key] for key in ("status", "server_version", "compatibility", "issues")}}, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "complete" else 2
        if args.command == "import":
            identifier = import_recording(args.path, args.library_dir)
            print("Imported recording: " + identifier)
            return 0
        if args.command == "verify":
            errors = verify(args.directory)
            for error in errors:
                print(error, file=sys.stderr)
            if not errors:
                print("Integridad correcta. La integridad no acredita compatibilidad funcional.")
            return 1 if errors else 0
        if args.command == "info":
            manifest = load_manifest(args.directory)
            print(json.dumps({key: value for key, value in manifest.items() if key != "files"}, ensure_ascii=False, indent=2))
        elif args.command == "play":
            if not 0 <= args.port <= 65535:
                raise ArchiveError("El puerto debe estar entre 0 y 65535.")
            play(args.directory, port=args.port, browser=not args.no_browser)
        elif args.command == "pack":
            pack(args.directory, args.output, limits=EXTENDED if args.extended_limits else STANDARD)
            print("Respaldo empaquetado.")
        return 0
    except ArchiveError as error:
        print("Error: " + str(error), file=sys.stderr)
        return 1
    except OSError:
        print("Error de acceso a archivos o al servidor local; revisar permisos y disponibilidad.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Operación interrumpida; se preservaron los archivos descargados.", file=sys.stderr)
        return 130
