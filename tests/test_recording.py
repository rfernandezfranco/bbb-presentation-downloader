import json
import unittest

from bbb_presentation_downloader.recording import (RecordingSource, dependencies, parse_document,
                                                   path_identity, recording_data_name, safe_relative)
from bbb_presentation_downloader.errors import ArchiveError
from tests.support import MEETING


class RecordingTests(unittest.TestCase):
    def test_url_variants_preserve_installation_prefix(self):
        for suffix in (
            "/playback/presentation/2.3/" + MEETING,
            "/playback/presentation/2.3/playback.html?meetingId=" + MEETING,
            "/presentation/" + MEETING,
        ):
            source = RecordingSource.parse("https://bbb.example.org/bbb" + suffix)
            self.assertEqual(source.base_url, "https://bbb.example.org/bbb/presentation/" + MEETING + "/")
            self.assertEqual(source.recording_id, MEETING)

    def test_url_does_not_identify_server_version(self):
        source = RecordingSource.parse("https://bbb.example.org/playback/presentation/2.3/" + MEETING)
        self.assertIsNone(source.server_version)

    def test_unsafe_sources_are_rejected(self):
        for url in (
            "file:///presentation/" + MEETING,
            "https://user:password@bbb.example.org/presentation/" + MEETING,
            "https://bbb.example.org/playback/presentation/2.3/playback.html?meetingId=../../escape",
            "https://bbb.example.org/presentation/%2e%2e",
            "https://bbb.example.org/presentation/" + MEETING + "?meetingId=other&meetingId=ambiguous",
        ):
            with self.subTest(url=url), self.assertRaises(ArchiveError):
                RecordingSource.parse(url)

    def test_discovers_slides_and_derived_thumbnails(self):
        body = b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><image xlink:href="presentation/demo/slide-1.png" /></svg>'
        local, external = dependencies("shapes.svg", body)
        self.assertIn("presentation/demo/slide-1.png", local)
        self.assertIn("presentation/demo/thumbnails/thumb-1.png", local)
        self.assertEqual(external, [])

    def test_svg_nested_references_resolve_from_the_document(self):
        body = b'<svg xmlns="http://www.w3.org/2000/svg"><image href="../images/photo.png" /></svg>'
        local, _ = dependencies("presentation/demo/svgs/slide1.svg", body)
        self.assertIn("presentation/demo/images/photo.png", local)

    def test_caption_tracks_and_external_videos_are_discovered(self):
        local, _ = dependencies("captions.json", b'[{"locale":"es","url":"captions/es.vtt"}]')
        self.assertEqual(local, {"captions/es.vtt", "caption_es.vtt"})
        local, external = dependencies("external_videos.json", b'[{"external_video_url":"https://video.example.org/watch?v=example&token=secret"}]')
        self.assertEqual(local, set())
        self.assertEqual(external, ["external_videos.json: recurso externo"])

    def test_paths_share_a_canonical_identity_and_reject_bidi(self):
        self.assertEqual(path_identity("presentation/caf\u00e9.png"),
                         path_identity("presentation/cafe\u0301.png"))
        self.assertEqual(path_identity("Presentation/A.PNG"), path_identity("presentation/a.png"))
        for name in ("presentation/\u202eevil.png", "presentation/\u2066x.png",
                     "presentation/\x7f.png", "presentation/\x9f.png"):
            with self.subTest(name=name), self.assertRaises(ArchiveError):
                safe_relative(name)
        for name in ("presentation/caf\u00e9.png", "presentation/cafe\u0301.png",
                     "presentation/emoji-\U0001f600.png"):
            self.assertEqual(safe_relative(name), name)

    def test_deterministic_path_and_document_fuzz(self):
        import random
        seed = 0x08C
        rng = random.Random(seed)
        valid = ["presentation/caf\u00e9.png", "presentation/cafe\u0301.png",
                 "presentation/emoji-\U0001f600.png", "presentation/a/b c.png"]
        for name in valid:
            self.assertEqual(safe_relative(name), name)
        pairs = [("presentation/caf\u00e9.png", "presentation/cafe\u0301.png"),
                 ("Presentation/A.PNG", "presentation/a.png"),
                 ("Stra\u00dfe", "STRASSE")]
        for left, right in pairs:
            self.assertEqual(path_identity(left), path_identity(right))
            self.assertEqual(path_identity(left), path_identity(path_identity(left)))
        invalid = ["/absolute", "//double", "a/../b", "a/./b", "a\\b",
                   "a\x85b", "a\u202eb", "a.b ", "CON", "%2e%2e/x"]
        for name in invalid:
            with self.subTest(seed=seed, name=name), self.assertRaises(ArchiveError):
                safe_relative(name)
        for index in range(100):
            name = "presentation/" + "".join(rng.choice("ab/.-_\u00e9e\u0301\\\x85\u202e") for _ in range(10))
            with self.subTest(seed=seed, case=index):
                try:
                    safe_relative(name)
                except ArchiveError:
                    pass
                else:
                    accepted = safe_relative(name)
                    self.assertEqual(accepted, name)
                    self.assertNotIn("..", accepted.split("/"))
                    self.assertNotIn("\\", accepted)
        documents = {
            "metadata.xml": b'<recording><meeting id="x"/></recording>',
            "shapes.svg": b'<svg xmlns="http://www.w3.org/2000/svg"/>',
            "captions.json": b'[]',
            "polls.json": b'[]',
            "caption_es.vtt": b'WEBVTT\n\n00:00.000 --> 00:10.000\nHello\n',
        }
        for name, body in documents.items():
            for index in range(5):
                mutated = body[:max(0, len(body) - index - 1)]
                try:
                    parse_document(name, mutated)
                except ArchiveError:
                    pass
        for name, body in (("metadata.xml", b'<html/>'),
                           ("captions.json", b'[{"locale":"../x"}]'),
                           ("polls.json", b'[{"timestamp":NaN}]'),
                           ("shapes.svg", b'<!DOCTYPE svg [<!ENTITY x "boom">]><svg>&x;</svg>')):
            with self.subTest(seed=seed, name=name), self.assertRaises(ArchiveError):
                parse_document(name, body)

    def test_rejects_traversal_and_xml_entities(self):
        for ref in ("../../escape", "%2e%2e/escape", "%252e%252e/escape", "..\\escape", "/etc/passwd"):
            with self.subTest(ref=ref), self.assertRaises(ArchiveError):
                dependencies("shapes.svg", ('<svg><image href="' + ref + '"/></svg>').encode())
        with self.assertRaises(ArchiveError):
            parse_document("shapes.svg", b'<!DOCTYPE svg [<!ENTITY x "boom">]><svg>&x;</svg>')
        for encoding in ("utf-16", "utf-32"):
            body = ('<?xml version="1.0" encoding="' + encoding + '"?><!DOCTYPE svg [<!ENTITY x "boom">]><svg>&x;</svg>').encode(encoding)
            with self.subTest(encoding=encoding), self.assertRaises(ArchiveError):
                parse_document("shapes.svg", body)

    def test_html_disguised_as_recording_is_rejected(self):
        with self.assertRaises(ArchiveError):
            parse_document("metadata.xml", b"<html><body>Sign in</body></html>")

    def test_legacy_svg_public_declaration_is_accepted_without_entities(self):
        declaration = '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd"'
        for encoding in ("utf-8", "utf-16"):
            prefix = '<?xml version="1.0" encoding="' + encoding + '"?>'
            result = parse_document("shapes.svg", (prefix + declaration + '><svg/>').encode(encoding))
            self.assertEqual(result.tag, "svg")
            with self.assertRaises(ArchiveError):
                parse_document("shapes.svg", (prefix + declaration + ' [<!ENTITY x "boom">]><svg>&x;</svg>').encode(encoding))

    def test_caption_poll_and_media_fixtures_reject_unsafe_references(self):
        for locale in ("../es", "es/../x", "%2e%2e", "a" * 65, 3):
            with self.subTest(locale=locale), self.assertRaises(ArchiveError):
                dependencies("captions.json", json.dumps([{"locale": locale}]).encode())
        local, external = dependencies(
            "captions.json",
            b'[{"locale":"es","url":"https://video.example.org/x.vtt?token=secret"}]')
        self.assertEqual(local, {"caption_es.vtt"})
        self.assertEqual(external, ["captions.json: recurso externo"])
        local, external = dependencies(
            "polls.json", b'[{"answers":[{"url":"presentation/demo/slide-1.png"}]}]')
        self.assertEqual(local, {"presentation/demo/slide-1.png"})
        self.assertEqual(external, [])
        local, external = dependencies(
            "polls.json", b'[{"answers":[{"url":"https://bad.example/x?token=secret"}]}]')
        self.assertEqual(local, set())
        self.assertEqual(external, ["polls.json: recurso externo"])
        with self.assertRaises(ArchiveError):
            dependencies("polls.json", b'{}')
        with self.assertRaises(ArchiveError):
            parse_document("caption_es.vtt", b"not a caption track")
        self.assertEqual(parse_document("caption_es.vtt", b"WEBVTT\n\n<script>x</script>\n"),
                         "WEBVTT\n\n<script>x</script>\n")
        for name in ("video/webcams.webm", "audio/audio.webm", "deskshare/deskshare.mp4",
                     "caption_es.vtt", "polls.json"):
            self.assertTrue(recording_data_name(name))
        for name in ("video/evil.exe", "caption_../x.vtt"):
            self.assertFalse(recording_data_name(name))

    def test_caption_and_poll_json_schemas_are_bounded(self):
        parse_document("captions.json", b'[]')
        parse_document("captions.json", b'[{"locale":"es-UY","localeName":"Espa\u00f1ol"}]')
        parse_document("polls.json", b'[]')
        parse_document("polls.json", b'[{"question":"Q","answers":[]}]')
        for body in (b'{}', b'[null]', b'[{"locale":"../x"}]', b'[{"locale":"es"},{"locale":"ES"}]',
                     b'[{"locale":"es","localeName":3}]'):
            with self.subTest(body=body), self.assertRaises(ArchiveError):
                parse_document("captions.json", body)
        for body in (b'{}', b'[null]', b'[{"answers":{}}]', b'[{"answers":[null]}]',
                     b'[{"answers":[{"numVotes":-1}]}]', b'[{"isQuiz":1}]',
                     b'[{"timestamp":NaN}]', b'[{"timestamp":1e309}]',
                     b'[{"responders":1e9999}]'):
            with self.subTest(body=body), self.assertRaises(ArchiveError):
                parse_document("polls.json", body)

    def test_json_depth_cardinality_and_string_bounds(self):
        deep = b'[{"locale":"es","x":' + b'[' * 34 + b'0' + b']' * 34 + b'}]'
        with self.assertRaises(ArchiveError):
            parse_document("captions.json", deep)
        with self.assertRaises(ArchiveError):
            parse_document("captions.json", json.dumps(
                [{"locale": "es"}] * 257).encode())
        with self.assertRaises(ArchiveError):
            parse_document("polls.json", json.dumps(
                [{"answers": [{}] * 257}]).encode())
        with self.assertRaises(ArchiveError):
            parse_document("polls.json", json.dumps(
                [{"question": "x" * 8193}]).encode())

    def test_full_caption_and_poll_fixtures_are_accepted(self):
        captions = json.dumps([
            {"locale": "es", "localeName": "Espa\u00f1ol", "url": "captions/es.vtt"},
            {"locale": "es-UY", "localeName": "Espa\u00f1ol (UY)"},
        ]).encode()
        parse_document("captions.json", captions)
        polls = json.dumps([{
            "id": "poll:1", "timestamp": 1, "type": "poll", "question": "Synthetic poll",
            "answers": [{"id": 0, "key": "Yes", "numVotes": 1},
                        {"id": 1, "key": "No", "numVotes": 0}],
            "responders": 1, "isQuiz": False, "showCorrectAnswer": False,
        }]).encode()
        parse_document("polls.json", polls)
        dependencies("captions.json", captions)
        dependencies("polls.json", polls)

    def test_caption_filenames_are_derived_without_urls(self):
        local, _ = dependencies("captions.json", b'[{"locale":"es-UY","localeName":"Espa\\u00f1ol"}]')
        self.assertEqual(local, {"caption_es-UY.vtt"})


if __name__ == "__main__":
    unittest.main()
