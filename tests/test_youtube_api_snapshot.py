"""Pure tests for local snapshot schema and isolation; no live API certification."""
import tempfile
import unittest
from pathlib import Path
from scripts.fetch_youtube_api import ROOT, timestamp, write_isolated


class OfficialSnapshotTests(unittest.TestCase):
    def test_publication_timestamp_requires_zone(self):
        with self.assertRaises(ValueError):
            timestamp("2026-01-01T10:00:00")
        self.assertEqual(timestamp("2026-01-01T10:00:00+02:00").isoformat(),
                         "2026-01-01T08:00:00+00:00")

    def test_refuse_all_curated_repo_paths(self):
        catalog = ROOT / "data/metadata.json"
        before = catalog.read_bytes()
        with self.assertRaises(ValueError):
            write_isolated(catalog, {"status": "partial"})
        with self.assertRaises(ValueError):
            write_isolated(ROOT / "js/main.js", {})
        self.assertEqual(catalog.read_bytes(), before)

    def test_isolated_artifact_preserves_explicit_partial_state(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "snapshot.json"
            write_isolated(p, {"status": "partial", "count": 0, "omitted": [{"reason": "not_public"}]})
            value = json.loads(p.read_text())
            self.assertEqual(value["status"], "partial")
            self.assertEqual(value["count"], 0)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)
