from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session

from app.models import AuditLog


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True
    )
    database_url: str = Field(default="sqlite:///./kural.db", pattern=r"^sqlite:///")


class Settings(DatabaseSettings):
    jwt_secret: SecretStr = Field(min_length=32)
    session_minutes: int = Field(default=60, ge=1, le=720)
    voice_encryption_key: SecretStr | None = None
    voice_key_version: str = "1"
    voice_accept_threshold: float | None = None
    voice_reject_threshold: float | None = None
    model_dir: str = "./models"
    speaker_model_id: str = "speechbrain/spkrec-ecapa-voxceleb"
    speaker_model_revision: str = "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286"
    cpu_threads: int = Field(default=2, ge=1, le=16)
    max_audio_seconds: int = Field(default=20, ge=2, le=60)
    max_audio_bytes: int = Field(default=4000000, ge=1024, le=8000000)
    local_inference_timeout_seconds: float = Field(default=30, gt=0, le=120)
    openrouter_api_key: SecretStr | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    agent_model: str = ""
    chat_path: str = "/chat/completions"
    agent_timeout_seconds: float = Field(default=15, gt=0, le=90)
    max_tool_calls: int = Field(default=5, ge=1, le=20)
    pyannote_api_key: SecretStr | None = None
    pyannote_match_threshold: int = Field(default=70, ge=1, le=100)
    pyannote_timeout_seconds: float = Field(default=15, gt=0, le=45)
    stt_provider: Literal["deepgram", "aws"] = "deepgram"
    tts_provider: Literal["deepgram", "aws"] = "deepgram"
    aws_region: str = Field(default="ap-south-1", pattern=r"^[a-z0-9-]+$")
    aws_transcribe_language_code: str = "en-IN"
    aws_polly_voice_id: str = "Aditi"
    aws_polly_engine: str = "standard"
    deepgram_api_key: SecretStr | None = None
    deepgram_stt_url: str = "wss://api.deepgram.com/v1/listen"
    deepgram_stt_model: str = "nova-3"
    deepgram_language: str = "en"
    deepgram_tts_url: str = "https://api.deepgram.com/v1/speak"
    deepgram_tts_model: str = "aura-2-thalia-en"
    tts_enabled: bool = True
    tts_timeout_seconds: float = Field(default=8, gt=0, le=60)
    stt_timeout_seconds: float = Field(default=12, gt=0, le=60)
    connect_timeout_seconds: float = Field(default=3, gt=0, le=30)
    max_inference_retries: int = Field(default=1, ge=0, le=3)
    tax_bp: int = Field(default=0, ge=0, le=10000)
    pending_action_ttl_seconds: int = Field(default=120, ge=1, le=900)


def database(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 5})

    @event.listens_for(engine, "connect")
    def configure(db: Any, _: Any) -> None:
        db.execute("PRAGMA foreign_keys=ON")

    return engine


@contextmanager
def transaction(engine: Engine, *, write: bool = True) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as db:
        try:
            with db.begin():
                db.execute(text("BEGIN IMMEDIATE" if write else "BEGIN"))
                yield db
        except Exception:
            # SQLite must release the original writer lock before recording a failure.
            events = db.info.get("decisions", [])
            if events:
                with Session(engine) as recovery, recovery.begin():
                    for record in events:
                        if record["outcome"] == "ALLOW":
                            record = {
                                **record,
                                "outcome": "ROLLED_BACK",
                                "reason": "transaction_failed",
                            }
                        recovery.add(AuditLog(**record))
            raise


class Failure(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
