# Operations

All examples assume `~/Code/project-remix` is the install root. The
orchestrator command is available through its uv project:

```sh
ORCH=(uv run --quiet --project "$HOME/Code/project-remix/remix-orchestrator" remix-orchestrator)
```

Every command accepts `--json` and emits one JSON envelope on stdout.
Diagnostics go to stderr. Exit codes: `0` success, `1` internal error,
`2` invalid input, `3` not found, `4` conflict, `5` external failure,
`6` authentication failure.

## Services

The installer creates and enables these user units:

- `jev-style.service` — local decision model on `127.0.0.1:8765`
- `remix-orchestrator-tick.service` — one-shot scheduler tick
- `remix-orchestrator-tick.timer` — hourly persistent timer

Useful commands:

```sh
systemctl --user status jev-style.service
systemctl --user status remix-orchestrator-tick.timer
systemctl --user list-timers remix-orchestrator-tick.timer
systemctl --user start remix-orchestrator-tick.service
systemctl --user disable --now remix-orchestrator-tick.timer
journalctl --user -u remix-orchestrator-tick.service
journalctl --user -u jev-style.service
```

Check the model service:

```sh
curl -fsS http://127.0.0.1:8765/healthz
```

Non-secret runtime overrides belong in
`~/.config/remixer/orchestrator.env` (for example `REMIXER_HOME`). Do not put
OAuth client secrets, tokens, or API keys in the public repository.

For YouTube discovery and downloads, put the path to a Netscape-format cookie
file in that environment file and protect the file with `chmod 600`. Ensure
Deno is present on the `PATH` used by the user systemd service; yt-dlp uses it
to solve YouTube EJS challenges. Run `doctor --json` to check both prerequisites.

## YouTube OAuth

1. Create/obtain a Google OAuth client and save the client secret JSON at
   `$REMIXER_HOME/youtube_client_secret.json` (default `~/.remixer`).
2. Keep the file private (`chmod 600`).
3. Run:

```sh
cd ~/Code/project-remix
"${ORCH[@]}" youtube-login
"${ORCH[@]}" doctor --json
```

The uploader writes `$REMIXER_HOME/youtube_token.json` with mode `0600`.
Never copy credentials into scripts, settings, the database, command output,
or this repository.

## Configuration commands

```sh
"${ORCH[@]}" --json config list
"${ORCH[@]}" --json config set scripts.dir '"~/Code/project-remix"'
"${ORCH[@]}" --json config set review.auto_approve false
"${ORCH[@]}" --json source --help
"${ORCH[@]}" --json label --help
"${ORCH[@]}" --json recipe --help
```

Configure at least one allowed channel source, one or more labels, and a
recipe before expecting useful output. Keep `review.auto_approve=false` and
`publish.mode="private"` until you have reviewed renders and metadata.

Example configuration (replace the channel URL and wording with sources and
topics you have rights to use):

```sh
"${ORCH[@]}" --json source add 'https://www.youtube.com/@example' --rights permission --proof 'Permission reference'
"${ORCH[@]}" --json label add funny --description 'Clearly humorous moments' --examples '["a playful punchline","an amusing reaction"]'
"${ORCH[@]}" --json recipe add '{"name":"funny-long","labels":["funny"],"min_duration_ms":480000,"max_duration_ms":3600000,"max_clips_per_source":2,"format":"long","topic":null,"language":"en","reuse_sections":false,"allow_rights":["own","permission","free"],"title_template":"{label} moments #{number}","title_number":1,"candidate_sets":4}'
```

### Manual smoke checklist

After installation on a supported host, verify the real environment separately
from the offline suite:

1. Confirm Jev health at `http://127.0.0.1:8765/healthz` and check both user
   systemd units.
2. Add the OAuth client file, run `youtube-login`, then run `doctor --json`.
3. Configure a source, label, and recipe as above; run a dry-run and inspect
   generated output.
4. Review a render and metadata, then explicitly approve one combination.
5. Verify any resulting YouTube upload is private. Never bypass review for this
   smoke check.

