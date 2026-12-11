"""Recording formats observed in bbb-dl and bbb-playback (see docs/upstream.md)."""

from dataclasses import dataclass
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import posixpath
import re
import unicodedata
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit
import xml.etree.ElementTree as ET
from xml.parsers import expat

from .errors import ArchiveError, LimitExceeded


DOCUMENTS = (
    "metadata.xml", "shapes.svg", "cursor.xml", "panzooms.xml",
    "captions.json", "deskshare.xml", "slides_new.xml", "notes.html",
    "polls.json", "external_videos.json", "presentation_text.json",
    "tldraw.json", "layout.xml", "events.xml",
)
MEDIA = ("video/webcams.mp4", "video/webcams.webm", "audio/audio.webm",
         "deskshare/deskshare.mp4", "deskshare/deskshare.webm")
DATA_PREFIXES = ("presentation/", "video/", "audio/", "deskshare/", "captions/")
DATA_SUFFIXES = {".xml", ".svg", ".json", ".html", ".htm", ".css", ".vtt", ".png",
                 ".jpg", ".jpeg", ".gif", ".webp", ".webm", ".mp4", ".mp3", ".woff",
                 ".woff2", ".ttf", ".otf", ".txt"}
MAX_DOCUMENT_BYTES = 16 * 1024 * 1024


def recording_data_name(name):
    if Path(name).name.lower() in ("index.html", "index.htm"):
        return False
    if name in DOCUMENTS or name in MEDIA:
        return True
    if re.fullmatch(r"caption_[a-zA-Z0-9_-]{1,64}\.vtt", name) is not None:
        return True
    return name.startswith(DATA_PREFIXES) and Path(name).suffix.lower() in DATA_SUFFIXES


def _check_xml(body):
    """Allow the legacy SVG declaration without loading DTDs or entities."""
    parser = expat.ParserCreate()

    def doctype(name, system, public, internal):
        if (internal or name != "svg" or public != "-//W3C//DTD SVG 1.1//EN"
                or system not in ("http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd",
                                  "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11-basic.dtd")):
            raise ArchiveError("Declaración XML no admitida; no se permiten entidades ni DTD internos.")

    def entity(*args):
        raise ArchiveError("No se permiten entidades XML.")

    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = entity
    parser.ExternalEntityRefHandler = entity
    parser.Parse(body, True)


@dataclass(frozen=True)
class RecordingSource:
    base_url: str
    recording_id: str
    server_version: object = None

    @classmethod
    def parse(cls, url):
        try:
            if not isinstance(url, str) or any(ord(char) <= 32 or ord(char) == 127 for char in url):
                raise ValueError()
            parsed = urlsplit(url)
            valid = (parsed.scheme in ("http", "https") and parsed.hostname
                     and not parsed.username and not parsed.password)
            parsed.port  # Validate malformed ports before opening the URL.
            query = parse_qs(parsed.query)
            if len(query.get("meetingId", [])) > 1:
                valid = False
            match = re.fullmatch(
                r"(?P<prefix>.*?)/(?:playback/presentation/[0-9.]+/(?P<play>[^/]+)|presentation/(?P<direct>[^/]+))/?",
                parsed.path,
            )
            if not valid or not match:
                raise ValueError()
            rid = match.group("play") or match.group("direct")
            if rid == "playback.html":
                rid = query.get("meetingId", [""])[0]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", rid) or rid in (".", ".."):
                raise ValueError()
            prefix = match.group("prefix")
            if any(x in unquote(prefix).split("/") for x in (".", "..")) or "\\" in prefix:
                raise ValueError()
            base = urlunsplit((parsed.scheme, parsed.netloc,
                               prefix + "/presentation/" + rid + "/", "", ""))
            return cls(base, rid)
        except (ValueError, TypeError):
            raise ArchiveError("Se requiere un enlace HTTP(S) válido de una grabación BBB; no incluir usuario y contraseña en la URL.") from None


_BIDI_CONTROLS = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def path_identity(path):
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", path).casefold())


