# Installation

## Supported systems

Remixer's installer supports:

- **Ubuntu / Debian** using `apt`
- **Arch Linux** using `pacman`

Other distributions fail with a clear message. You can still run the
individual steps manually on another system; see the service repositories and
the commands below.

YouTube discovery and downloads require a Netscape-format cookies file
configured with `REMIXER_YTDLP_COOKIES_FILE` (protect it with mode `0600`) and
Deno on the service `PATH` for yt-dlp's EJS challenge solver. The renderer and
picker install this support through `yt-dlp[default]` when dependencies are
synced with `uv sync --frozen`.

## One-line bootstrap

```sh
curl -fsSL https://raw.githubusercontent.com/akalmannakarmi/project-remix/main/install.sh | bash
```

Environment overrides:

| Variable | Default | Purpose |
|---|---|---|
| `REMIXER_ROOT` | `$HOME/Code/project-remix` | Workspace checkout and install directory |
| `REMIXER_REPO_URL` | public repository URL | Override the public repository clone URL |
| `REMIXER_GIT_BASE` | derived from root `origin` | Base URL/directory for private service repositories |
| `REMIXER_GIT_PROTOCOL` | auto-detect | `ssh` or `https` for private service clones |

Useful `scripts/setup.sh` flags:

- `--no-system-deps` — skip OS package installation
- `--no-systemd` — skip systemd unit installation and service management
- `--no-timer` — install/start Jev, but do not enable the orchestrator timer
- `--no-jev` — skip Jev-Style installation
- `--prefetch` — pre-download the Jev decision model
- `--skip-sync` — skip per-repository `uv sync`

## What the installer does

1. Detects the distro and installs system packages: `git`, `curl`,
   `ca-certificates`, `ffmpeg`, and `tzdata`.
2. Installs `uv` if missing and installs Python 3.12 through `uv`.
3. Clones or updates the six private service repositories under
   `$REMIXER_ROOT`:
   `remix-orchestrator`, `remix-video-picker`, `remix-video-parser`,
   `remix-video-generator`, `remix-video-renderer`, `remix-upload`.
   Existing dirty checkouts are never reset.
4. Runs `uv sync --frozen` in each repository. The parser syncs with
   `--extra extras` (yt-dlp, faster-whisper, PySceneDetect); the generator
   syncs with `--extra embed` (sentence-transformers).
5. Creates `$REMIXER_HOME` (default `~/.remixer`) and, if absent,
   `~/.config/remixer/orchestrator.env`. Existing environment files are kept.
6. Sets orchestrator `scripts.dir` and `scripts.uv` to the installed absolute
   paths.
7. Installs `jev-style[torch]` if missing and renders systemd user units with
   the actual install paths.
8. Reloads systemd, enables and starts `jev-style.service`, and enables and
   starts `remix-orchestrator-tick.timer` (unless disabled by a flag).

## Private repository access

The six service repositories are cloned over Git. Access must be available for
the account running the installer:

- **SSH**: a key with access to the private repositories and GitHub in
  `known_hosts`; or
- **HTTPS with GitHub CLI/token**: `gh auth login` completed, or a credential
  helper/token configured for GitHub.

The public repository and each private service repository try SSH first
(non-interactively), then HTTPS without prompting. The public one-line
bootstrap itself is fetched over HTTPS. If clone authentication fails, setup
stops with instructions instead of hanging.

## Systemd user session

The installer uses `systemctl --user`. On containers or systems without a
user manager, pass `--no-systemd` and run commands manually. On a normal
desktop/server, you may enable lingering so user services continue after
logout (this may require administrator approval):

```sh
loginctl enable-linger "$USER"
```

## Updating

Re-run the installer. Clean service checkouts are fast-forwarded, dependencies
are re-synced, and systemd units are re-rendered. Local edits, existing
environment files, OAuth client files, and tokens are preserved.

## Uninstall

To disable and remove only Remixer's user systemd unit files:

```sh
bash "$HOME/Code/project-remix/scripts/systemd.sh" uninstall
```

This does not delete service checkouts, runtime data, OAuth files, or tokens.
Review those paths and remove them manually only if you intend to discard them.

## Offline verification

From the public checkout, run:

```sh
bash tests/run-all.sh
```

This runs shell syntax checks, the offline fixture tests, and repository hygiene
checks. It does not contact GitHub, YouTube, or the Jev model service.
