# Roadmap: where Bookend runs

**Today:** a Docker image for amd64 and arm64 (`ghcr.io/mrjustinstudio/bookend`), which covers
Linux servers, Raspberry Pi, Synology, Unraid, TrueNAS SCALE and QNAP. Everything below is
planned, not built. The goal is the same systems as Radarr: Windows, macOS, Linux, Docker, NAS
boxes and FreeBSD.

## What every package has to carry

- A Python server (FastAPI, run by uvicorn), needing Python 3.11 or newer.
- The website, built once into plain files (`bookend/static`) that the server sends. It's already
  inside the Python package, so no system needs Node.
- SQLite for its database (part of Python), and a data folder for the database, logs and pictures.
- Packages with native code that must match each system and processor: Pillow (pictures),
  pydantic-core (Rust), and from `uvicorn[standard]`: httptools, websockets, watchfiles, and uvloop
  (not on Windows; uvicorn runs without it).
- No other programs (no ffmpeg, no database server). It talks to Audiobookshelf and Kavita over
  the network.

## Systems

| System | Package | Status | Hard part |
| --- | --- | --- | --- |
| Docker (any Linux, Raspberry Pi) | Image for amd64 and arm64 on GitHub's registry | Available | |
| Synology | The Docker image in Container Manager (Project + compose) | Available | A native package (SPK) means building Python and every native package per Synology processor |
| Unraid | A Community Applications template pointing at the image | Planned | Community Applications reviews new templates |
| TrueNAS SCALE | A Custom App (paste the compose file) today; later the TrueNAS apps catalog | Custom App works | The catalog's review and folder format |
| Windows 10 and 11 | An installer (.exe) that sets Bookend up as a Windows service with a tray icon, and a portable zip | Planned | Unsigned (below), so SmartScreen warns |
| macOS (Apple silicon and Intel) | A signed, notarized app that runs in the background with a menu-bar icon | Planned | Signing every bundled library and notarizing |
| Linux without Docker | A tarball per processor (x64, arm64) with a systemd service file; later .deb and AUR | Planned | Building on the oldest supported Linux so it runs everywhere |
| pip / pipx | `pipx install` from PyPI | Planned | The PyPI name |
| FreeBSD 14 and newer | An install script and rc.d service file; later a port | Planned | PyPI has no FreeBSD builds of pydantic-core, Pillow and uvloop, so they compile |
| QNAP, Kubernetes, others | QNAP: the image in Container Station. Kubernetes: a Helm chart | By request | Each catalog's own rules |

## What Bookend needs before native builds

Docker needs none of these; every native package needs all of them.

1. A data folder that suits each system when `BOOKEND_DATA_DIR` isn't set: `%ProgramData%\Bookend`
   on Windows, `~/Library/Application Support/Bookend` on macOS, `/var/lib/bookend` for a Linux or
   FreeBSD service, `~/.local/share/bookend` for a user install. Today it's `./data`.
2. Settings read from a file in the data folder (`bookend.env`), because services don't start in a
   known folder.
3. Command-line options: `--data-dir`, `--port`, `--version`, and `--open` (open the browser once
   it's ready).
4. A clean stop when the service manager asks (Windows service, launchd, systemd, rc.d), so SQLite
   is never left half-written.
5. A "new version available" line for admins, because native installs don't update the way a
   Docker image tag does.

## Order

1. Docker image, published by the release workflow (done).
2. NAS listings: the Unraid template, then a TrueNAS apps catalog entry.
3. The list above, with tests, plus a wheel on PyPI.
4. Windows installer.
5. macOS app.
6. Linux tarballs and a systemd unit; .deb and AUR when someone asks.
7. FreeBSD: the install script and rc.d file first, tested in a FreeBSD VM in CI.
8. Synology SPK, QNAP, Helm: by request.

## How the builds would run

- On GitHub Actions, started by a release tag.
- Each kind of machine builds its own package (PyInstaller can't build for another system):
  Windows, macOS, Linux (x64 and arm64), FreeBSD (a VM inside a Linux runner).
- Each build starts the packaged Bookend and checks `/api/system/health` before it's published,
  the same check the Docker image gets.
- Signing secrets (Apple's Developer ID) live in GitHub's encrypted secrets, never in the repo.

## Windows builds will be unsigned

Windows code-signing certificates cost money every year, so Windows builds will ship unsigned:

- Each release will have a free installer (.exe) and a portable zip, built by GitHub's Windows
  runners from the tagged source, with their SHA-256 checksums listed.
- Windows SmartScreen warns about unsigned apps at first. To install anyway:
  1. When Windows says "Windows protected your PC", click **More info**.
  2. Check the app name is Bookend, then click **Run anyway**.
  3. If the browser marks the download as unsafe, open its download list and choose **Keep**.
- Signing can be added later without changing the packages.

## Phone and TV apps

The iPhone, Android and Apple TV apps are in testing. They join this repository when they're
released.

## Not decided yet

1. Whether the Windows and macOS apps run in the background with a tray or menu-bar icon (like
   Radarr), or only while open.
2. The PyPI name, if `bookend` is taken.
