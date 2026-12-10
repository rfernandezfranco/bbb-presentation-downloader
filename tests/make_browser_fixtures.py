"""Generate small synthetic archives for browser tests; requires local FFmpeg."""

import argparse
import shutil
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from bbb_presentation_downloader.archive import download
from tests.support import FILES, MEETING, recording_server


def make(output, player):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as temporary:
        media = Path(temporary) / "demo.webm"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
            "color=c=darkblue:s=640x480:r=10:d=12", "-f", "lavfi", "-i",
            "anullsrc=r=48000:cl=mono", "-t", "12", "-c:v", "libvpx-vp9",
            "-b:v", "80k", "-c:a", "libopus", "-shortest", str(media),
        ], check=True)
        video = media.read_bytes()
    for variant, version in (("svg", None), ("tldraw-v1", "2.6.1"),
                             ("tldraw-v2", "4.0.0"), ("sanitized", None)):
        files = dict(FILES)
        files.pop("presentation/demo/slide-1.png")
        files.pop("presentation/demo/thumbnails/thumb-1.png")
        for index, color in ((1, "white"), (2, "lightblue")):
            slide = ('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="' + color + '"/><text x="30" y="50" font-size="24">Synthetic slide ' + str(index) + '</text></svg>').encode()
            files["presentation/demo/slide-" + str(index) + ".svg"] = slide
            files["presentation/demo/thumbnails/thumb-" + str(index) + ".svg"] = slide
        images = ''.join('<image id="image{0}" class="slide" in="{1}" width="640" height="480" xlink:href="presentation/demo/slide-{0}.svg"/>'.format(index, time) for index, time in ((1, 0), (2, 8)))
        annotation = '<g id="canvas1"><g timestamp="1" undo="3" shape="shape1" style="stroke:red;fill:none;stroke-width:4;"><polyline points="70 80 300 80 300 180" /></g></g>' if not version else ''
        files["shapes.svg"] = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">' + images + annotation + '</svg>').encode()
        files["video/webcams.webm"] = video
        files["deskshare/deskshare.webm"] = video
        files["deskshare.xml"] = b'<recording><event start_timestamp="4" stop_timestamp="7" /></recording>'
        files["captions.json"] = b'[{"locale":"es","localeName":"Espa\\u00f1ol"}]'
        files["caption_es.vtt"] = b'WEBVTT\n\n00:00.000 --> 00:10.000\nSynthetic captions\n'
        files["notes.html"] = b'<html><body>\n<p>Synthetic notes</p>\n</body></html>'
        files["presentation_text.json"] = b'{"demo":{"slide-1":"Synthetic first slide","slide-2":"Synthetic second slide"}}'
        if variant == "sanitized":
            files["notes.html"] = (
                b'<html><body>\n'
                b'<p>Synthetic safe note <strong>bold</strong></p>'
                b'<style>#presentation{display:none}</style>'
                b'<a href="javascript:window.__sh06_xss=1">bad link</a>'
                b'<a href="https://example.invalid/evil">safe external</a>'
                b'<img src="data:image/png;base64,iVBORw0KGgo=" onerror="window.__sh06_xss=1">'
                b'\n</body></html>'
            )
            files["caption_es.vtt"] = (
                b'WEBVTT\n\n00:00.000 --> 00:10.000\n'
                b'Synthetic captions <img src=x onerror="window.__sh06_xss=1">\n'
            )
            files["polls.json"] = json.dumps([{
                "id": "poll:1", "timestamp": 1, "type": "poll",
                "question": "Synthetic poll <img src=x onerror=\"window.__sh06_xss=1\">",
                "answers": [{"id": 0, "key": "Yes", "numVotes": 1},
                            {"id": 1, "key": "No", "numVotes": 0}],
                "responders": 1, "isQuiz": False, "showCorrectAnswer": False,
            }]).encode()
            files["slides_new.xml"] = (
                b'<popcorn><chattimeline in="1" name="Example" '
                b'message="&lt;img src=&quot;data:image/png;base64,iVBORw0KGgo=&quot; '
                b'onerror=&quot;window.__sh06_xss=1&quot;&gt;&lt;style&gt;#presentation{display:none}'
                b'&lt;/style&gt;Safe chat" /></popcorn>'
            )
        if version:
            files["panzooms.xml"] = b'<recording tldraw="true"><event timestamp="0"><viewBox>0 0 640 480</viewBox></event></recording>'
            files["cursor.xml"] = b'<recording tldraw="true"><event timestamp="0"><cursor>100 100</cursor></event></recording>'
            if variant == "tldraw-v1":
                shape = {"id": "annotation1", "type": "text", "name": "Text", "parentId": "page", "childIndex": 1,
                         "point": [200, 200], "rotation": 0, "text": "Offline annotation",
                         "style": {"color": "red", "dash": "draw", "size": "medium", "font": "script", "textAlign": "start", "isFilled": False, "scale": 1}}
            else:
                shape = {"id": "shape:annotation1", "type": "geo", "typeName": "shape", "x": 200, "y": 200,
                         "rotation": 0, "isLocked": False, "opacity": 1, "meta": {}, "parentId": "page:page", "index": "a1",
                         "props": {"w": 350, "h": 130, "geo": "rectangle", "color": "red", "labelColor": "black",
                                   "fill": "none", "dash": "draw", "size": "m", "font": "draw", "text": "Offline annotation",
                                   "align": "middle", "verticalAlign": "middle", "growY": 0, "url": ""}}
            files["tldraw.json"] = json.dumps({"bbb_version": version, "1": {"timestamp": 0, "shapes": [{"id": "annotation1", "timestamp": 1, "undo": 3, "shape_data": shape}]}, "2": {"timestamp": 8, "shapes": []}}).encode()
            files["layout.xml"] = b'<recording><event timestamp="0" show_screenshare="false"/><event timestamp="4" show_screenshare="true"/><event timestamp="7" show_screenshare="false"/></recording>'
        with recording_server(files) as (origin, _):
            manifest = download(origin + "/presentation/" + MEETING, output / variant, player, approved_origin=origin)
        if manifest["status"] != "complete":
            raise RuntimeError(str(manifest["issues"]))
        print(variant + ": synthetic archive complete", flush=True)

    def mutate(source_variant, target_name, changes):
        target = output / target_name
        shutil.copytree(output / source_variant, target)
        manifest_path = target / "manifest.json"
        manifest = json.loads(manifest_path.read_text())

        def rewrite(name, data):
            path = target / name
            path.write_bytes(data)
            entry = next(item for item in manifest["files"] if item["path"] == name)
            entry["size"] = len(data)
            entry["sha256"] = hashlib.sha256(data).hexdigest()

        changes(rewrite)
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        print(target_name + ": synthetic archive complete", flush=True)

    def unsafe_svg(rewrite):
        old = 'style="stroke:red;fill:none;stroke-width:4;"'
        shapes = (output / "svg/recording/shapes.svg").read_text()
        if shapes.count(old) != 1:
            raise RuntimeError("unsafe SVG fixture has no unique annotation style to mutate")
        shapes = shapes.replace(old, 'style="fill:url(https://example.invalid/fill);position:fixed;display:none;stroke:red;stroke-width:4;"')
        rewrite("recording/shapes.svg", shapes.encode())

    def unsafe_tldraw(rewrite):
        path = output / "tldraw-v2/recording/tldraw.json"
        data = json.loads(path.read_text())
        shapes = data["1"]["shapes"]
        shapes[0]["shape_data"]["props"]["url"] = "https://example.invalid/tldraw"
        shapes.append({
            "id": "unsafe-embed", "timestamp": 1, "undo": 3,
            "shape_data": {"id": "shape:unsafe-embed", "type": "embed", "typeName": "shape",
                           "props": {"url": "https://example.invalid/embed"}},
        })
        rewrite("recording/tldraw.json", json.dumps(data).encode())

    mutate("svg", "content-unsafe-svg", unsafe_svg)
    mutate("tldraw-v2", "content-unsafe-tldraw", unsafe_tldraw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--player-dir", type=Path, help="Optional custom standalone player; the included player is used by default.")
    arguments = parser.parse_args()
    make(arguments.output, arguments.player_dir)
