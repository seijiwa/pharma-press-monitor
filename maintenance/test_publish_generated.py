import unittest
from unittest.mock import patch

from publish_generated import validate_snapshot


class SnapshotTest(unittest.TestCase):
    def validate(self, kind, path, mode="100644"):
        entry = f":100644 {mode} {'a' * 40} {'b' * 40} M\0{path}\0"
        with patch("publish_generated.git", return_value=entry):
            validate_snapshot(kind, "base", "head")

    def test_legacy_documents(self):
        for path in ("data/events.json", "docs/feeds/novo-nordisk.xml", "docs/index.html"):
            self.validate("legacy71", path)

    def test_pharma46_report(self):
        self.validate("pharma46", "data/pharma_monitor_2026-11-29_batch_A.json")
        self.validate("pharma46", "data/pharma46_state.json")

    def test_writer_scope(self):
        with self.assertRaises(ValueError):
            self.validate("legacy71", "data/pharma46_state.json")

    def test_arbitrary_file(self):
        for path in ("data/extra.json", "docs/feeds/raw.js", ".github/workflows/monitor.yml"):
            with self.assertRaises(ValueError):
                self.validate("legacy71", path)

    def test_symlink_and_executable(self):
        for mode in ("120000", "100755"):
            with self.assertRaises(ValueError):
                self.validate("legacy71", "data/status.json", mode)
