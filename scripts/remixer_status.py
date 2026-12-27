#!/usr/bin/env python3
"""Read-only operator snapshot for a Remixer installation."""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


VIDEO_STATUSES = ("discovered", "fetched", "analysed", "failed")
COMBINATION_STATUSES = (
    "accepted", "rejected", "rendered", "approved", "rejected_review", "uploaded"
)
UPLOAD_STATUSES = ("uploading", "uploaded", "failed")
QUEUE_STATUSES = ("queued", "running", "done", "failed")
STAGES = ("discover", "parse", "generate", "render", "upload")
DEFAULT_TIMEOUTS = {
    "discover": 300,
    "parse": 3600,
    "generate": 600,
    "render": 1800,
    "upload": 1800,
}


def parse_ts(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def connect_readonly(path):
    uri = "file:" + quote(str(Path(path).resolve()), safe="/") + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=2000")
    return db


def truncate(text, limit=160):
    if text is None:
        return ""
    normalized = " ".join(str(text).split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: max(0, limit - 1)] + "…"


def _count_statuses(db, table, statuses, since_iso=None, time_column="created_at"):
    result = {name: 0 for name in statuses}
    sql = f"SELECT status, COUNT(*) AS count FROM {table}"
    params = ()
    if since_iso is not None:
        sql += f" WHERE {time_column} >= ?"
        params = (since_iso,)
    sql += " GROUP BY status"
    for row in db.execute(sql, params):
        if row["status"] in result:
            result[row["status"]] = row["count"]
    return result


def _count_rows(db, table, since_iso=None, time_column="created_at"):
    sql = f"SELECT COUNT(*) FROM {table}"
    params = ()
    if since_iso is not None:
        sql += f" WHERE {time_column} >= ?"
        params = (since_iso,)
    return db.execute(sql, params).fetchone()[0]


def _progress_slice(db, since_iso):
    result = {
        "videos": _count_statuses(db, "videos", VIDEO_STATUSES, since_iso, "updated_at"),
        "sections": _count_rows(db, "sections", since_iso),
        "recipes_configured": db.execute(
            "SELECT COUNT(*) FROM settings WHERE key LIKE ?", ("recipes.%",)
        ).fetchone()[0],
        "combinations_by_recipe": {},
        "combinations": _count_statuses(db, "combinations", COMBINATION_STATUSES, since_iso),
        "uploads": _count_statuses(db, "uploads", UPLOAD_STATUSES, since_iso),
        "uploads_by_visibility": {"private": 0, "scheduled": 0},
    }
    sql = "SELECT recipe, COUNT(*) AS count FROM combinations"
    params = ()
    if since_iso is not None:
        sql += " WHERE created_at >= ?"
        params = (since_iso,)
    sql += " GROUP BY recipe ORDER BY recipe"
    for row in db.execute(sql, params):
        if row["recipe"] is not None:
            result["combinations_by_recipe"][row["recipe"]] = row["count"]

    sql = "SELECT visibility, COUNT(*) AS count FROM uploads"
    params = ()
    if since_iso is not None:
        sql += " WHERE created_at >= ?"
        params = (since_iso,)
    sql += " GROUP BY visibility ORDER BY visibility"
    for row in db.execute(sql, params):
        if row["visibility"] is not None:
            result["uploads_by_visibility"][row["visibility"]] = row["count"]
    return result


def collect_progress(db, since_iso):
    return {
        "window": _progress_slice(db, since_iso),
        "total": _progress_slice(db, None),
    }


def collect_queue(db):
    total = {status: 0 for status in QUEUE_STATUSES}
    by_stage = {}
    for stage in STAGES:
        by_stage[stage] = {status: 0 for status in QUEUE_STATUSES}
    for row in db.execute(
        "SELECT stage, status, COUNT(*) AS count FROM jobs GROUP BY stage, status ORDER BY stage"
    ):
        stage = row["stage"] or "unknown"
        counts = by_stage.setdefault(stage, {status: 0 for status in QUEUE_STATUSES})
        if row["status"] in counts:
            counts[row["status"]] = row["count"]
            total[row["status"]] += row["count"]
    return {"total": total, "by_stage": by_stage}


def job_target(stage, payload):
    if stage == "parse":
        return payload.get("video_id")
    if stage == "generate":
        return payload.get("recipe")
    if stage in ("render", "upload") and payload.get("combination_id") is not None:
        return f"combination #{payload['combination_id']}"
    if stage == "discover":
        return payload.get("source_url")
    return None


def active_phase(log_path):
    open_spans = {}
    try:
        with Path(log_path).open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    record = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if not isinstance(record, dict):
                    continue
                event = record.get("event")
                span_id = record.get("span_id")
                span_name = record.get("span_name")
                ts = record.get("ts")
                if not all(isinstance(value, str) for value in (event, span_id, span_name, ts)):
                    continue
                try:
                    parsed_ts = parse_ts(ts)
                except ValueError:
                    continue
                if event == "span.start":
                    open_spans[span_id] = (parsed_ts, span_name, ts)
                elif event == "span.end":
                    open_spans.pop(span_id, None)
    except OSError:
        return None
    if not open_spans:
        return None
    _, name, since = max(open_spans.values(), key=lambda span: span[0])
    return {"name": name, "since": since}


def collect_running(db, logs_dir, now, settings):
    running = []
    rows = db.execute(
        "SELECT id, stage, payload_json, started_at FROM jobs "
        "WHERE status = ? ORDER BY id",
        ("running",),
    )
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        stage = row["stage"] or "unknown"
        try:
            started = parse_ts(row["started_at"])
            elapsed = max(0, int((now.astimezone(timezone.utc) - started).total_seconds()))
        except (ValueError, TypeError, AttributeError):
            elapsed = 0
        timeout = settings.get(f"scripts.timeout.{stage}", DEFAULT_TIMEOUTS.get(stage, 0))
        if isinstance(timeout, bool) or not isinstance(timeout, int):
            timeout = DEFAULT_TIMEOUTS.get(stage, 0)
        timeout_pct = int(elapsed * 100 / timeout) if timeout > 0 else None
        phase = active_phase(Path(logs_dir) / f"job-{row['id']}.jsonl")
        try:
            phase_elapsed = max(
                0,
                int((now.astimezone(timezone.utc) - parse_ts(phase["since"])).total_seconds()),
            ) if phase else 0
        except (ValueError, TypeError, AttributeError):
            phase_elapsed = 0
        running.append({
            "job_id": row["id"],
            "stage": stage,
            "target": job_target(stage, payload),
            "started_at": row["started_at"],
            "elapsed_sec": elapsed,
            "timeout_sec": timeout,
            "timeout_pct": timeout_pct,
            "phase": phase["name"] if phase else None,
            "phase_elapsed_sec": phase_elapsed,
        })
    return running


def collect_settings(db):
    settings = {}
    for row in db.execute("SELECT key, value_json FROM settings"):
        try:
            settings[row["key"]] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            settings[row["key"]] = row["value_json"]
    return settings


def collect_attention(snapshot):
    attention = []
    current = snapshot.get("current") or {}
    for job in current.get("running_jobs") or []:
        pct = job.get("timeout_pct")
        if isinstance(pct, int) and pct >= 80:
            attention.append(f"job #{job.get('job_id')} {job.get('stage', 'unknown')} at {pct}% of timeout")
    failed_jobs = sum(1 for failure in snapshot.get("failures") or [] if failure.get("in_window"))
    if failed_jobs:
        since = (snapshot.get("window") or {}).get("since") or "all time"
        attention.append(f"{failed_jobs} job(s) failed since {since}")
    progress = snapshot.get("progress") or {}
    failed_uploads = ((progress.get("window") or {}).get("uploads") or {}).get("failed", 0)
    if failed_uploads:
        since = (snapshot.get("window") or {}).get("since") or "all time"
        attention.append(f"{failed_uploads} upload(s) failed since {since}")
    return attention


def collect_recent(db, since_iso):
    uploads = []
    for row in db.execute(
        "SELECT id, youtube_video_id, title, visibility, status, uploaded_at "
        "FROM uploads ORDER BY id DESC LIMIT 5"
    ):
        uploads.append(dict(row))

    events = []
    rows = db.execute(
        "SELECT id, created_at, stage, level, message FROM events ORDER BY id DESC LIMIT 10"
    ).fetchall()
    for row in reversed(rows):
        item = dict(row)
        item["message"] = truncate(item.get("message"))
        events.append(item)

    failures = []
    rows = db.execute(
        "SELECT id, stage, attempts, finished_at, last_error FROM jobs "
        "WHERE status = ? ORDER BY id DESC LIMIT 5",
        ("failed",),
    )
    for row in rows:
        item = {
            "job_id": row["id"],
            "stage": row["stage"],
            "attempts": row["attempts"],
            "finished_at": row["finished_at"],
            "error": truncate(row["last_error"]),
            "in_window": since_iso is None
            or (
                row["finished_at"] is not None
                and row["finished_at"] >= since_iso
            ),
        }
        failures.append(item)
    return {
        "recent_uploads": uploads,
        "recent_events": events,
        "failures": failures,
    }


def resolve_window(db, since):
    if since is not None:
        return since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "arg"
    row = db.execute(
        "SELECT updated_at FROM settings WHERE key = ? LIMIT 1", ("worker.paused",)
    ).fetchone()
    if row and row["updated_at"]:
        return row["updated_at"], "worker_setting"
    return None, "all_time"


def build_snapshot(home, now, since=None):
    db_path = Path(home) / "state.db"
    with connect_readonly(db_path) as db:
        since_iso, source = resolve_window(db, since)
        progress = collect_progress(db, since_iso)
        queue = collect_queue(db)
        recent = collect_recent(db, since_iso)
        settings = collect_settings(db)
        running = collect_running(db, Path(home) / "logs" / "jobs", now, settings)
        snapshot = {
            "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "home": str(Path(home).expanduser().resolve()),
            "window": {"since": since_iso, "source": source},
            "progress": progress,
            "current": {"running_jobs": running, "queue": queue},
            **recent,
        }
        snapshot["attention"] = collect_attention(snapshot)
    return snapshot


def main(argv=None):
    parser = argparse.ArgumentParser(prog="remixer-status")
    parser.add_argument("--home", type=Path, default=Path(
        os.environ.get("REMIXER_HOME", "~/.remixer")
    ).expanduser())
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--now")
    parser.add_argument("--since")
    args = parser.parse_args(argv)
    db_path = args.home / "state.db"
    if not db_path.is_file():
        print(f"remixer-status: state database not found: {db_path}", file=sys.stderr)
        return 2
    try:
        now = parse_ts(args.now) if args.now else datetime.now(timezone.utc)
        since = parse_ts(args.since) if args.since else None
        snapshot = build_snapshot(args.home, now, since)
    except (sqlite3.Error, OSError) as exc:
        print(f"remixer-status: cannot read state database: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(snapshot, indent=2))
    else:
        print("Remixer status snapshot (human renderer coming soon)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
