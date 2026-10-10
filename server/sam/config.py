from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SAM_", env_file=".env", extra="ignore")

    access_token: str = ""  # required: 16+ chars; the server refuses to start without it
    database_url: str = ""  # empty → in-memory trip store (dev/tests)
    google_maps_api_key: str = ""
    llm_base_url: str = "http://localhost:8000/v1"
    llm_api_key: str = "not-needed"
    llm_model: str = "model"
    use_echo_llm: bool = False
    fake_transcript: str = ""  # dev only: what FakeStt "hears" until Prisma is wired
    corridor_km: float = 50.0
