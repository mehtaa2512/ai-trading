import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading.config.credentials import load_paper_keys


class CredentialTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_literal_values_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text('APCA_API_KEY_ID="fake"\nAPCA_API_SECRET_KEY=abc=$x\nOTHER=ignored\n')
            load_paper_keys(path)
            self.assertEqual(dict(os.environ), {
                "APCA_API_KEY_ID": "fake", "APCA_API_SECRET_KEY": "abc=$x"})
            path.write_text("APCA_API_KEY_ID=changed\nAPCA_API_SECRET_KEY=changed\n")
            load_paper_keys(path)
            self.assertEqual(os.environ["APCA_API_KEY_ID"], "fake")

    @patch.dict(os.environ, {}, clear=True)
    def test_incomplete_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".env"
            path.write_text("APCA_API_KEY_ID=fake\nAPCA_API_SECRET_KEY=\n")
            with self.assertRaises(SystemExit):
                load_paper_keys(path)
            self.assertNotIn("APCA_API_KEY_ID", os.environ)
