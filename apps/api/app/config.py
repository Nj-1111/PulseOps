from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"
    # Shared secret Alertmanager sends as "Authorization: Bearer ...". Override outside local dev.
    webhook_token: str = "dev-token"
    # Secret an operator sends as "X-Operator-Token" to approve/reject. Override outside dev.
    operator_token: str = "dev-operator"
    # A proposal older than this can no longer be approved (the situation has probably changed).
    approval_ttl_minutes: int = 30
    # approve/reject calls allowed per client IP per minute (0 = no limit).
    actions_rate_limit_per_minute: int = 10
    # How many reverse proxies (the ALB = 1) sit in front of the API; see ratelimit.client_ip.
    trusted_proxy_hops: int = 0


settings = Settings()
