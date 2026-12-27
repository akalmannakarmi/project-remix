import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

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

    def test_job_target_for_each_stage(self):
        self.assertEqual(status.job_target("parse", {"video_id": "v1"}), "v1")
        self.assertEqual(status.job_target("generate", {"recipe": "funny"}), "funny")
        self.assertEqual(status.job_target("render", {"combination_id": 7}), "combination #7")
        self.assertEqual(status.job_target("upload", {"combination_id": 8}), "combination #8")
        self.assertEqual(status.job_target("discover", {"source_url": "https://example.test"}), "https://example.test")
        self.assertIsNone(status.job_target("other", {}))

    def test_active_phase_returns_innermost_open_span(self):
        log = self.home / "logs" / "jobs" / "job-23.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text(
            "\n".join([
                json.dumps({"event": "span.start", "span_id": "root", "span_name": "command", "ts": "2026-12-27T20:00:00Z"}),
                json.dumps({"event": "span.start", "span_id": "candidate", "span_name": "parse.candidates", "ts": "2026-12-27T20:01:00Z"}),
                json.dumps({"event": "span.end", "span_id": "candidate", "span_name": "parse.candidates", "ts": "2026-12-27T20:02:00Z"}),
                json.dumps({"event": "span.start", "span_id": "refinement", "span_name": "parse.refinement", "ts": "2026-12-27T20:03:00Z"}),
            ]) + "\n",
            encoding="utf-8",
        )
        self.assertEqual(
            status.active_phase(log),
            {"name": "parse.refinement", "since": "2026-12-27T20:03:00Z"},
        )

    def test_active_phase_ignores_malformed_and_missing_log(self):
        log = self.home / "malformed.jsonl"
        log.write_text(
            "not json\n"
            + json.dumps({"event": "span.start", "span_id": "x", "span_name": "valid", "ts": "2026-12-27T20:00:00Z"})
            + "\n"
            + json.dumps({"event": "span.start", "span_id": 3, "span_name": "ignored", "ts": "2026-12-27T20:01:00Z"}),
            encoding="utf-8",
        )
        self.assertEqual(status.active_phase(log), {"name": "valid", "since": "2026-12-27T20:00:00Z"})
        self.assertIsNone(status.active_phase(self.home / "missing.jsonl"))

    def test_running_job_fields_and_timeout_percent(self):
        started = "2026-12-27T20:27:00Z"
        payload = json.dumps({"video_id": "B1dWbiXnz_s"})
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (23, "parse", payload, "running", 1, None, started, None, started),
        )
        writable.execute(
            "INSERT INTO settings VALUES (?, ?, ?)",
            ("scripts.timeout.parse", "5400", None),
        )
        writable.commit()
        writable.close()
        self.db = status.connect_readonly(self.home / "state.db")
        phase_file = self.home / "logs" / "jobs" / "job-23.jsonl"
        phase_file.parent.mkdir(parents=True, exist_ok=True)
        phase_file.write_text(
            json.dumps({"event": "span.start", "span_id": "p", "span_name": "parse.refinement", "ts": "2026-12-27T21:20:00Z"}) + "\n",
            encoding="utf-8",
        )
        jobs = status.collect_running(
            self.db, self.home / "logs" / "jobs", datetime(2026, 12, 27, 21, 30, tzinfo=timezone.utc),
            {"scripts.timeout.parse": 5400},
        )
        self.assertEqual(jobs[0]["elapsed_sec"], 3780)
        self.assertEqual(jobs[0]["timeout_sec"], 5400)
        self.assertEqual(jobs[0]["timeout_pct"], 70)
        self.assertEqual(jobs[0]["target"], "B1dWbiXnz_s")
        self.assertEqual(jobs[0]["phase"], "parse.refinement")
        self.assertEqual(jobs[0]["phase_elapsed_sec"], 600)

    def test_queue_by_stage_includes_all_stages(self):
        queue = status.collect_queue(self.db)
        self.assertEqual(
            list(queue["by_stage"]),
            ["discover", "parse", "generate", "render", "upload"],
        )
        self.assertEqual(queue["by_stage"]["discover"], {"queued": 0, "running": 0, "done": 0, "failed": 0})

    def test_attention_timeout_and_window_failures_uploads(self):
        snapshot = {
            "current": {"running_jobs": [{"job_id": 9, "stage": "parse", "timeout_pct": 81}]},
            "failures": [{"in_window": True}, {"in_window": False}],
            "window": {"since": "2026-12-27T19:32:00Z"},
            "progress": {"window": {"uploads": {"failed": 1}}},
        }
        self.assertEqual(status.collect_attention(snapshot), [
            "job #9 parse at 81% of timeout",
            "1 job(s) failed since 2026-12-27T19:32:00Z",
            "1 upload(s) failed since 2026-12-27T19:32:00Z",
        ])

    def test_attention_empty_when_healthy(self):
        snapshot = {
            "current": {"running_jobs": [{"job_id": 1, "stage": "parse", "timeout_pct": 10}]},
            "failures": [{"in_window": False}],
            "window": {"since": None},
            "progress": {"window": {"uploads": {"failed": 0}}},
        }
        self.assertEqual(status.collect_attention(snapshot), [])

    def test_systemd_status_parses_properties_and_handles_failures(self):
        calls = []

        def good_runner(command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(
                returncode=0,
                stdout="ActiveState=active\nSubState=waiting\nLastTriggerUSec=Sun 2026-12-27 20:00:00 UTC\nNextElapseUSecRealtime=Sun 2026-12-27 21:00:00 UTC\n",
                stderr="",
            )
        result = status.systemd_status("remixer.timer", good_runner)
        self.assertEqual(result, {
            "state": "active",
            "last_trigger": "Sun 2026-12-27 20:00:00 UTC",
            "next_elapse": "Sun 2026-12-27 21:00:00 UTC",
        })
        self.assertEqual(calls[0][1]["timeout"], 2)
        self.assertEqual(calls[0][0][:5], [
            "systemctl", "--user", "show", "remixer.timer", "--property=ActiveState",
        ])
        for stdout in ("", "ActiveState=active\n", "LastTriggerUSec=n/a\n"):
            partial = status.systemd_status(
                "x", lambda *a, _out=stdout, **kw: SimpleNamespace(returncode=0, stdout=_out, stderr="")
            )
            self.assertEqual(partial["state"], "unknown" if "ActiveState" not in stdout else "active")
            self.assertIsNone(partial["last_trigger"])
            self.assertIsNone(partial["next_elapse"])
        self.assertEqual(
            status.systemd_status("x", lambda *a, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired("systemctl", 2)))["state"],
            "unknown",
        )
        failed = lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="err")
        self.assertEqual(status.systemd_status("x", failed)["state"], "unknown")

    def test_jev_health_ok_and_unreachable(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == "/healthz" else 404)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.assertEqual(status.jev_health(f"http://127.0.0.1:{server.server_port}"), "ok")
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
        self.assertEqual(status.jev_health("http://127.0.0.1:1", timeout=0.2), "unreachable")

    def test_collect_health_reports_services_disk_paused(self):
        def runner(command, **kwargs):
            return SimpleNamespace(returncode=0, stdout="ActiveState=active\n", stderr="")
        health = status.collect_health(
            self.home, {"worker.paused": True}, runner=runner, jev_url="http://127.0.0.1:1"
        )
        self.assertTrue(health["worker_paused"])
        self.assertEqual(set(health["services"]), {"tick_timer", "tick_service", "jev_style"})
        self.assertGreater(health["disk_free_gib"], 0)
        self.assertEqual(health["jev_health"], "unreachable")

    def test_health_attention_when_paused_timer_inactive_jev_down_stale_tick(self):
        snapshot = {
            "current": {"running_jobs": []},
            "failures": [],
            "window": {"since": "2026-12-27T19:32:00Z"},
            "progress": {"window": {"uploads": {"failed": 0}}},
            "health": {
                "worker_paused": True,
                "services": {
                    "tick_timer": {"state": "inactive"},
                    "jev_style": {"state": "active"},
                },
                "jev_health": "unreachable",
                "last_tick_at": "2026-12-27T17:00:00Z",
            },
            "generated_at": "2026-12-27T21:30:00Z",
        }
        self.assertEqual(status.collect_attention(snapshot), [
            "worker is paused",
            "tick timer is inactive",
            "jev health check failed",
        ])
        snapshot["health"]["worker_paused"] = False
        self.assertIn("no scheduler tick in over 3 hours", status.collect_attention(snapshot))
        snapshot["health"]["last_tick_at"] = "2026-12-27T20:00:00Z"
        self.assertNotIn("no scheduler tick in over 3 hours", status.collect_attention(snapshot))

    def test_human_render_has_all_sections_and_key_values(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        started = "2026-12-27T20:27:00Z"
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (23, "parse", json.dumps({"video_id": "B1dWbiXnz_s"}), "running", 1, None, started, None, started),
        )
        writable.commit()
        writable.close()
        logs = self.home / "logs" / "jobs"
        logs.mkdir(parents=True)
        (logs / "job-23.jsonl").write_text(
            json.dumps({"event": "span.start", "span_id": "x", "span_name": "parse.refinement", "ts": "2026-12-27T21:20:00Z"}) + "\n",
            encoding="utf-8",
        )
        fakebin = self.home / "bin"
        fakebin.mkdir()
        systemctl = fakebin / "systemctl"
        systemctl.write_text(
            "#!/bin/sh\nprintf 'ActiveState=active\\nLastTriggerUSec=Sun 2026-12-27 20:00:00 UTC\\nNextElapseUSecRealtime=Sun 2026-12-27 21:00:00 UTC\\n'\n",
            encoding="utf-8",
        )
        systemctl.chmod(0o755)
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
             "--now", "2026-12-27T21:30:00Z"],
            capture_output=True, text=True,
            env={**os.environ, "PATH": str(fakebin), "REMIXER_JEV_URL": "http://127.0.0.1:1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for expected in ("HEALTH", "RIGHT NOW", "PROGRESS", "RECENT", "ATTENTION",
                         "parse job #23", "B1dWbiXnz_s", "parse.refinement",
                         "sections:", "event 2", "jev health check failed"):
            self.assertIn(expected, result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_human_render_no_traceback_when_systemctl_missing(self):
        empty_path = self.home / "empty-bin"
        empty_path.mkdir()
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
             "--now", "2026-12-27T21:30:00Z"],
            capture_output=True, text=True,
            env={**os.environ, "PATH": str(empty_path), "REMIXER_JEV_URL": "http://127.0.0.1:1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("tick timer unknown", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_recent_events_last_10_chronological_and_failures_in_window_flag(self):
        recent = status.collect_recent(self.db, "2026-12-27T19:32:00Z")
        self.assertEqual([event["id"] for event in recent["recent_events"]], list(range(2, 12)))
        self.assertFalse(recent["failures"][1]["in_window"])
        self.assertTrue(recent["failures"][0]["in_window"])

    def test_connect_readonly_does_not_create_files_or_write(self):
        before = sorted(path.name for path in self.home.iterdir())
        db = status.connect_readonly(self.home / "state.db")
        self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], 2000)
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("INSERT INTO videos VALUES ('x', 'failed', '', '')")
        db.close()
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), before)

    def test_cli_json_output_and_missing_db_exit_2(self):
        empty_bin = self.home / "empty-bin"
        empty_bin.mkdir(exist_ok=True)
        env = {**os.environ, "PATH": str(empty_bin), "REMIXER_JEV_URL": "http://127.0.0.1:1"}
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
             "--json", "--now", "2026-12-27T21:30:00Z"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["window"]["source"], "worker_setting")
        self.assertIn("progress", payload)
        self.assertEqual(payload["health"]["services"]["tick_service"], {"state": "unknown"})
        self.assertEqual(payload["health"]["services"]["jev_style"], {"state": "unknown"})
        self.assertIn("last_trigger", payload["health"]["services"]["tick_timer"])
        with tempfile.TemporaryDirectory() as empty:
            before = sorted(Path(empty).iterdir())
            missing = subprocess.run(
                [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", empty, "--json"],
                capture_output=True, text=True, env=env,
            )
            after = sorted(Path(empty).iterdir())
        self.assertEqual(missing.returncode, 2)
        self.assertIn("state database not found", missing.stderr)
        self.assertNotIn("Traceback", missing.stderr)
        self.assertEqual(missing.stdout, "")
        self.assertEqual(after, before)

    def test_cli_unreadable_db_exit_1_no_traceback(self):
        with tempfile.TemporaryDirectory() as empty:
            bad_db = Path(empty) / "state.db"
            bad_db.write_text("not a sqlite database", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", empty, "--json"],
                capture_output=True, text=True,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read state database", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_empty_and_garbage_fields_render_without_traceback(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        for table in ("settings", "videos", "sections", "combinations", "uploads", "jobs", "events", "runs"):
            writable.execute(f"DELETE FROM {table}")
        writable.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
            (1, "garbage timestamp", None, None, None),
        )
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (1, None, "[]", "running", None, None, "bad timestamp", None, None),
        )
        writable.commit()
        writable.close()
        snapshot = status.build_snapshot(
            self.home,
            datetime(2026, 12, 27, 21, 30, tzinfo=timezone.utc),
            runner=lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr=""),
            jev_url="http://127.0.0.1:1",
        )
        rendered = status.render_snapshot(snapshot)
        self.assertIn("unknown", rendered)
        self.assertIn("??:?? -", rendered)
        self.assertIn("videos: none", rendered)

    def test_cli_worker_log_missing_empty_truncated_and_junk_show_unknown_phase(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        started = "2026-12-27T20:27:00Z"
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (23, "parse", json.dumps({"video_id": "B1dWbiXnz_s"}), "running", 1, None, started, None, started),
        )
        writable.commit()
        writable.close()
        logs = self.home / "logs" / "jobs"
        logs.mkdir(parents=True)
        log = logs / "job-23.jsonl"
        variants = [
            None,
            "",
            '{"event": "span.start", "span_id": "x", "ts": ',
            "not json\n" + json.dumps({"event": "span.start", "span_id": 1, "span_name": "bad", "ts": "2026-12-27T20:00:00Z"}) + "\n",
        ]
        empty_bin = self.home / "empty-bin"
        empty_bin.mkdir(exist_ok=True)
        env = {**os.environ, "PATH": str(empty_bin), "REMIXER_JEV_URL": "http://127.0.0.1:1"}
        for variant in variants:
            if variant is None:
                log.unlink(missing_ok=True)
            else:
                log.write_text(variant, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
                 "--now", "2026-12-27T21:30:00Z"],
                capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("phase: unknown (0s)", result.stdout)
            self.assertNotIn("Traceback", result.stderr)

    def test_cli_readonly_snapshot_with_live_wal_writer_creates_no_files(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        self.assertEqual(writable.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        writable.commit()
        writable.execute("BEGIN IMMEDIATE")
        writable.execute(
            "INSERT INTO videos VALUES (?, ?, ?, ?)",
            ("v4", "fetched", "2026-12-27T20:30:00Z", "2026-12-27T20:30:00Z"),
        )
        empty_bin = self.home / "empty-bin"
        empty_bin.mkdir(exist_ok=True)
        before = sorted(path.name for path in self.home.iterdir())
        env = {**os.environ, "PATH": str(empty_bin), "REMIXER_JEV_URL": "http://127.0.0.1:1"}
        try:
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
                 "--json", "--now", "2026-12-27T21:30:00Z"],
                capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["progress"]["total"]["videos"]["fetched"], 0)
            self.assertEqual(sorted(path.name for path in self.home.iterdir()), before)
            self.assertNotIn("Traceback", result.stderr)
        finally:
            writable.rollback()
            writable.close()

    def test_cli_garbage_blob_values_do_not_traceback_in_json_mode(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        writable.execute(
            "INSERT INTO combinations VALUES (?, ?, ?, ?)",
            (9, b"\xff\xfe", "accepted", "2026-12-27T20:00:00Z"),
        )
        writable.execute(
            "INSERT INTO uploads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (9, 9, b"\xff", b"\xfe", "uploaded", None, "2026-12-27T20:00:00Z", "2026-12-27T20:00:00Z"),
        )
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (9, "parse", "{}", "failed", 1, b"\xff", None, b"\xff", "2026-12-27T20:00:00Z"),
        )
        writable.commit()
        writable.close()
        empty_bin = self.home / "empty-bin"
        empty_bin.mkdir(exist_ok=True)
        env = {**os.environ, "PATH": str(empty_bin), "REMIXER_JEV_URL": "http://127.0.0.1:1"}
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/remixer_status.py"), "--home", str(self.home),
             "--json", "--now", "2026-12-27T21:30:00Z"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        payload = json.loads(result.stdout)
        self.assertIn("combinations_by_recipe", payload["progress"]["total"])
        self.assertIn("uploads_by_visibility", payload["progress"]["total"])

    def test_empty_garbage_counts_and_durations_are_zero_filled(self):
        self.db.close()
        writable = sqlite3.connect(self.home / "state.db")
        for table in ("settings", "videos", "sections", "combinations", "uploads", "jobs", "events", "runs"):
            writable.execute(f"DELETE FROM {table}")
        writable.execute(
            "INSERT INTO uploads VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (1, None, None, None, "weird", None, None, "not a timestamp"),
        )
        writable.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (1, "parse", "{}", "running", None, None, "bad", None, None),
        )
        writable.execute("INSERT INTO runs VALUES (?, ?)", (1, b"\xff"))
        writable.commit()
        writable.close()
        snapshot = status.build_snapshot(
            self.home,
            datetime(2026, 12, 27, 21, 30, tzinfo=timezone.utc),
            runner=lambda *a, **kw: SimpleNamespace(returncode=0, stdout="", stderr=""),
            jev_url="http://127.0.0.1:1",
        )
        self.assertEqual(snapshot["progress"]["window"]["videos"], {
            "discovered": 0, "fetched": 0, "analysed": 0, "failed": 0,
        })
        self.assertEqual(snapshot["progress"]["window"]["uploads"], {
            "uploading": 0, "uploaded": 0, "failed": 0,
        })
        self.assertEqual(snapshot["progress"]["window"]["uploads_by_visibility"], {
            "private": 0, "scheduled": 0,
        })
        self.assertEqual(snapshot["current"]["running_jobs"][0]["elapsed_sec"], 0)
        rendered = status.render_snapshot(snapshot)
        self.assertIn("running 0s", rendered)
        self.assertIn("phase: unknown (0s)", rendered)
        self.assertIn("videos: none", rendered)


if __name__ == "__main__":
    unittest.main()
