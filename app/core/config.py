from typing import Annotated
from urllib.parse import urlparse
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ADA WhatsApp Gateway"
    app_env: str = "development"
    app_host: str = "0.0.0.0"     
    allow_private_downstream: bool = False
    app_port: int = 8000
    rate_limit_requests: int = 0
    rate_limit_window_seconds: int = 60
    internal_rate_limit_requests: int = 600
    reseller_rate_limit_standard: int = 60
    reseller_rate_limit_premium: int = 300
    ssl_keyfile: str | None = None
    ssl_certfile: str | None = None
    ssl_ca_certs: str | None = None
    ssl_cert_reqs: int = 0

    ada_env: str = "SG"
    ada_base_url_sg: str = "https://bizmsgapi.adaasia.com/prod"
    ada_base_url_id: str = "https://indo.bmpapi.adaasia.com/usermgt"
    ada_media_base_url_sg: str = "https://media.bmpapi.adaasia.sg/whatsapp"
    ada_media_base_url_id: str = "https://media2.bmpapi.adaasia.sg/whatsapp"
    ada_email: str = ""
    ada_password: str = ""
    ada_sender_number: str = ""
    ada_waba_id: str = ""
    ada_token_refresh_seconds: int = 3000
    ada_webhook_secret: str = ""
    field_encryption_key: str | None = None
    sprout_gateway_host: str = ""

    # Legacy URL settings remain accepted for deployments that already define them.
    ada_login_url: str | None = None
    ada_message_url: str | None = None
    ada_status_url: str | None = None
    ada_template_url: str | None = None
    ada_waba_id_url: str | None = None

    admin_api_key: str = "replace-admin-key"
    internal_shared_secret: str = "replace-internal-secret"
    agent_slt_corp_url: str = "https://relay-ai-callcenter.duckdns.org/slt-corp"
    agent_slt_corp_api_key: str | None = None
    agent_slt_corp_key: str = "slt-corp"
    agent_timeout_seconds: float = 30.0
    voice_enabled: bool = False
    voice_provider: str = "google"
    voice_long_audio_bytes: int = 1024 * 1024
    google_application_credentials: str | None = None
    voice_language_codes: Annotated[list[str], NoDecode] = ["en-US", "si-LK", "ta-LK"]
    voice_reply_mode: str = "text"
    voice_tts_format: str = "ogg"
    voice_tts_max_chars: int = 1000
    voice_max_bytes: int = 10 * 1024 * 1024
    voice_max_seconds: int = 120
    voice_timeout_seconds: float = 45.0
    voice_media_ttl_seconds: int = 300
    public_base_url: str | None = None
    voice_hosting: str = "self"

    database_url: str = "sqlite+aiosqlite:///./gateway.db"
    default_session_ttl_minutes: int = 30
    menu_commands: Annotated[list[str], NoDecode] = ["menu", "main menu", "home", "start", "services"]

    @field_validator("menu_commands", mode="before")
    @classmethod
    def parse_menu_commands(cls, value):
        if isinstance(value, str):
            return [x.strip().lower() for x in value.split(",") if x.strip()]
        return value

    @field_validator("voice_language_codes", mode="before")
    @classmethod
    def parse_voice_language_codes(cls, value):
        if isinstance(value, str):
            return [x.strip() for x in value.split(",") if x.strip()]
        return value

    @field_validator("voice_reply_mode")
    @classmethod
    def validate_voice_reply_mode(cls, value):
        if value not in {"text", "voice", "both"}:
            raise ValueError("VOICE_REPLY_MODE must be text, voice, or both")
        return value

    @field_validator("voice_tts_format")
    @classmethod
    def validate_voice_tts_format(cls, value):
        if value not in {"ogg", "mp3"}:
            raise ValueError("VOICE_TTS_FORMAT must be ogg or mp3")
        return value

    @field_validator("voice_provider")
    @classmethod
    def validate_voice_provider(cls, value):
        if value not in {"google", "custom_http", "fake"}:
            raise ValueError("VOICE_PROVIDER must be google, custom_http, or fake")
        return value

    @field_validator("voice_hosting")
    @classmethod
    def validate_voice_hosting(cls, value):
        if value not in {"self", "ada_upload"}:
            raise ValueError("VOICE_HOSTING must be self or ada_upload")
        return value

    @field_validator("ada_env")
    @classmethod
    def validate_ada_env(cls, value):
        value = value.upper()
        if value not in {"SG", "ID"}:
            raise ValueError("ADA_ENV must be SG or ID")
        return value

    @property
    def ada_base_url(self) -> str:
        return (self.ada_base_url_id if self.ada_env == "ID" else self.ada_base_url_sg).rstrip("/")

    @property
    def sprout_base_url(self) -> str:
        return f"https://{self.sprout_gateway_host.strip().rstrip('/')}/whatsapp-gw/api"

    @property
    def ada_media_base_url(self) -> str:
        return (self.ada_media_base_url_id if self.ada_env == "ID" else self.ada_media_base_url_sg).rstrip("/")

    @property
    def ada_token_ttl_seconds(self) -> int:
        return self.ada_token_refresh_seconds

    @property
    def agent_slt_corp_api_base_url(self) -> str:
        parsed = urlparse(self.agent_slt_corp_url)
        return f"{parsed.scheme}://{parsed.netloc}"

    def validate_ada_credentials(self) -> None:
        required = {
            "ADA_EMAIL": self.ada_email,
            "ADA_PASSWORD": self.ada_password,
            "ADA_SENDER_NUMBER": self.ada_sender_number,
            "ADA_WABA_ID": self.ada_waba_id,
            "ADA_WEBHOOK_SECRET": self.ada_webhook_secret,
        }
        missing = [name for name, value in required.items() if not value or value.startswith("replace_")]
        if missing:
            raise RuntimeError("Missing required ADA configuration: " + ", ".join(missing))


settings = Settings()
