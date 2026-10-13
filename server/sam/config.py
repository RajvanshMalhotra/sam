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
    fake_transcript: str = ""  # dev only: what FakeStt "hears" when no Gnani key is set
    gnani_api_key: str = ""     # one key for Prisma STT and Timbre TTS; empty → stand-ins
    gnani_daily_call_limit: int = 150  # hard cap: our Gnani credit is small
    gnani_usage_log: str = "var/gnani_usage.jsonl"
    stt_language: str = "en-IN"  # Prisma en-IN takes Hindi–English mixed speech, writes Latin script
    tts_voice: str = "Falak"     # picked by ear from the Timbre catalog (2026-10-13)
    tts_language: str = "hi-en"
    tts_cache_dir: str = "var/tts_cache"
    corridor_km: float = 50.0
    firecrawl_api_key: str = ""  # web search; empty → Sam says search is unavailable
