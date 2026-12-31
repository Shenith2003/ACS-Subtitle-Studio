import os
import unittest
import uuid
from unittest.mock import patch

import update_credentials as credentials


class UpdateCredentialTests(unittest.TestCase):
    def test_invalid_secrets_do_not_reach_storage_or_error_messages(self):
        with patch.object(credentials, "_wincred") as wincred:
            for value in ("", "fake value", "fake\nvalue", "fake\0value", "x" * 1281):
                with self.assertRaises(ValueError) as error:
                    credentials.save_token(value)
                self.assertNotIn("fake", str(error.exception))
            wincred.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Requires Windows Credential Manager")
    def test_isolated_windows_entry_round_trip_and_disconnect(self):
        # Never open the user's real entry. Only use a per-test target with dummy values.
        with patch.object(credentials, "_TARGET", "ACS-Test/" + uuid.uuid4().hex):
            try:
                self.assertEqual(credentials.read_token(), "")
                credentials.save_token("dummy-first")
            except OSError as error:
                if error.winerror == 1312:
                    self.skipTest("This Windows logon session has no credential store.")
                raise
            try:
                self.assertEqual(credentials.read_token(), "dummy-first")
                credentials.save_token("dummy-replacement")
                self.assertEqual(credentials.read_token(), "dummy-replacement")
            finally:
                credentials.delete_token()
            self.assertEqual(credentials.read_token(), "")
            credentials.delete_token()
