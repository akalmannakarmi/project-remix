# Troubleshooting

## Unsupported distribution

The installer supports Ubuntu/Debian (`apt`) and Arch Linux (`pacman`). On
other distributions it exits with a message instead of guessing. Run the
manual steps from [Installation](installation.md) with your package manager,
or use a supported distro.

## Package installation or sudo fails

The installer uses `sudo` when not running as root. Make sure your user can
run `sudo`, or run the installer as root with the intended user environment
(especially `HOME`). If packages are already present, you can skip the OS
package step with `--no-system-deps`.

## `systemctl --user` is unavailable

On containers, minimal servers, or sessions without a user bus, systemd
operations fail. Re-run setup with `--no-systemd` to skip unit installation
and start the commands manually:

```sh
jev-style serve --release 0.8b-v3 --backend torch --device cpu --host 127.0.0.1 --port 8765
uv run --quiet --project ~/Code/project-remix/remix-orchestrator remix-orchestrator tick
```

On a normal host, check `echo "$XDG_RUNTIME_DIR"` and
`systemctl --user status`.

## Private repository clone fails

The six service repositories are private. Verify access from the same user
that runs the installer:

```sh
ssh -T git@github.com
gh auth status
```

The public checkout and private service repos try SSH non-interactively first,
then HTTPS without prompts. The one-line installer script itself is fetched
over HTTPS. If you use a custom service-repository base URL, set
`REMIXER_GIT_BASE`. Ensure there are no leftover partial directories; rerunning
setup resumes cloning missing repositories and skips existing dirty ones.

To check the public repository workflow without contacting GitHub, run
`bash tests/test-install-ssh-preference.sh`; it uses a local bare Git fixture
and verifies SSH is attempted before HTTPS fallback.

## `uv` or Python 3.12 is missing

The installer adds `$HOME/.local/bin` to the current process and installs
Python 3.12 through `uv`. If you use a non-standard location, set
`REMIXER_UV_BIN` or ensure the `uv` binary is on `PATH`, then re-run setup.

## Jev-Style service is not healthy

Check:

```sh
systemctl --user status jev-style.service
journalctl --user -u jev-style.service -n 100
curl -fsS http://127.0.0.1:8765/healthz
```

First start may download model weights; ensure network and disk space meet
the requirements. The orchestrator defaults to
`http://127.0.0.1:8765` and model `jev-style-0.8b-decision-v3`. If you change
the port or model, update orchestrator settings with `config set`.

## `remix-orchestrator doctor` reports problems

Run:

```sh
ORCH=(uv run --quiet --project "$HOME/Code/project-remix/remix-orchestrator" remix-orchestrator)
"${ORCH[@]}" --json doctor
```

Common findings:

- `uploader_auth` failed — place `youtube_client_secret.json` in
  `$REMIXER_HOME` and run `youtube-login`.
- `free_space` below minimum — free disk space or adjust `doctor.min_free_gb`.
- `scripts_dir` or worker project missing — re-run the installer or set
  `scripts.dir` to the actual workspace directory.
- `worker_lock` held — another `tick`/`run` is active; wait or inspect running
  jobs.
- `database_migrations` incomplete — run an orchestrator command that
  initializes the database, or inspect `$REMIXER_HOME/state.db`.

## OAuth or upload failures

- Confirm `$REMIXER_HOME/youtube_client_secret.json` and
  `youtube_token.json` have restrictive permissions and belong to the same
  user running the orchestrator.
- Re-run `youtube-login` if authentication expired.
- Do not retry uploads whose outcome is unknown; inspect YouTube directly
  first.

## Media or tool failures

`ffmpeg` and `ffprobe` are installed via the distro package manager. Check
`ffmpeg -version` and `ffprobe -version`. YouTube downloads can also fail
because of network restrictions or upstream changes; check the orchestrator
job logs under `$REMIXER_HOME/logs/` and rerun the stage after fixing access.

For a failed stage, inspect `remix-orchestrator logs --job <id>` and compare
the worker stderr records in `$REMIXER_HOME/logs/jobs/job-<id>.jsonl` with
orchestrator records sharing the same `trace_id`. Captured worker stderr is
structured JSONL; malformed lines are wrapped and oversized output is capped.
For an unknown upload outcome, inspect the upload error/event records and
verify the YouTube account before any retry.

## YouTube downloads or discovery fail

Check that `REMIXER_YTDLP_COOKIES_FILE` points to a readable Netscape-format
cookie export and that the file is protected with `chmod 600`. Do not paste its
contents, tokens, or authenticated URLs into logs or support requests. Check
that Deno is installed and available on the `PATH` of the systemd user service;
yt-dlp uses Deno for its EJS challenge solver. Run `remix-orchestrator doctor
--json` and inspect the `ytdlp_cookies` and `ytdlp_js_runtime` checks. Renderer
and picker dependency syncs install `yt-dlp[default]`.

## Timer is installed but not firing

Check:

```sh
systemctl --user list-timers --all
systemctl --user status remix-orchestrator-tick.timer
journalctl --user -u remix-orchestrator-tick.service
```

The timer is hourly and persistent. For unattended operation after logout,
enable lingering (`loginctl enable-linger "$USER"`). You can trigger one tick
manually with `systemctl --user start remix-orchestrator-tick.service`.
