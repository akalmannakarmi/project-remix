import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "remixer_status", ROOT / "scripts/remixer_status.py"
)
status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(status)


def make_home():
    temp = tempfile.TemporaryDirectory()
    home = Path(temp.name)
    db = sqlite3.connect(home / "state.db")
    db.executescript(
        """
        CREATE TABLE settings(key TEXT, value_json TEXT, updated_at TEXT);
        CREATE TABLE videos(id TEXT, status TEXT, created_at TEXT, updated_at TEXT);
        CREATE TABLE sections(id INTEGER, video_id TEXT, created_at TEXT);
        CREATE TABLE combinations(id INTEGER, recipe TEXT, status TEXT, created_at TEXT);
        CREATE TABLE uploads(id INTEGER, combination_id INTEGER, title TEXT, visibility TEXT,
          status TEXT, youtube_video_id TEXT, uploaded_at TEXT, created_at TEXT);
        CREATE TABLE jobs(id INTEGER, stage TEXT, payload_json TEXT, status TEXT, attempts INTEGER,
          last_error TEXT, started_at TEXT, finished_at TEXT, created_at TEXT);
        CREATE TABLE events(id INTEGER, created_at TEXT, stage TEXT, level TEXT, message TEXT);
        CREATE TABLE runs(id INTEGER, started_at TEXT);
        """
    )
    db.execute(
        "INSERT INTO settings VALUES (?, ?, ?)",
        ("worker.paused", "false", "2026-12-27T19:32:00Z"),
    )
    db.executemany(
        "INSERT INTO settings VALUES (?, ?, ?)",
        [("recipes.funny-short", "{}", None), ("recipes.funny-long", "{}", None)],
    )
    db.executemany(
        "INSERT INTO videos VALUES (?, ?, ?, ?)",
        [
            ("v1", "discovered", "2026-12-27T18:00:00Z", "2026-12-27T18:00:00Z"),
            ("v2", "analysed", "2026-12-27T20:00:00Z", "2026-12-27T20:00:00Z"),
            ("v3", "analysed", "2026-12-27T20:10:00Z", "2026-12-27T20:10:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO sections VALUES (?, ?, ?)",
        [(1, "v1", "2026-12-27T18:00:00Z"), (2, "v2", "2026-12-27T20:00:00Z"), (3, "v3", "2026-12-27T20:10:00Z")],
    )
    db.executemany(
        "INSERT INTO combinations VALUES (?, ?, ?, ?)",
        [
            (1, "funny-short", "accepted", "2026-12-27T20:00:00Z"),
            (2, "funny-short", "rejected", "2026-12-27T18:00:00Z"),
            (3, "funny-long", "rendered", "2026-12-27T20:10:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO uploads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 1, "Uploaded", "private", "uploaded", "abc", "2026-12-27T20:00:00Z", "2026-12-27T20:00:00Z"),
            (2, 3, "Failed", "scheduled", "failed", None, None, "2026-12-27T20:10:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, "parse", "{}", "done", 1, None, None, "2026-12-27T18:00:00Z", "2026-12-27T18:00:00Z"),
            (2, "parse", "{}", "failed", 3, "old failure", None, "2026-12-27T18:30:00Z", "2026-12-27T18:00:00Z"),
            (3, "generate", "{}", "queued", 0, None, None, None, "2026-12-27T20:00:00Z"),
            (4, "parse", "{}", "failed", 2, "inside failure", None, "2026-12-27T20:30:00Z", "2026-12-27T20:00:00Z"),
        ],
    )
    db.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
        [(i, f"2026-12-27T20:{i:02}:00Z", "parse", "info", f"event {i}") for i in range(12)],
    )
    db.commit()
    db.close()
    return temp, home


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.temp, self.home = make_home()
        self.db = status.connect_readonly(self.home / "state.db")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_parse_ts_accepts_z_space_and_offset(self):
        self.assertEqual(status.parse_ts("2026-12-27T21:30:00Z").utcoffset().total_seconds(), 0)
        self.assertEqual(status.parse_ts("2026-12-27 21:30:00").tzinfo, timezone.utc)
        self.assertEqual(status.parse_ts("2026-12-27T23:30:00+02:00").hour, 21)

    def test_resolve_window_uses_worker_setting_and_explicit_since(self):
        since, source = status.resolve_window(self.db, None)
        self.assertEqual((since, source), ("2026-12-27T19:32:00Z", "worker_setting"))
        since, source = status.resolve_window(self.db, datetime(2026, 12, 27, 18, tzinfo=timezone.utc))
        self.assertEqual((since, source), ("2026-12-27T18:00:00Z", "arg"))

    def test_progress_totals_and_window_counts(self):
        progress = status.collect_progress(self.db, "2026-12-27T19:32:00Z")
        self.assertEqual(progress["total"]["videos"], {"discovered": 1, "fetched": 0, "analysed": 2, "failed": 0})
        self.assertEqual(progress["window"]["videos"], {"discovered": 0, "fetched": 0, "analysed": 2, "failed": 0})
        self.assertEqual(progress["window"]["sections"], 2)
        self.assertEqual(progress["total"]["recipes_configured"], 2)
        self.assertEqual(progress["window"]["combinations_by_recipe"], {"funny-long": 1, "funny-short": 1})
        self.assertEqual(progress["window"]["uploads_by_visibility"], {"private": 1, "scheduled": 1})
        self.assertEqual(progress["window"]["uploads"], {"uploading": 0, "uploaded": 1, "failed": 1})

    def test_queue_counts_by_status_and_stage(self):
        queue = status.collect_queue(self.db)
        self.assertEqual(queue["total"], {"queued": 1, "running": 0, "done": 1, "failed": 2})
        self.assertEqual(queue["by_stage"]["parse"], {"queued": 0, "running": 0, "done": 1, "failed": 2})

    def test_recent_events_last_10_chronological_and_failures_in_window_flag(self):
        recent = status.collect_recent(self.db, "2026-12-27T19:32:00Z")
        self.assertEqual([event["id"] for event in recent["recent_events"]], list(range(2, 12)))
        self.assertFalse(recent["failures"][1]["in_window"])
        self.assertTrue(recent["failures"][0]["in_window"])

    def test_connect_readonly_does_not_create_files_or_write(self):
        before = sorted(path.name for path in self.home.iterdir())
        db = status.connect_readonly(self.home / "state.db")
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("INSERT INTO videos VALUES ('x', 'failed', '', '')")
        db.close()
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), before)

    def test_cli_json_output_and_missing_db_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
             "--json", "--now", "2026-12-27T21:30:00Z"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["window"]["source"], "worker_setting")
        self.assertIn("progress", payload)
        with tempfile.TemporaryDirectory() as empty:
            missing = subprocess.run(
                [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", empty, "--json"],
                capture_output=True, text=True,
            )
        self.assertEqual(missing.returncode, 2)
        self.assertIn("state database not found", missing.stderr)
        self.assertEqual(missing.stdout, "")


if __name__ == "__main__":
    unittest.main()
