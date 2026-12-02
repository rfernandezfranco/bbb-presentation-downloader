from contextlib import redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bbb_presentation_downloader.cli import main
from tests.support import MEETING


class CliTests(unittest.TestCase):
    def test_no_arguments_launches_the_browser_app(self):
        with patch("bbb_presentation_downloader.app.run_app") as run_app:
            self.assertEqual(main([]), 0)
        run_app.assert_called_once()

    def test_download_requires_only_a_url(self):
        result = {"status": "complete", "server_version": None, "compatibility": "unverified", "issues": []}
        with patch("bbb_presentation_downloader.cli.download", return_value=result) as fetch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["download", "https://bbb.example.org/presentation/" + MEETING]), 0)
        self.assertIsNone(fetch.call_args.kwargs["player_dir"])
        self.assertIsNone(fetch.call_args.kwargs["output"])

    def test_existing_advanced_download_options_remain_available(self):
        result = {"status": "complete", "server_version": None, "compatibility": "unverified", "issues": []}
        with patch("bbb_presentation_downloader.cli.download", return_value=result) as fetch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["download", "https://bbb.example.org/presentation/" + MEETING,
                                  "--output", "chosen", "--player-dir", "custom-player", "--resume"]), 0)
        self.assertEqual(fetch.call_args.kwargs["output"], "chosen")
        self.assertEqual(fetch.call_args.kwargs["player_dir"], "custom-player")
        self.assertTrue(fetch.call_args.kwargs["resume"])

    def test_import_command_forwards_the_library(self):
        with patch('bbb_presentation_downloader.cli.import_recording', return_value='a' * 16) as importer, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(['import', 'source.zip', '--library-dir', 'lib']), 0)
        importer.assert_called_once_with('source.zip', 'lib')
        self.assertIn('a' * 16, output.getvalue())

    def test_data_only_is_opt_in_and_forwarded(self):
        result = {'schema_version': 2, 'status': 'complete', 'server_version': None,
                  'compatibility': 'unverified', 'issues': []}
        with patch('bbb_presentation_downloader.cli.download', return_value=result) as fetch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(['download', 'https://bbb.example.org/presentation/' + MEETING, '--data-only']), 0)
        self.assertTrue(fetch.call_args.kwargs['data_only'])
        with patch('bbb_presentation_downloader.cli.download', return_value={**result, 'schema_version': 1}) as fetch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(['download', 'https://bbb.example.org/presentation/' + MEETING]), 0)
        self.assertFalse(fetch.call_args.kwargs['data_only'])

    def test_network_approval_is_an_explicit_origin_not_a_global_disable_switch(self):
        result = {'status': 'complete', 'server_version': None, 'compatibility': 'unverified', 'issues': []}
        with patch('bbb_presentation_downloader.cli.download', return_value=result) as fetch, redirect_stdout(io.StringIO()):
            self.assertEqual(main(['download', 'http://bbb.internal:8080/presentation/' + MEETING,
                                   '--approve-origin', 'http://bbb.internal:8080']), 0)
        self.assertEqual(fetch.call_args.kwargs['approved_origin'], 'http://bbb.internal:8080')


if __name__ == "__main__":
    unittest.main()
