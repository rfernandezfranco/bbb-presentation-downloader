import json
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parent.parent
POLICY = ROOT / "tools/player-overrides/src/utils/content-policy.js"


def evaluate():
    source = POLICY.read_text()
    source = source.replace("export function", "function").replace("export const", "const")
    script = source + r'''
const accepted = [
  'metadata.xml', 'shapes.svg', 'presentation_text.json', 'video/webcams.webm',
  'audio/audio.webm', 'deskshare/deskshare.mp4', 'caption_es.vtt',
  'presentation/deskshare.png', 'presentation/a/slide-1.svg',
  'presentation/a/thumbnails/thumb-1.png', 'thumbnails/thumb-1.svg',
  'polls.json', 'captions.json', 'caption_' + 'a'.repeat(64) + '.vtt',
];
const rejected = [
  'https://example.invalid/x', '//example.invalid/x', '/metadata.xml', '\\evil',
  'presentation/../metadata.xml', 'presentation/%2e%2e/x', 'data:text/html,x',
  'blob:https://example.invalid/x', 'presentation/x.png?x=1', 'presentation/x.png#x',
  'presentation/x.exe', 'caption_../../x.vtt', '', null, 3,
  'video/webcams.webm.html', 'video/evil.html', 'caption_../x.vtt',
  'caption_' + 'a'.repeat(65) + '.vtt', 'polls.json?x', 'polls.json/..',
];
const style = safeStyle('stroke:red;fill:none;stroke-width:4;fill:url(https://x);position:fixed;__proto__:x');
const shape = safeTldrawShape({
  id: 'shape:a', type: 'geo', props: { text: 'ok', url: 'https://bad' },
  meta: { url: 'https://bad' }, assetId: 'bad',
});
const embed = safeTldrawShape({ id: 'shape:b', type: 'embed', props: { url: 'https://bad' } });
console.log(JSON.stringify({
  accepted: accepted.map(safeRecordingPath),
  rejected: rejected.map(safeRecordingPath),
  style, shape, embed,
}));
'''
    result = subprocess.run(["node", "-e", script], cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


class ContentPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = evaluate()

    def test_accepts_contract_paths_and_rejects_unsafe_paths(self):
        self.assertTrue(all(self.result["accepted"]))
        self.assertFalse(any(self.result["rejected"]))

    def test_allows_safe_styles_and_strips_tldraw_urls(self):
        self.assertEqual(self.result["style"],
                         {"stroke": "red", "fill": "none", "stroke-width": "4"})
        self.assertEqual(self.result["shape"]["props"], {"text": "ok"})
        self.assertNotIn("meta", self.result["shape"])
        self.assertNotIn("assetId", self.result["shape"])
        self.assertIsNone(self.result["embed"])
