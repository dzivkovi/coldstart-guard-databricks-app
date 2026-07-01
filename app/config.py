from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    backend_mode: str = "mock"
    compatibility_http_200: bool = True

    databricks_host: str = ""
    databricks_token: str = ""
    databricks_endpoint_name: str = ""
    databricks_timeout_seconds: float = 30.0

    retry_after_seconds: int = 60
    mock_sleep_seconds: float = 0.0

    # Faithful Databricks serving-endpoint mock (the /invocations contract Spring Boot
    # actually calls). Default path is NEUTRAL; set the real endpoint path in .env at
    # the office, e.g. SERVING_INVOCATIONS_PATH=/serving-endpoints/<name>/invocations
    serving_invocations_path: str = "/serving-endpoints/mock-agent-endpoint/invocations"
    serving_slow_seconds: float = 5.0
    serving_cold_fail_status: int = 503

    # Stateful scale-to-zero simulation for the mock:cold_start route.
    mock_warmup_seconds: float = 10.0
    mock_idle_reset_seconds: float = 30.0


settings = Settings()
