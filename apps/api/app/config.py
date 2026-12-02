from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"


settings = Settings()
