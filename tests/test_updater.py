import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from snapdesk import updater


def release(tag="v0.4.0", **over):
    asset = {"name": "Snapdesk-Setup-0.4.0.exe", "digest": "sha256:AB12",
             "browser_download_url": updater.DOWNLOAD_PREFIX + "v0.4.0/Snapdesk-Setup-0.4.0.exe", **over}
    return {"tag_name": tag, "assets": [asset]}


class PickTest(unittest.TestCase):
    def pick(self, rel, current="0.3.0"):
        return updater.pick_update(rel, current, ".exe")

    def test_versions_compare_as_numbers(self):
        self.assertTrue(updater.is_newer("v0.10.0", "0.9.0"))
        self.assertFalse(updater.is_newer("v0.3.0", "0.3"))
        self.assertFalse(updater.is_newer("v0.2.0", "0.3.0"))
        self.assertFalse(updater.is_newer("nightly", "0.3.0"))

    def test_picks_newer_release(self):
        up = self.pick(release())
        self.assertEqual((up.version, up.sha256), ("0.4.0", "ab12"))

    def test_ignores_same_version_and_untrusted_assets(self):
        self.assertIsNone(self.pick(release(), current="0.4.0"))
        self.assertIsNone(self.pick(release(browser_download_url="https://evil.example/x.exe")))
        self.assertIsNone(self.pick(release(digest=None)))
        self.assertIsNone(self.pick({"tag_name": "v0.4.0", "assets": []}))


class DownloadTest(unittest.TestCase):
    def run_download(self, sha):
        up = updater.Update("9.9.9", "https://x/y.exe", sha)
        with mock.patch.object(updater, "_open", return_value=io.BytesIO(b"conteudo")):
            return updater.download(up)

    def test_good_and_corrupted(self):
        path = self.run_download(hashlib.sha256(b"conteudo").hexdigest())
        self.assertEqual(path.read_bytes(), b"conteudo")
        path.unlink()
        path.parent.rmdir()
        with self.assertRaises(updater.UpdateError):
            self.run_download("00")


class StateTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.state = updater.UpdateState(Path(d.name) / "sub" / "update.json")

    def test_auto_defaults_on_and_is_remembered(self):
        self.assertTrue(self.state.auto)
        self.state.auto = False
        self.assertFalse(self.state.auto)

    def test_failed_version_is_not_retried_right_away(self):
        self.assertTrue(self.state.should_try("0.4.0"))
        self.state.record_attempt("0.4.0")
        self.assertFalse(self.state.should_try("0.4.0"))
        self.assertTrue(self.state.should_try("0.4.1"))
        with mock.patch.object(updater, "RETRY_AFTER", 0):
            self.assertTrue(self.state.should_try("0.4.0"))

    def test_result_is_reported_once(self):
        self.state.record_attempt("0.4.0")
        self.assertEqual(self.state.take_result("0.3.0"), ("0.4.0", False))
        self.assertIsNone(self.state.take_result("0.3.0"))
        self.state.record_attempt("0.4.0")
        self.assertEqual(self.state.take_result("0.4.0"), ("0.4.0", True))

    def test_notice_once_per_version(self):
        self.assertTrue(self.state.first_notice("0.4.0"))
        self.assertFalse(self.state.first_notice("0.4.0"))


if __name__ == "__main__":
    unittest.main()
