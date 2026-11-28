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
    # Evon thinks before each turn's answer, up to this many tokens; 0 = no thinking. On 66 real-style conversation
    # turns: 84% right with 256 vs 75% without; first sentence 2.2 s vs 0.9 s for one user (2026-10-17, convo eval)
    llm_thinking_budget: int = 0
    # while the turn thinks, a quick call guesses the lookups and starts them. Off: on the conversation eval only
    # about 1 guess in 3 was what Evon then asked for, no gain showed in the median, and each miss costs a Maps call
    early_lookups: bool = False
    fake_transcript: str = ""  # dev only: what FakeStt "hears" when no Gnani key is set
    gnani_api_key: str = ""     # one key for Prisma STT and Timbre TTS; empty → stand-ins
    gnani_daily_call_limit: int = 1000  # runaway guard: ~₹0.18 a call, 5k credits (2026-10-13) → ≥27 days at the cap
    gnani_usage_log: str = "var/gnani_usage.jsonl"
    stt_language: str = "en-IN"  # Prisma en-IN takes Hindi–English mixed speech, writes Latin script
    tts_voice: str = "Falak"     # picked by ear from the Timbre catalog (2026-10-13)
    tts_language: str = "hi-en"
    tts_cache_dir: str = "var/tts_cache"
    corridor_km: float = 50.0
    memory_enabled: bool = False      # long-term memory (Mem0); needs the embedding server below
    embed_base_url: str = "http://localhost:8001/v1"
    embed_model: str = "BAAI/bge-m3"  # multilingual: Hindi, Hinglish and English in one space
    embed_dims: int = 1024
    memory_path: str = "var/memory"
    triplog_key: str = ""   # hex; enables the tamper-evident trip-event log. Keep it out of the data folder.
    triplog_dir: str = "var/triplog"
    log_tools: bool = False  # testing only: logs every tool call with its arguments (conversation content)
    oww_python: str = ""  # openWakeWord's venv python on the HPC; with oww_dir, enables "Teach Sam your voice"
    oww_dir: str = ""     # $SAM_LARGE/oww: hey_sam_model/, background/road, validation_set_features.npy
    wake_dir: str = "var/wake"
    shopping_dir: str = "var/shopping"  # shopping lists kept while driving, one file per account
    guardian_scale: float = 1.0   # demo only: 0.025 makes the 2 h break nudge come after 3 minutes of driving
    taste_dir: str = "var/taste"        # songs their music app played, by time of day and company, one file per account
    pickups_dir: str = "var/pickups"    # places saved as someone's pickup ("ye Priya ka ghar hai"), one file per account
    voices_dir: str = "var/voices"   # cloned voices people added, and what was said in them
    laya_url: str = ""    # Laya tool-hint service (infra/hpc/laya/serve.py); empty → no hint, Evon alone
    eou_model_dir: str = ""  # the fine-tuned end-of-turn model (model.onnx, tokenizer.json); empty → the word rule only
    open_model_dir: str = ""  # open-request classifiers, comma-separated dirs (model.onnx, tokenizer.json); empty → Evon decides when to ask
    swiggy_token_path: str = "var/swiggy_token.json"  # from scripts/swiggy_login.py; missing → food search uses Maps
    zomato_token_path: str = "var/zomato_token.json"  # from scripts/swiggy_login.py --zomato; missing → no food orders
    firecrawl_api_key: str = ""  # web search; empty → Sam says search is unavailable
    # WhatsApp to the driver's own number, sent by the server (sam/whatsapp.py): "twilio" or "meta"; "phone" = the
    # phone opens it in its own WhatsApp for one tap on Send (messages for other people always go that way).
    # Meta refuses an unverified business ("Account restricted", 2026-10-20); Twilio's sandbox doesn't.
    whatsapp_provider: str = "phone"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = "+14155238886"   # the sandbox, until a number of their own
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_to: str = ""        # the driver's number with country code, e.g. 9198xxxxxxxx
    # Telegram to the driver's own chat, from Sam's bot (sam/telegram.py): the token from @BotFather, and the chat id
    # that `python -m sam.telegram` prints once they've sent the bot /start
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
