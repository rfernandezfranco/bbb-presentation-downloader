import unittest

from bbb_presentation_downloader.recording import RecordingSource, dependencies, parse_document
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

    def test_caption_filenames_are_derived_without_urls(self):
        local, _ = dependencies("captions.json", b'[{"locale":"es-UY","localeName":"Espa\\u00f1ol"}]')
        self.assertEqual(local, {"caption_es-UY.vtt"})


if __name__ == "__main__":
    unittest.main()
