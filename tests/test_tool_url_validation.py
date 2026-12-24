import sys
import types
import unittest

# The ZIP contains changed files only. Supply harmless import stubs when this
# test is run from the patch folder by itself; the real project provides this
# module when the patch is extracted into the repository.
try:
    import skills.windows_basic  # noqa: F401
except ModuleNotFoundError:
    stub = types.ModuleType("skills.windows_basic")
    stub._is_windows = lambda: False
    stub._spawn = lambda *args, **kwargs: None
    stub.media_action = lambda *args, **kwargs: ""
    stub.open_target = lambda *args, **kwargs: ""
    stub.search_web = lambda *args, **kwargs: ""
    stub.speak_system_stats = lambda *args, **kwargs: ""
    stub.user_folder = lambda name: None
    sys.modules["skills.windows_basic"] = stub

from skills.tools import _validated_web_url


class WebsiteValidationTests(unittest.TestCase):
    def test_adds_https_when_scheme_is_missing(self):
        self.assertEqual(_validated_web_url("example.com"), "https://example.com/")

    def test_allows_http_and_https(self):
        self.assertEqual(_validated_web_url("http://localhost:8080/status"), "http://localhost:8080/status")

    def test_rejects_non_web_schemes(self):
        self.assertIsNone(_validated_web_url("javascript:alert(1)"))
        self.assertIsNone(_validated_web_url("file:///C:/Windows/win.ini"))

    def test_rejects_credentials_and_malformed_addresses(self):
        self.assertIsNone(_validated_web_url("https://user:pass@example.com"))
        self.assertIsNone(_validated_web_url("https://example.com:bad"))
        self.assertIsNone(_validated_web_url("https://exa mple.com"))


if __name__ == "__main__":
    unittest.main()
