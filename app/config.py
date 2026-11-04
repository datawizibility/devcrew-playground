from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://smartap:smartap@localhost:5432/smartap"
    database_url_test: str = "postgresql+asyncpg://smartap:smartap@localhost:5432/smartap_test"
    jwt_secret: str = "dev-secret-change-me-32-character-key!"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    environment: str = "dev"

    storage_backend: str = "local"
    storage_local_dir: str = "storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "smartap-documents"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "ap-south-1"

    llm_provider: str = "mock"
    llm_model: str = "gemini-2.0-flash"
    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str | None = None


settings = Settings()
