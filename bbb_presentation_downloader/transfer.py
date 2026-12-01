"""Streaming HTTP downloads with strong-validator resumption and atomic files."""

import hashlib
import http.client
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .errors import ArchiveError
from .recording import MAX_DOCUMENT_BYTES, safe_relative
from .storage import mkdir_private, open_private, write_private


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def confined(root, relative):
    safe_relative(relative)
    root = Path(root).resolve()
    path = root / relative
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise ArchiveError("No se permiten enlaces simbólicos en el respaldo.")
    try:
        path.resolve().relative_to(root)
    except ValueError:
        raise ArchiveError("La ruta sale del respaldo.") from None
    return path


def write_json(path, value):
    temporary = path.with_name(path.name + ".tmp")
    if temporary.is_symlink():
        raise ArchiveError("Archivo temporal inseguro.")
    write_private(temporary, json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (target.scheme not in ("http", "https") or target.username or target.password
                or (urlsplit(req.full_url).scheme == "https" and target.scheme != "https")):
            raise ArchiveError("Redirección insegura del servidor.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Transfer:
    def __init__(self, source, destination, work, retries=3, timeout=30):
        self.source = source
        self.destination = Path(destination)
        self.work = Path(work)
        self.retries = retries
        self.timeout = timeout
        self.opener = build_opener(_Redirects())

    def get(self, name):
        target = confined(self.destination, name)
        key = hashlib.sha256(name.encode()).hexdigest()
        part = confined(self.work, key + ".part")
        state_path = confined(self.work, key + ".json")
        state = {}
        if state_path.is_file():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeError):
                state = {}
        if (not isinstance(state, dict) or not isinstance(state.get("etag", ""), str)
                or (state.get("total") is not None and (not isinstance(state["total"], int) or state["total"] < 0))):
            state = {}
        if (target.is_file() and state.get("sha256") and target.stat().st_size == state.get("size")
                and file_hash(target) == state["sha256"]):
            return target
        is_document = name.lower().endswith((".xml", ".svg", ".json", ".html", ".css", ".vtt"))
        limit = MAX_DOCUMENT_BYTES if is_document else 64 * 1024 ** 3
        for attempt in range(self.retries):
            offset = part.stat().st_size if part.is_file() else 0
            etag = state.get("etag", "")
            can_resume = bool(offset and etag.startswith('"') and etag.endswith('"'))
            headers = {"User-Agent": "bbb-presentation-downloader", "Accept-Encoding": "identity"}
            if can_resume:
                headers.update({"Range": "bytes=%d-" % offset, "If-Range": etag})
            try:
                request = Request(self.source.base_url + quote(name, safe="/"), headers=headers)
                with self.opener.open(request, timeout=self.timeout) as response:
                    if response.headers.get("Content-Encoding", "identity") != "identity":
                        raise ArchiveError("Codificación HTTP no soportada.")
                    remaining = response.headers.get("Content-Length")
                    remaining = int(remaining) if remaining is not None else None
                    if response.status == 206:
                        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                        if (not can_resume or not match or int(match[1]) != offset
                                or int(match[2]) != int(match[3]) - 1
                                or int(match[3]) != state.get("total")
                                or (response.headers.get("ETag") not in (None, etag))
                                or (remaining is not None and remaining != int(match[3]) - offset)):
                            raise ArchiveError("Respuesta de reanudación incoherente.")
                        # Content-Range is authoritative even without Content-Length.
                        remaining = int(match[3]) - offset
                    elif response.status == 200:
                        offset = 0
                    else:
                        raise ArchiveError("Respuesta HTTP inesperada.")
                    if remaining is not None and (remaining < 0 or offset + remaining > limit):
                        raise ArchiveError("Recurso demasiado grande.")
                    state = {"name": name, "etag": response.headers.get("ETag", ""),
                             "total": offset + remaining if remaining is not None else None}
                    write_json(state_path, state)
                    read = 0
                    with open_private(part, "ab" if offset else "wb") as stream:
                        while True:
                            block = response.read(1024 * 1024)
                            if not block:
                                break
                            read += len(block)
                            if offset + read > limit:
                                raise ArchiveError("Recurso demasiado grande.")
                            stream.write(block)
                    if remaining is not None and read != remaining:
                        raise OSError("incomplete transfer")
                if part.stat().st_size == 0:
                    raise ArchiveError("El servidor devolvió un recurso vacío.")
                mkdir_private(target.parent)
                state.update(size=part.stat().st_size, sha256=file_hash(part))
                write_json(state_path, state)
                part.replace(target)
                return target
            except HTTPError as error:
                if error.code in (404, 410):
                    return None
                if error.code == 416:
                    # A stale partial is never silently accepted as complete.
                    state = {}
                    part.unlink(missing_ok=True)
                elif error.code not in (408, 429, 500, 502, 503, 504):
                    raise ArchiveError("HTTP %d al descargar el recurso." % error.code) from None
            except (URLError, OSError, http.client.HTTPException, ValueError):
                pass
            if attempt + 1 < self.retries:
                time.sleep(0.25 * (attempt + 1))
        raise ArchiveError("No se pudo completar la transferencia tras los reintentos.")
