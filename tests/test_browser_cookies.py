import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from acan_studio.core.browser_cookies import (
    browser_cookie_access_status,
    browser_cookie_candidates,
)


class BrowserCookieTests(unittest.TestCase):
    def test_chrome_candidates_cover_old_and_network_locations(self):
        candidates = browser_cookie_candidates("chrome", "/Users/test")

        self.assertIn(Path("/Users/test/Library/Application Support/Google/Chrome/Default/Cookies"), candidates)
        self.assertIn(Path("/Users/test/Library/Application Support/Google/Chrome/Default/Network/Cookies"), candidates)

    def test_readable_cookie_database_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            cookie_path = Path(directory) / "Library/Application Support/Google/Chrome/Default/Cookies"
            cookie_path.parent.mkdir(parents=True)
            cookie_path.write_bytes(b"SQLite format 3\x00")

            status, detected_path = browser_cookie_access_status("chrome", directory)

        self.assertEqual(status, "readable")
        self.assertEqual(detected_path, cookie_path)

    def test_permission_denied_is_not_reported_as_missing(self):
        candidate = Path("/protected/Chrome/Default/Cookies")
        with patch("acan_studio.core.browser_cookies.browser_cookie_candidates", return_value=[candidate]), \
             patch.object(Path, "is_file", return_value=True), \
             patch.object(Path, "open", side_effect=PermissionError("denied")):
            status, detected_path = browser_cookie_access_status("chrome")

        self.assertEqual(status, "permission_denied")
        self.assertEqual(detected_path, candidate)


if __name__ == "__main__":
    unittest.main()
