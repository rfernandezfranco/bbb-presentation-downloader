"""Streaming HTTP downloads with strong-validator resumption and atomic files."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request

from .errors import ArchiveError
from .network import NetworkPolicy
from .limits import Budget, CHUNK
from .recording import MAX_DOCUMENT_BYTES, safe_relative
from .storage import (fsync_directory, fsync_file, mkdir_private, open_private,
                      open_regular)


def file_hash(path, control=None):
    digest = hashlib.sha256()
    stream, _ = open_regular(path)
    with stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            if control:
                control.check()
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


def write_json(path, value, control=None):
    path = Path(path)
    body = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
    if len(body) > 32 * 1024 ** 2:
        from .errors import LimitExceeded
        raise LimitExceeded('metadata')
    if control:
        control.check()
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            if control:
                control.write(stream, body, temporary, count=False)
            else:
                stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
        fsync_directory(path.parent)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


class Transfer:
    def __init__(self, source, destination, work, retries=3, timeout=30, network_policy=None, approved_origin=None, budget=None):
        self.source = source
        self.destination = Path(destination)
        self.work = Path(work)
        self.retries = retries
        self.timeout = timeout
        self.policy = network_policy or NetworkPolicy.prepare(source.base_url, approved_origin)
        self.policy.check_url(source.base_url)
        self.budget = budget
        self.opener = self.policy.opener(budget) if budget else None

    def get(self, name):
        if self.budget is None:
            with Budget() as budget:
                budget.seed(self.destination)
                budget.seed(self.work)
                return self._get(name, budget)
        return self._get(name, self.budget)

    def _get(self, name, budget):
        budget.check()
        target = confined(self.destination, name)
        key = hashlib.sha256(name.encode()).hexdigest()
        part = confined(self.work, key + ".part")
        state_path = confined(self.work, key + ".json")
        state = {}
        if state_path.is_file():
            try:
                with state_path.open('rb') as stream:
                    body = stream.read(128 * 1024 + 1)
                state = json.loads(body) if len(body) <= 128 * 1024 else {}
            except (ValueError, UnicodeError, RecursionError):
                state = {}
        if (not isinstance(state, dict) or not isinstance(state.get("etag", ""), str)
                or (state.get("total") is not None and (not isinstance(state["total"], int) or state["total"] < 0))):
            state = {}
        is_document = name.lower().endswith((".xml", ".svg", ".json", ".html", ".css", ".vtt"))
        limit = (MAX_DOCUMENT_BYTES if is_document else budget.limits.max_media_bytes
                 if name.lower().endswith(('.mp4', '.webm')) else budget.limits.max_asset_bytes)
        if target.is_file() and target.stat().st_size > limit:
            budget.fail('document' if is_document else 'resourceSize')
        if (target.is_file() and state.get("sha256") and target.stat().st_size == state.get("size")
                and file_hash(target, budget) == state["sha256"]):
            return target
        for attempt in range(self.retries):
            budget.check()
            offset = part.stat().st_size if part.is_file() else 0
            etag = state.get("etag", "")
            can_resume = bool(offset and etag.startswith('"') and etag.endswith('"')
                              and state.get('total') is not None and offset < state['total'])
            headers = {"User-Agent": "bbb-presentation-downloader", "Accept-Encoding": "identity"}
            if can_resume:
                headers.update({"Range": "bytes=%d-" % offset, "If-Range": etag})
            try:
                url = self.source.base_url + quote(name, safe="/")
                parsed = urlsplit(url)
                request = Request(self.policy.origin + parsed.path + ('?' + parsed.query if parsed.query else ''), headers=headers)
                opener = self.opener or self.policy.opener(budget)
                with budget.network_scope(), opener.open(request, timeout=self.timeout) as response:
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
                    if remaining is not None and remaining < 0:
                        raise ArchiveError('Invalid resource length.')
                    if remaining is not None and offset + remaining > limit:
                        budget.fail('document' if is_document else 'resourceSize')
                    if remaining is not None:
                        budget.expect(remaining)
                    state = {"name": name, "etag": response.headers.get("ETag", ""),
                             "total": offset + remaining if remaining is not None else None}
                    write_json(state_path, state, budget)
                    read = 0
                    with open_private(part, "ab" if offset else "wb") as stream:
                        while True:
                            budget.check()
                            block = response.read1(CHUNK)
                            if not block:
                                break
                            read += len(block)
                            if offset + read > limit:
                                budget.fail('document' if is_document else 'resourceSize')
                            budget.write(stream, block, part)
                    if remaining is not None and read != remaining:
                        raise OSError("incomplete transfer")
                if part.stat().st_size == 0:
                    raise ArchiveError("El servidor devolvió un recurso vacío.")
                mkdir_private(target.parent)
                budget.check()
                fsync_file(part)
                state.update(size=part.stat().st_size, sha256=file_hash(part, budget))
                write_json(state_path, state, budget)
                part.replace(target)
                fsync_directory(target.parent)
                return target
            except HTTPError as error:
                error.close()
                budget.check()
                if error.code in (404, 410):
                    return None
                if error.code == 416:
                    # A stale partial is never silently accepted as complete.
                    state = {}
                    part.unlink(missing_ok=True)
                elif error.code not in (408, 429, 500, 502, 503, 504):
                    raise ArchiveError("HTTP %d al descargar el recurso." % error.code) from None
            except (URLError, OSError, http.client.HTTPException, ValueError):
                budget.check()
            if attempt + 1 < self.retries:
                budget.check()
                time.sleep(0.25 * (attempt + 1))
        raise ArchiveError("No se pudo completar la transferencia tras los reintentos.")
