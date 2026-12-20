"""Synthetic V2.1 to V3 configuration migration checks."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("migration", Path(__file__).resolve().parents[1] / "tools/migrate_settings_v3.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.base = {"unrelated": "test", "sdrs": {
            "A": {"name": "test-A", "type": "soapy_remote", "remote_driver": "sdrplay",
                  "remote": "tcp://example.invalid:55132", "device": "serial=TEST",
                  "profiles": {"p": {"rf_gain": "auto", "rfgain_sel": 0, "bias_tee": False}}},
            "B": {"type": "soapy_remote", "remote_driver": "airspy", "profiles": {"q": {}}},
            "C": {"type": "sdrplay", "profiles": {"r": {}}},
            "D": {"type": "sdrplay_remote", "profiles": {"s": {}}},
        }}

    def test_only_selected_device_changes(self):
        old = copy.deepcopy(self.base)
        new, changed = migration.migrate(self.base)
        self.assertEqual(changed, [("A", 1)])
        old["sdrs"]["A"]["type"] = "sdrplay_remote"
        del old["sdrs"]["A"]["remote_driver"]
        self.assertEqual(new, old)
        self.assertEqual(self.base["sdrs"]["A"]["type"], "soapy_remote")

    def test_idempotent(self):
        new, _ = migration.migrate(self.base)
        self.assertEqual(migration.migrate(new), (new, []))

    def test_identifier_selector(self):
        a = self.base["sdrs"]["A"]
        del a["remote_driver"]
        a["device"] += ",remote:driver=sdrplay"
        new, changed = migration.migrate(self.base)
        self.assertEqual(changed, [("A", 1)])
        self.assertEqual(new["sdrs"]["A"]["device"], a["device"])

    def test_conflicting_selectors(self):
        self.base["sdrs"]["A"]["device"] += ",remote:driver=airspy"
        with self.assertRaises(ValueError):
            migration.migrate(self.base)

    def test_conflicting_profile(self):
        self.base["sdrs"]["A"]["profiles"]["p"]["remote_driver"] = "airspy"
        with self.assertRaises(ValueError):
            migration.migrate(self.base)

    def test_incomplete_remote(self):
        del self.base["sdrs"]["A"]["remote"]
        with self.assertRaises(ValueError):
            migration.migrate(self.base)


if __name__ == "__main__":
    unittest.main()
