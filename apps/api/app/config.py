from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"
    # Shared secret Alertmanager sends as "Authorization: Bearer ...". Override outside local dev.
    webhook_token: str = "dev-token"


settings = Settings()
