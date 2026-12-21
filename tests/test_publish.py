from contextlib import redirect_stdout
from email.message import Message
from io import StringIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import publish

SETTINGS = dict.fromkeys(publish.SETTINGS, "PRIVATE_SENTINEL")


def answer(code, challenge=None):
    def opener(request, timeout):
        headers = Message()
        if challenge:
            headers["WWW-Authenticate"] = challenge
        raise HTTPError(request.full_url, code, "", headers, None)
    return opener


class PublishTest(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Path(scratch.name)
        (self.site / "catalogue.js").write_text("listings")
        shutil.copy(publish.ROOT / publish.GATE, self.site / "_worker.js")

    def test_only_the_password_request_counts_as_locked(self):
        url = "https://example.test/"
        self.assertTrue(publish.is_locked(url, answer(401, 'Basic realm="Uchi", charset="UTF-8"')))
        for code, challenge in ((401, None), (401, 'Basic realm="Other"'), (404, None), (503, None)):
            with self.subTest(code=code, challenge=challenge):
                self.assertFalse(publish.is_locked(url, answer(code, challenge)))

    def run_publish(self, locks, fail_open=False):
        sent = []
        details = {"subdomain": "example.test", "deployment_configs": {"production": {"fail_open": fail_open}}}
        with patch.object(publish, "project_details", return_value=details), \
                patch.object(publish, "wait_until_locked", side_effect=locks), \
                patch.object(publish, "deploy", side_effect=lambda folder, _: sent.append(
                    sorted(f.name for f in Path(folder).iterdir()))):
            try:
                publish.publish(self.site, "project")
            except publish.Refused:
                return False, sent
        return True, sent

    def test_listings_leave_only_behind_the_gate(self):
        empty, full = ["_worker.js", "index.html"], ["_worker.js", "catalogue.js"]
        for case, locks, fail_open, expected in (
                ("already locked", (True, True), False, (True, [full])),
                ("gate sent then checked", (False, True, True), False, (True, [empty, full])),
                ("no password set", (False, False), False, (False, [empty])),
                ("open beyond the quota", (), True, (False, [empty])),
                ("unknown quota setting", (), None, (False, [empty])),
                ("gate lost after sending", (True, False), False, (False, [full, empty]))):
            with self.subTest(case):
                self.assertEqual(self.run_publish(locks, fail_open), expected)

    def test_a_map_without_its_gate_is_never_sent(self):
        (self.site / "_worker.js").write_text("export default {}")
        with patch.object(publish, "deploy") as deploy, self.assertRaises(publish.Refused):
            publish.publish(self.site, "project")
        deploy.assert_not_called()

    def test_errors_never_show_private_values(self):
        failure = HTTPError("https://api.example/PRIVATE_SENTINEL", 403, "PRIVATE_SENTINEL", Message(), None)
        for error in (failure, RuntimeError("PRIVATE_SENTINEL")):
            with patch.dict("os.environ", SETTINGS), patch.object(publish, "project_details", side_effect=error), \
                    redirect_stdout(StringIO()) as output:
                message = publish.main([str(self.site)])
            self.assertTrue(message)
            self.assertNotIn("PRIVATE_SENTINEL", message + output.getvalue())

    def test_missing_settings_are_named(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertIn("CLOUDFLARE_API_TOKEN", publish.main([str(self.site)]))
