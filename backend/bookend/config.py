from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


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

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bookend.db"


settings = Settings()