def safe_relative(path):
    """Reject aliases, encoded separators and platform-specific traversal."""
    if not isinstance(path, str) or not path or path.startswith("/"):
        raise ArchiveError("Ruta de recurso no válida.")
    decoded = path
    for _ in range(4):
        new = unquote(decoded)
        if new == decoded:
            break
        decoded = new
    if decoded != path or any(
            ord(c) < 32 or 0x7f <= ord(c) <= 0x9f or 0xd800 <= ord(c) <= 0xdfff
            or c in _BIDI_CONTROLS or c in '\\:<>"|?*' for c in path):
        raise ArchiveError("Ruta de recurso codificada o insegura.")
    parts = path.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL"} | {"COM" + str(i) for i in range(1, 10)} | {"LPT" + str(i) for i in range(1, 10)}
    if any(p in ("", ".", "..") or p.endswith((" ", ".")) or p.split(".")[0].upper() in reserved for p in parts):
        raise ArchiveError("Ruta de recurso insegura.")
    return path


_JSON_CONSTANT = object()


def _reject_json_constant(value):
    raise ValueError("JSON constants are not allowed.")


def _bounded_json(value, depth=0, state=None):
    if state is None:
        state = {"nodes": 0}
    state["nodes"] += 1
    if state["nodes"] > 50000 or depth > 32:
        raise ArchiveError("La estructura JSON es demasiado compleja.")
    if isinstance(value, str):
        if len(value.encode("utf-8")) > 8192:
            raise ArchiveError("Un valor JSON es demasiado largo.")
    elif isinstance(value, list):
        for item in value:
            _bounded_json(item, depth + 1, state)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str) or len(key.encode("utf-8")) > 256:
                raise ArchiveError("Una clave JSON no es válida.")
            _bounded_json(item, depth + 1, state)


