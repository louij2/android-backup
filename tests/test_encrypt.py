"""The restic copy made after each good backup.

Run: python -m unittest discover -s tests
"""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from android_backup import __main__ as ab


def done(rc=0, out="", err=""):
    return subprocess.CompletedProcess([], rc, out, err)


SUMMARY = '{"message_type":"summary","snapshot_id":"abcdef1234","data_added":2000000000}\n'


class Encrypt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, value in (("CONFIG", root), ("STATE_FILE", root / "state.json"), ("BACKUPS", root),
                            ("RESTIC_REPO", "/encrypted")):
            p = mock.patch.object(ab, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.notify = mock.patch.object(ab, "notify").start()
        self.addCleanup(mock.patch.stopall)

    def run_with(self, results):
        calls = []

        def fake(*args, timeout=None):
            calls.append(args[0])
            return results.get(args[0], done())

        with mock.patch.object(ab, "restic", side_effect=fake):
            ok = ab.encrypt("SER1", "Pixel-SER1")
        return ok, calls

    def test_off_without_repository(self):
        with mock.patch.object(ab, "RESTIC_REPO", ""), \
                mock.patch.object(ab, "restic", side_effect=AssertionError("restic must not run")):
            self.assertTrue(ab.encrypt("SER1", "Pixel-SER1"))

    def test_first_run_creates_the_repository_and_prunes(self):
        ok, calls = self.run_with({"cat": done(1), "backup": done(0, SUMMARY)})
        self.assertTrue(ok)
        self.assertEqual(calls, ["cat", "init", "backup", "forget"])
        s = ab.load_state()["SER1"]
        self.assertEqual(s["encrypt_rc"], 0)
        self.assertIn("abcdef12, 2.00 GB added", s["encrypt_message"])
        self.assertTrue((ab.CONFIG / "restic-last-prune").exists())

    def test_unreadable_files_still_count_as_a_snapshot(self):
        ok, _ = self.run_with({"backup": done(3, SUMMARY)})
        self.assertTrue(ok)

    def test_failure_alerts_and_is_recorded(self):
        ok, calls = self.run_with({"backup": done(1, "", "Fatal: wrong password or no key found")})
        self.assertFalse(ok)
        self.assertNotIn("forget", calls)
        self.assertEqual(ab.load_state()["SER1"]["encrypt_rc"], 0 + 1)
        self.assertIn("wrong password", self.notify.call_args[0][0])

    def test_metrics_show_the_encrypted_copy(self):
        self.run_with({"backup": done(0, SUMMARY)})
        m = ab.metrics()
        self.assertIn('android_backup_encrypted_last_ok{serial="SER1",name="SER1"} 1', m)
        self.assertIn("android_backup_encrypted_last_success_timestamp_seconds", m)


if __name__ == "__main__":
    unittest.main()
