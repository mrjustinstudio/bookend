import re
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# One piece of a URL base: letters, digits and - . _ ~ (nothing a browser
# would change or a proxy would read differently).
_PIECE = re.compile(r"[A-Za-z0-9._~-]+")


def tidy_url_base(value: str) -> str:
    """A URL base as Bookend keeps it: empty for the root, else like /bookend
    (one slash in front, none at the end). bookend, /bookend/ and /bookend all
    come out as /bookend, and a lone / as the root."""
    pieces = [p for p in str(value or "").strip().split("/") if p]
    for piece in pieces:
        if piece in (".", "..") or not _PIECE.fullmatch(piece):
            raise ValueError(
                "BOOKEND_URL_BASE should be a path like /bookend: letters, digits and - . _ ~ only."
            )
    # /api would be taken for Bookend's own routes when asked on the port
    # (the container's health check asks for /api/health there).
    if pieces and pieces[0].lower() == "api":
        raise ValueError("BOOKEND_URL_BASE can't start with /api: pick another name, like /bookend.")
    return "/" + "/".join(pieces) if pieces else ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BOOKEND_", env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    host: str = "0.0.0.0"  # noqa: S104 - inside its container; the port is what gets published
    port: int = 7990
    log_level: str = "INFO"
    # Reverse proxies whose X-Forwarded-For / -Proto headers are believed
    # (comma-separated, or "*"). Behind one, this is what gives the sign-in
    # limit the visitor's real address and marks the session cookie Secure
    # over HTTPS. A proxy in front of a Docker container usually connects
    # from the bridge network (172.16.0.0/12).
    trusted_proxies: str = "127.0.0.1"
    # Audiobookshelf, as Bookend reaches it from where it runs (the home
    # network). Everyone signs in with their Audiobookshelf account.
    abs_url: str = "http://127.0.0.1:13378"
    # Kavita, for comics, as Bookend reaches it. Its key is pasted on the
    # Connections page.
    kavita_url: str = "http://127.0.0.1:5000"
    # Bindarr, whose lists can feed automatic collections (optional; its key
    # is pasted on the Connections page).
    bindarr_url: str = ""
    # A device nobody has used for this many days is signed out. Audiobookshelf's
    # own sign-in key runs out 30 days after its last use, so longer wouldn't help.
    session_idle_days: int = 30
    # Where Bookend sits on its address when a reverse proxy serves it under a
    # path (https://example.com/bookend): "/bookend". Empty, the default, is
    # the root. The proxy may pass the path on or take it off; Bookend answers
    # either way, and still answers on its own port without it.
    url_base: str = ""

    @field_validator("url_base")
    @classmethod
    def _tidy_url_base(cls, value: str) -> str:
        return tidy_url_base(value)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bookend.db"


settings = Settings()
