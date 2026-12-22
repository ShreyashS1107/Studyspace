from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based configuration for the StudySpace backend."""

    app_name: str = "studyspace-backend"
    app_env: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    database_url: str = "sqlite:///./data/studyspace.db"
    upload_dir: str = "./data/uploads"
    max_upload_size_bytes: int = 25 * 1024 * 1024  # 25 MB
    max_extracted_chars: int = 2_000_000
    chunk_size_chars: int = 800
    chunk_overlap_chars: int = 120

    # AI Provider settings (server-side only; never expose secrets to clients)
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    ai_timeout_seconds: int = 30
    assistant_max_chunks: int = 6
    assistant_max_context_chars: int = 6000
    assistant_max_history_messages: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def allowed_origins(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


settings = Settings()
