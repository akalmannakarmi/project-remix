#!/usr/bin/env python3
"""Read-only operator snapshot for a Remixer installation."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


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


def _text_value(value):
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, str):
        return value
    return str(value)


def _json_safe(value):
    if isinstance(value, dict):
        return {
            (_text_value(key) if key is not None else ""): _json_safe(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _count_statuses(db, table, statuses, since_iso=None, time_column="created_at"):
    result = {name: 0 for name in statuses}
    sql = f"SELECT status, COUNT(*) AS count FROM {table}"
    params = ()
    if since_iso is not None:
        sql += f" WHERE {time_column} >= ?"
        params = (since_iso,)
    sql += " GROUP BY status"
    for row in db.execute(sql, params):
        status_value = _text_value(row["status"])
        if status_value in result:
            result[status_value] = row["count"]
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
        recipe = _text_value(row["recipe"])
        if recipe is not None:
            result["combinations_by_recipe"][recipe] = row["count"]

    sql = "SELECT visibility, COUNT(*) AS count FROM uploads"
    params = ()
    if since_iso is not None:
        sql += " WHERE created_at >= ?"
        params = (since_iso,)
    sql += " GROUP BY visibility ORDER BY visibility"
    for row in db.execute(sql, params):
        visibility = _text_value(row["visibility"])
        if visibility is not None:
            result["uploads_by_visibility"][visibility] = row["count"]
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
        stage = _text_value(row["stage"]) or "unknown"
        counts = by_stage.setdefault(stage, {status: 0 for status in QUEUE_STATUSES})
        status_value = _text_value(row["status"])
        if status_value in counts:
            counts[status_value] = row["count"]
            total[status_value] += row["count"]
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
        key = _text_value(row["key"])
        try:
            settings[key] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            settings[key] = row["value_json"]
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
    if "health" in snapshot:
        health = snapshot.get("health") or {}
        services = health.get("services") or {}
        if health.get("worker_paused"):
            attention.append("worker is paused")
        timer_state = (services.get("tick_timer") or {}).get("state", "unknown")
        if timer_state != "active":
            attention.append(f"tick timer is {timer_state}")
        jev_state = (services.get("jev_style") or {}).get("state", "unknown")
        if jev_state != "active":
            attention.append(f"jev-style is {jev_state}")
        elif health.get("jev_health") != "ok":
            attention.append("jev health check failed")
        last_tick = health.get("last_tick_at")
        generated = snapshot.get("generated_at")
        if not health.get("worker_paused"):
            stale = last_tick is None
            if last_tick is not None:
                try:
                    stale = (parse_ts(generated) - parse_ts(last_tick)).total_seconds() > 3 * 60 * 60
                except (ValueError, TypeError):
                    stale = True
            if stale:
                attention.append("no scheduler tick in over 3 hours")
    return attention


def systemd_status(unit, runner=subprocess.run):
    command = [
        "systemctl", "--user", "show", unit,
        "--property=ActiveState", "--property=SubState",
        "--property=LastTriggerUSec", "--property=NextElapseUSecRealtime",
    ]
    unknown = {"state": "unknown", "last_trigger": None, "next_elapse": None}
    try:
        result = runner(command, capture_output=True, text=True, timeout=2)
        if result.returncode != 0:
            return unknown
        properties = {}
        for line in (result.stdout or "").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                properties[key] = value
        last = properties.get("LastTriggerUSec")
        next_time = properties.get("NextElapseUSecRealtime")
        return {
            "state": properties.get("ActiveState") or "unknown",
            "last_trigger": last if last and last != "n/a" else None,
            "next_elapse": next_time if next_time and next_time != "n/a" else None,
        }
    except (OSError, subprocess.SubprocessError):
        return unknown


def jev_health(url, timeout=1.0):
    url = url.rstrip("/") + "/healthz"
    try:
        with urlopen(url, timeout=timeout) as response:
            return "ok" if response.status == 200 else "unreachable"
    except Exception:
        return "unreachable"


def collect_health(home, settings, runner=subprocess.run, jev_url=None):
    paused = settings.get("worker.paused", False)
    if not isinstance(paused, bool):
        paused = False
    services = {
        "tick_timer": systemd_status("remix-orchestrator-tick.timer", runner),
        "tick_service": {"state": systemd_status("remix-orchestrator-tick.service", runner)["state"]},
        "jev_style": {"state": systemd_status("jev-style.service", runner)["state"]},
    }
    try:
        free = round(shutil.disk_usage(home).free / 2**30, 1)
    except OSError:
        free = 0.0
    return {
        "worker_paused": paused,
        "services": services,
        "jev_health": jev_health(
            jev_url or os.environ.get("REMIXER_JEV_URL", "http://127.0.0.1:8765")
        ),
        "disk_free_gib": free,
    }


def format_utc(value):
    try:
        dt = value if isinstance(value, datetime) else parse_ts(value)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError, AttributeError):
        return "unknown"


def format_duration(seconds):
    try:
        seconds = max(0, int(seconds))
    except (TypeError, ValueError, OverflowError):
        return "0s"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60} min"
    return f"{seconds // 3600}h {(seconds % 3600) // 60:02d}m"


def _status_line(label, counts):
    pairs = [f"{key}={value}" for key, value in (counts or {}).items() if value]
    return f"  {label}: " + (", ".join(pairs) if pairs else "none")


def render_snapshot(snapshot):
    snapshot = snapshot or {}
    health = snapshot.get("health") or {}
    services = health.get("services") or {}
    timer = services.get("tick_timer") or {}
    tick_service = services.get("tick_service") or {}
    jev = services.get("jev_style") or {}
    window = snapshot.get("window") or {}
    since = window.get("since")
    lines = [
        "Remixer — 5-day run status",
        format_utc(snapshot.get("generated_at")),
        "",
        "HEALTH",
        "  " + ("paused" if health.get("worker_paused") else "worker running (unpaused)"),
    ]
    timer_parts = []
    if timer.get("last_trigger"):
        timer_parts.append(f"last {timer['last_trigger']}")
    if timer.get("next_elapse"):
        timer_parts.append(f"next {timer['next_elapse']}")
    timer_suffix = " — " + " · ".join(timer_parts) if timer_parts else ""
    lines.append(f"  tick timer {timer.get('state', 'unknown')}{timer_suffix}")
    lines.append(f"  tick service {tick_service.get('state', 'unknown')}")
    jev_text = "healthy" if health.get("jev_health") == "ok" else (health.get("jev_health") or "unreachable")
    lines.append(f"  jev-style {jev.get('state', 'unknown')} / {jev_text}")
    lines.append(f"  disk {health.get('disk_free_gib', 0)} GiB free")
    lines.append(f"  window since {format_utc(since)}" if since else "  window all time")

    current = snapshot.get("current") or {}
    queue = current.get("queue") or {}
    totals = queue.get("total") or {}
    lines.extend(["", "RIGHT NOW"])
    running_jobs = current.get("running_jobs") or []
    for job in running_jobs:
        pct = job.get("timeout_pct")
        pct_text = f"{pct}%" if pct is not None else "unknown"
        lines.append(
            f"  {job.get('stage', 'unknown')} job #{job.get('job_id', '?')} — "
            f"{job.get('target') or '?'} — running {format_duration(job.get('elapsed_sec'))} "
            f"(timeout {job.get('timeout_sec', 0)}s, {pct_text})"
        )
        phase = job.get("phase") or "unknown"
        lines.append(f"    phase: {phase} ({format_duration(job.get('phase_elapsed_sec'))})")
    lines.append(
        "  queue: "
        f"{totals.get('running', 0)} running · {totals.get('queued', 0)} queued · "
        f"{totals.get('done', 0)} done · {totals.get('failed', 0)} failed"
    )
    for stage, counts in (queue.get("by_stage") or {}).items():
        if any((counts or {}).get(name, 0) for name in QUEUE_STATUSES):
            lines.append(_status_line(stage, counts))

    progress = snapshot.get("progress") or {}
    window_progress = progress.get("window") or {}
    total_progress = progress.get("total") or {}
    lines.extend(["", "PROGRESS"])
    lines.append(_status_line("videos", window_progress.get("videos")))
    lines.append(
        f"  sections: {total_progress.get('sections', 0)} total · "
        f"{window_progress.get('sections', 0)} in window"
    )
    recipes = window_progress.get("combinations_by_recipe") or {}
    recipes_text = ", ".join(f"{key}={value}" for key, value in recipes.items()) or "none"
    lines.append(f"  recipes: {window_progress.get('recipes_configured', 0)} configured · {recipes_text}")
    lines.append(_status_line("combinations", window_progress.get("combinations")))
    upload_counts = window_progress.get("uploads") or {}
    visibility = window_progress.get("uploads_by_visibility") or {}
    uploads_text = ", ".join(f"{key}={value}" for key, value in upload_counts.items() if value) or "none"
    visibility_text = ", ".join(f"{key}={value}" for key, value in visibility.items() if value)
    if visibility_text:
        uploads_text += f" ({visibility_text})"
    lines.append(f"  uploads: {uploads_text}")
    recent_uploads = snapshot.get("recent_uploads") or []
    if recent_uploads:
        latest = recent_uploads[0]
        if latest.get("youtube_video_id"):
            lines.append(
                f"  latest upload {latest.get('youtube_video_id')} "
                f"{latest.get('visibility') or 'unknown'} {format_utc(latest.get('uploaded_at'))}"
            )

    lines.extend(["", "RECENT"])
    events = snapshot.get("recent_events") or []
    if events:
        for event in events:
            try:
                clock = parse_ts(event.get("created_at")).strftime("%H:%M")
            except (ValueError, TypeError):
                clock = "??:??"
            lines.append(f"  {clock} {event.get('stage') or '-'} {truncate(event.get('message'))}")
    else:
        lines.append("  no events")

    lines.extend(["", "ATTENTION"])
    attention = snapshot.get("attention") or []
    lines.extend(f"  - {truncate(item)}" for item in attention)
    if not attention:
        lines.append("  none")
    return "\n".join(lines)


def collect_recent(db, since_iso):
    uploads = []
    for row in db.execute(
        "SELECT id, youtube_video_id, title, visibility, status, uploaded_at "
        "FROM uploads ORDER BY id DESC LIMIT 5"
    ):
        uploads.append(_json_safe(dict(row)))

    events = []
    rows = db.execute(
        "SELECT id, created_at, stage, level, message FROM events ORDER BY id DESC LIMIT 10"
    ).fetchall()
    for row in reversed(rows):
        item = _json_safe(dict(row))
        item["message"] = truncate(item.get("message"))
        events.append(item)

    failures = []
    rows = db.execute(
        "SELECT id, stage, attempts, finished_at, last_error FROM jobs "
        "WHERE status = ? ORDER BY id DESC LIMIT 5",
        ("failed",),
    )
    for row in rows:
        finished = _text_value(row["finished_at"])
        item = {
            "job_id": row["id"],
            "stage": _text_value(row["stage"]),
            "attempts": row["attempts"],
            "finished_at": finished,
            "error": truncate(row["last_error"]),
            "in_window": since_iso is None
            or (finished is not None and finished >= since_iso),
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
        return _text_value(row["updated_at"]), "worker_setting"
    return None, "all_time"


def build_snapshot(home, now, since=None, runner=subprocess.run, jev_url=None):
    db_path = Path(home) / "state.db"
    with connect_readonly(db_path) as db:
        since_iso, source = resolve_window(db, since)
        progress = collect_progress(db, since_iso)
        queue = collect_queue(db)
        recent = collect_recent(db, since_iso)
        settings = collect_settings(db)
        running = collect_running(db, Path(home) / "logs" / "jobs", now, settings)
        health = collect_health(home, settings, runner=runner, jev_url=jev_url)
        latest_run = db.execute(
            "SELECT started_at FROM runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        health["last_tick_at"] = latest_run["started_at"] if latest_run else None
        snapshot = {
            "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "home": str(Path(home).expanduser().resolve()),
            "window": {"since": since_iso, "source": source},
            "progress": progress,
            "current": {"running_jobs": running, "queue": queue},
            "health": health,
            **recent,
        }
        snapshot["attention"] = collect_attention(snapshot)
        health.pop("last_tick_at", None)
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
    safe_snapshot = _json_safe(snapshot)
    try:
        if args.json:
            print(json.dumps(safe_snapshot, indent=2))
        else:
            print(render_snapshot(safe_snapshot))
    except (TypeError, ValueError, OverflowError) as exc:
        print(f"remixer-status: cannot render snapshot: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
