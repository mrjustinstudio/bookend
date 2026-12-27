"""Bookend: listen to audiobooks, read ebooks and comics from your own server."""

from importlib.metadata import PackageNotFoundError, version

# The one place the version is written is pyproject.toml; this reads what was installed.
try:
    __version__ = version("bookend")
except PackageNotFoundError:  # run from a source folder that was never installed
    __version__ = "0.0.0+unknown"