For cookie and Deno setup, see [Troubleshooting](troubleshooting.md#youtube-downloads-or-discovery-fail).

## Running and inspecting work

```sh
"${ORCH[@]}" --json status
"${ORCH[@]}" --json jobs
"${ORCH[@]}" --json runs
"${ORCH[@]}" --json events
"${ORCH[@]}" --json tick
"${ORCH[@]}" --json run --stage discover --dry-run
"${ORCH[@]}" --json review
"${ORCH[@]}" --json approve <combination-id>
"${ORCH[@]}" --json reject <combination-id>
"${ORCH[@]}" --json retry <job-id>
"${ORCH[@]}" --json pause
"${ORCH[@]}" --json resume
"${ORCH[@]}" --json cleanup
"${ORCH[@]}" --json doctor
```

Read-only, configuration, and review commands do not take the worker lock.
Only `tick` and `run` drain work. A busy lock is reported without blocking.

### Operator status snapshot

For monitoring an unattended run, use the standalone, read-only status snapshot:

```sh
python3 ~/Code/project-remix/scripts/remixer_status.py
python3 ~/Code/project-remix/scripts/remixer_status.py --json
```

It reads `$REMIXER_HOME/state.db`, worker JSONL logs, and user systemd units;
the JSON option is useful for capturing or processing the same snapshot.

## Logs and tracing

Structured logs use compact schema-v1 JSONL. The orchestrator writes
`$REMIXER_HOME/logs/orchestrator.jsonl`; worker stderr is captured and
normalized into `$REMIXER_HOME/logs/jobs/job-<id>.jsonl` for each job attempt.
Retries append to the same file. Workers themselves only write logs to stderr
and never write shared log files.

Each record has `log_schema_version`, UTC `ts`, `level`, `component`, `event`,
`message`, `trace_id`, `span_id`, `parent_span_id`, `span_name`, `run_id`,
`job_id`, `stage`, bounded `data`, optional `error`, and `duration_ms`.
`span.start`/`span.end` records correlate nested operations. Worker processes
inherit `REMIXER_TRACE_ID`, `REMIXER_PARENT_SPAN_ID`, `REMIXER_RUN_ID`,
`REMIXER_JOB_ID`, `REMIXER_STAGE`, and `REMIXER_LOG_LEVEL`.

Examples:

```sh
"${ORCH[@]}" --json logs --job 42
"${ORCH[@]}" --json logs --trace 0123456789abcdef0123456789abcdef --level error
"${ORCH[@]}" --json logs --run 12 --stage render --since 2026-12-26T00:00:00Z
"${ORCH[@]}" --json events --job 42 --trace 0123456789abcdef0123456789abcdef
```

`logging.level` is `debug`, `info`, `warning`, `error`, or `critical`;
`REMIXER_LOG_LEVEL` overrides the configured value for a process. The
`logging.max_file_bytes` and `logging.backup_count` settings control global-log
rotation. `logging.max_worker_stderr_bytes` bounds each captured worker stderr
stream. `logging.retention_days` removes expired logs for jobs that are not
queued or running; active job logs are preserved. Run `cleanup` to apply
retention, and `doctor --json` checks that the active log file can be opened.

Secrets are redacted from log fields, registered secret values, bearer tokens,
token-like URL query values, and URL userinfo before logging. Never put raw
tokens, authorization headers, cookies, webhook URLs, model request bodies, or
signed media URLs into diagnostics. For manual worker investigation, inspect
the matching job JSONL file; malformed or oversized stderr is normalized and
bounded rather than copied raw.

For a failed job, use `logs --job <id>` to find its trace, then follow
`trace_id` across orchestrator and worker records and compare with
`events --trace <trace-id>`. For an unknown upload outcome, use the last upload
records and persisted events to establish whether YouTube returned a video ID.
Check YouTube directly before retrying; never blindly repeat an uncertain
upload.

## Safety behavior

- Review is required unless `review.auto_approve` is explicitly enabled.
- Uploads start private unless scheduled publishing is configured.
- If an upload outcome is unknown, the orchestrator refuses to retry it
  automatically; check the YouTube account before taking further action.
- Before running `cleanup`, remember that source media retention is
  controlled by `retention.source_days`; analysis artifacts are kept.
