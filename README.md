# Remixer

Remixer is a local, unattended YouTube remixer. It discovers videos from
configured channels, finds notable sections, composes long videos and Shorts,
renders them with ffmpeg, and uploads them after review.

## Components

- **Orchestrator** (`remix-orchestrator`): owns the SQLite database, queue,
  worker lock, scheduling, review, retries, cleanup, and `doctor`. It invokes
  the workers as subprocesses.
- **Workers**: `remix-video-picker`, `remix-video-parser`,
  `remix-video-generator`, `remix-video-renderer`, and `remix-upload`. They are
  stateless command-line programs that exchange JSON envelopes and artifacts
  under `$REMIXER_HOME`.
- **Jev-Style**: local decision-model service used by parsing and generation.

This public repository contains the installation scripts, systemd unit
templates, and user documentation. The six service source repositories are
private and are cloned by the installer into the same workspace directory.

## Requirements

- Ubuntu or Debian (`apt`) or Arch Linux (`pacman`)
- A user systemd session for the unattended timer (optional via `--no-systemd`)
- Internet access for dependencies, model download, YouTube, and OAuth

The installer installs `git`, `curl`, `ca-certificates`, `ffmpeg`, `tzdata`,
`uv`, Python 3.12, and `jev-style[torch]` as needed.

## Install

Default target directory: `~/Code/project-remix` (override with
`REMIXER_ROOT=/path/to/root`).

Run:

```sh
curl -fsSL https://raw.githubusercontent.com/akalmannakarmi/project-remix/main/install.sh | bash
```

If you already cloned the public repository:

```sh
git clone https://github.com/akalmannakarmi/project-remix.git ~/Code/project-remix
cd ~/Code/project-remix
bash install.sh
```

The public checkout is cloned over SSH first, then HTTPS if SSH access is
unavailable. The one-line bootstrap above remains HTTPS so it works without a
preconfigured checkout.

The installer is safe to re-run. It updates clean checkouts, preserves dirty
checkouts and existing configuration, syncs each service's Python environment,
installs and starts the Jev-Style service, installs the orchestrator systemd
timer, and enables the timer by default.

## After installation

1. Put your Google OAuth client file at
   `$REMIXER_HOME/youtube_client_secret.json` (default `~/.remixer`).
2. Run `remix-orchestrator youtube-login` and follow the browser/device flow.
3. Configure at least one source, label, and recipe.
4. Run `remix-orchestrator doctor --json` and resolve reported problems.

Review is required by default. Uploads start private unless you explicitly
configure scheduled publishing.

## Documentation

- [Installation](docs/installation.md)
- [Operations](docs/operations.md)
- [Troubleshooting](docs/troubleshooting.md)

Run the complete offline verification suite from this checkout with:

```sh
bash tests/run-all.sh
```
