from contextlib import redirect_stdout
import io
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import unquote, urlsplit

from bbb_presentation_downloader.app import run_app


class BootstrapTests(unittest.TestCase):
    def test_browser_and_stdout_receive_no_secret_and_private_handoff_is_removed(self):
        server = MagicMock()
        server.__enter__.return_value = server
        server.server_port = 12345
        server.state.token = 'S' * 43
        paths = []
        def launch(uri):
            self.assertNotIn(server.state.token, uri)
            self.assertEqual(urlsplit(uri).scheme, 'file')
            path = Path(unquote(urlsplit(uri).path))
            paths.append(path)
            body = path.read_text()
            self.assertIn('#access=' + server.state.token, body)
            self.assertIn('http-equiv="refresh"', body)
            import os
            if os.name == 'posix':
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        output = io.StringIO()
        with patch('bbb_presentation_downloader.app.create_app_server', return_value=server), \
                patch('bbb_presentation_downloader.app.webbrowser.open', side_effect=launch), redirect_stdout(output):
            run_app()
        self.assertNotIn(server.state.token, output.getvalue())
        self.assertTrue(paths)
        self.assertTrue(all(not path.exists() for path in paths))
