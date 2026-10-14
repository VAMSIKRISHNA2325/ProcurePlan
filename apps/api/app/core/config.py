from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://procureplan:local-only-change-me@127.0.0.1:55432/procureplan_dev"
    app_origin: str = "http://localhost:3140"
    environment: str = "development"
    session_hours: int = 12
    upload_dir: Path = Path(".runtime/uploads")
    max_upload_bytes: int = 25 * 1024 * 1024
    maintenance: bool = False

    @property
    def secure_cookies(self) -> bool:
        return self.app_origin.startswith("https://")


settings = Settings()