def _validate_caption_document(value):
    if not isinstance(value, list) or len(value) > 256:
        raise ArchiveError("La lista de subtítulos no es válida.")
    locales = set()
    for track in value:
        if not isinstance(track, dict):
            raise ArchiveError("Una pista de subtítulos no es válida.")
        locale = track.get("locale")
        if not isinstance(locale, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", locale):
            raise ArchiveError("Idioma de subtítulos inválido.")
        folded = locale.casefold()
        if folded in locales:
            raise ArchiveError("Hay pistas de subtítulos duplicadas.")
        locales.add(folded)
        for key in ("localeName", "url"):
            if key in track and not isinstance(track[key], str):
                raise ArchiveError("Una pista de subtítulos no es válida.")


def _validate_poll_document(value):
    if not isinstance(value, list) or len(value) > 5000:
        raise ArchiveError("La lista de encuestas no es válida.")
    for poll in value:
        if not isinstance(poll, dict):
            raise ArchiveError("Una encuesta no es válida.")
        answers = poll.get("answers")
        if answers is not None:
            if not isinstance(answers, list) or len(answers) > 256:
                raise ArchiveError("Las respuestas de una encuesta no son válidas.")
            for answer in answers:
                if not isinstance(answer, dict):
                    raise ArchiveError("Una respuesta de encuesta no es válida.")
                if "key" in answer and not isinstance(answer["key"], str):
                    raise ArchiveError("Una respuesta de encuesta no es válida.")
                if "numVotes" in answer:
                    votes = answer["numVotes"]
                    if isinstance(votes, bool) or not isinstance(votes, int) or votes < 0:
                        raise ArchiveError("Los votos de una encuesta no son válidos.")
        for key in ("id", "type", "question"):
            if key in poll and not isinstance(poll[key], str):
                raise ArchiveError("Una encuesta no es válida.")
        for key in ("timestamp", "responders"):
            if key in poll:
                number = poll[key]
                if (isinstance(number, bool) or not isinstance(number, (int, float))
                        or not math.isfinite(number) or number < 0):
                    raise ArchiveError("Un valor numérico de encuesta no es válido.")
        for key in ("isQuiz", "showCorrectAnswer"):
            if key in poll and not isinstance(poll[key], bool):
                raise ArchiveError("Una encuesta no es válida.")


def parse_document(name, body):
    if len(body) > MAX_DOCUMENT_BYTES:
        raise ArchiveError("Documento demasiado grande.")
    suffix = name.rsplit(".", 1)[-1].lower()
    try:
        if suffix in ("svg", "xml"):
            _check_xml(body)
            root = ET.fromstring(body)
            expected = {"shapes.svg": "svg", "metadata.xml": "recording", "slides_new.xml": "popcorn"}.get(name)
            tag = root.tag.rsplit("}", 1)[-1]
            if tag.lower() == "html" or (expected and tag != expected):
                raise ArchiveError("El servidor devolvió un documento diferente al esperado.")
            return root
        if suffix == "json":
            result = json.loads(body, parse_constant=_reject_json_constant)
            expected = dict if name in ("tldraw.json", "presentation_text.json") else list
            if name in DOCUMENTS and not isinstance(result, expected):
                raise ArchiveError("Estructura JSON de grabación no reconocida.")
            if name in ("captions.json", "polls.json"):
                _bounded_json(result)
                if name == "captions.json":
                    _validate_caption_document(result)
                else:
                    _validate_poll_document(result)
            return result
        text = body.decode("utf-8-sig")
        if suffix == "vtt" and not text.startswith("WEBVTT"):
            raise ArchiveError("Pista de subtítulos no válida.")
        return text
    except (ET.ParseError, expat.ExpatError, ValueError, UnicodeError, RecursionError):
        raise ArchiveError("No se pudo interpretar el documento de grabación.") from None


def _json_references(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("src", "url", "href", "external_video_url") and isinstance(item, str):
                yield item
            else:
                yield from _json_references(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_references(item)


class _References(list):
    def __init__(self, maximum, control):
        super().__init__()
        self.maximum, self.control = maximum, control

    def append(self, value):
        if self.control:
            self.control.check()
        if len(self) >= self.maximum:
            raise LimitExceeded('references')
        super().append(value)

    def extend(self, values):
        for value in values:
            self.append(value)


def _css_references(text):
    return (match[1] for match in re.finditer(r'url\([\s\'"]*([^\s\'"\)]+)', text))


class _HTMLReferences(HTMLParser):
    def __init__(self, references):
        super().__init__()
        self.references = references

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value and (key in ("src", "poster") or (tag == "link" and key == "href")):
                self.references.append(value)
            if key == "style" and value:
                self.references.extend(_css_references(value))


def dependencies(name, body, max_references=5000, control=None):
    parsed = parse_document(name, body)
    refs = _References(max_references, control)
    if isinstance(parsed, ET.Element):
        for element in parsed.iter():
            if control:
                control.check()
            for key, value in element.attrib.items():
                if key.rsplit("}", 1)[-1] in ("href", "src"):
                    refs.append(value)
                refs.extend(_css_references(value))
            if element.tag.rsplit("}", 1)[-1] == "style" and element.text:
                refs.extend(_css_references(element.text))
    elif isinstance(parsed, (dict, list)):
        refs.extend(_json_references(parsed))
        if name == "captions.json":
            for track in parsed:
                locale = track.get("locale") if isinstance(track, dict) else None
                if not isinstance(locale, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", locale):
                    raise ArchiveError("Idioma de subtítulos inválido.")
                refs.append("caption_" + locale + ".vtt")
    elif name.endswith((".html", ".css")):
        if name.endswith(".html"):
            parser = _HTMLReferences(refs)
            parser.feed(parsed)
        refs.extend(_css_references(parsed))

    local, external = set(), []
    for ref in refs:
        if not ref or ref.startswith(("#", "data:")):
            continue
        url = urlsplit(ref)
        if url.scheme or url.netloc or url.query:
            # Keep private URLs out of logs and the public manifest.
            external.append(name + ": recurso externo")
            continue
        if url.path.startswith("/"):
            raise ArchiveError("La grabación contiene una referencia absoluta no portable.")
        if unquote(url.path) != url.path or "\\" in url.path:
            raise ArchiveError("La grabación contiene una ruta codificada o insegura.")
        path = posixpath.normpath(posixpath.join(posixpath.dirname(name), url.path))
        local.add(safe_relative(path))
        # bbb-playback derives these thumbnail paths rather than listing them.
        if name == "shapes.svg" and "slide-" in path and "deskshare" not in path:
            local.add(safe_relative(path.replace("slide-", "thumbnails/thumb-")))
    return local, sorted(set(external))
