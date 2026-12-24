# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Features
- The `ghostfile` npm CLI moved to its own repository, https://github.com/synapsync/ghostfile
- New `ghostfile` npm CLI (`packages/cli`): local `read`/`clean` with JSON output (including the list of removed fields) and a skill for AI agents; downloads a checksum-pinned ffmpeg for videos when the system has none. Not published yet
- The web and the npm CLI share `rules.json`, a CI parity test compares their results, and `ghostfile` is published to npm automatically
- **Breaking:** the Python CLI (`assets-metadata-remover`) was removed; use the `ghostfile` npm CLI. `metadata-remover-core` is now a library only, without `cli`, `formatters` or `collect_files`
- Clean several files at once from the web UI (up to 20), downloaded together as a ZIP built in the browser
- **Breaking:** `POST /api/v1/clean` now returns the cleaned file itself instead of a ZIP with `report.json`; the figures stay in the `X-*` headers
- Local file preview, a plain-language summary of what a file reveals (where, when, with what, who) and one-click cleaning shortcuts
- The product is now called **Ghostfile** (web, API title and docs). Package and module names are unchanged
- Internal usage tracker (SQLite): IP, country, file name/type/size and outcome per request, with a retention window and a `stats` report/CSV export
- Cloudflare Tunnel service (`cloudflared` profile) and deployment guide; the web now listens on port 8431
- New `POST /api/v1/analyze` endpoint and web UI step: inspect a file's metadata first, then choose to clean it
- Choose what to remove: `analyze` labels each field with a group (location, device, dates, author, software, description, thumbnail, other) and `clean` accepts a `remove` form field with those groups. The web UI shows a checkbox per group. Selecting every group still does a full strip. Videos keep unselected tags on a best-effort basis (the muxer may drop some)

### Security
- ffmpeg/ffprobe only open local files and the supported container formats
- nginx: security headers on every route, per-IP request and connection limits, method allow-list, hidden files blocked, tighter timeouts
- Client IP comes from Cloudflare (`CF-Connecting-IP`) and is validated before use
- `/healthz` no longer reveals versions or installed tools; API docs are off by default
- Images rebuilt on current bases (nginx 1.30, patched Debian) without pip/setuptools/uv or unused nginx modules

### Bug Fixes
- PNG print resolution is no longer reported as metadata (removing only "other" used to fail verification)
- WMV files no longer report the muxer's 1970 `creation_time` placeholder as leftover metadata
- The API rate limit can no longer be bypassed with a forged `X-Forwarded-For` header
- Uploading a file named `input.<ext>` no longer fails with a server error
- Cleaned images keep their `Orientation` tag, so they no longer appear rotated
- Cleaned videos keep all video and audio tracks (and all subtitles in MKV/WebM)
- Removed BMP from the supported formats: `exiftool` cannot write it
- Turnstile can be enabled in Docker with `API_NETWORK_INTERNAL=false`; an unreachable verification service now returns `503` instead of `403`
- The API limits concurrency before reading uploads and frees temporary files earlier, so large files stay within the container memory
- The API no longer blocks its event loop while inspecting and packaging files
- Releases are published only after CI passes
- Orphaned temporary directories are now removed periodically, not only at startup
- `--verify` no longer reports false residual metadata on cleaned JPEGs
- `read` and `--verify` no longer treat container/encoding tags (`EncodingProcess`, `YCbCrSubSampling`, `YCbCrPositioning`, `ExifVersion`, `ComponentsConfiguration`) as removable metadata
- `clean` now rejects an output directory equal to the input instead of exiting successfully without doing anything
- Video cleaning also strips the ffmpeg `encoder` tag via `-bitexact`
- CLI now returns meaningful exit codes: `1` when files fail, `2` for invalid input or when everything is skipped due to missing tools

### Other
- Added the missing MIT `LICENSE`
- Added a pytest suite (unit + end-to-end) and wired it into CI
- `make test` now runs pytest

## v1.5.0 (2026-06-14)

### Features
- Added GPS location extraction with consolidated coordinates in decimal format
- Display Google Maps link for photos with GPS data
- Enhanced `read` command output with location summary
- Added `location` field to JSON output with latitude, longitude, and maps link

## v1.4.0 (2026-06-14)

### Features
- Improved README with badges, multi-platform installations, and real output examples
- Added comprehensive changelog
- Enhanced documentation with quick start guide

## v1.3.0 (2026-06-14)

### Features
- Added `--report` flag to `clean` command to show metadata removal tables
- Added total metadata fields removed count in summary

### Bug Fixes
- Filter out `_original` backup files from directory scans

## v1.2.0 (2026-06-14)

### Features
- Added `read` command to display metadata from files
- Support for table and JSON output formats
- Graceful handling of missing tools

## v1.1.0 (2026-06-14)

### Features
- Refactored to subcommand architecture (`read` and `clean`)
- Extracted shared utilities to separate module

## v1.0.0 (2026-06-14)

### Features
- Initial release
- Remove metadata from images and videos recursively
- Support for exiftool and ffmpeg
