"""Isolated loopback API for Playwright. Never connects to the developer's shop."""

import base64
import os
import secrets
import tempfile
from pathlib import Path

import numpy as np
import uvicorn
from alembic import command
from alembic.config import Config

from app.api import create_app
from app.audio import Vector
from app.core import Failure, Settings, transaction
from app.proposals import Request
from scripts.seed import seed


class BrowserSpeech:
    """Deterministic doubles for Chromium's synthetic microphone in this test process only."""

    def __init__(self) -> None:
        self.samples = 0
        self.commands = iter(["Rendu tea, oru coffee, moonu vadai", "Email sales"])

    def voiced(self, x: Vector) -> Vector:
        return x

    def embed_voiced(self, x: Vector) -> Vector:
        return self.embed(x)

    def embed(self, x: Vector) -> Vector:
        self.samples += 1
        return np.array([0, 1] if self.samples == 5 else [1, 0], dtype=np.float32)

    async def transcribe(self, audio: Vector) -> str:
        result = next(self.commands, None)
        if not result:
            raise Failure(503, "Provider offline")
        return result

    async def interpret(self, employee: str, transcript: str) -> list[Request]:
        if transcript == "Email sales":
            return [Request(action="export_report")]
        return [
            Request(action="add_item", product=p, quantity=n)
            for p, n in [("tea", 2), ("coffee", 1), ("vadai", 3)]
        ]


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        url = "sqlite:///" + str(Path(directory) / "browser.db")
        os.environ["DATABASE_URL"] = url
        command.upgrade(Config("alembic.ini"), "head")
        app = create_app(
            Settings(
                database_url=url,
                jwt_secret=secrets.token_urlsafe(48),
                tax_bp=0,
                voice_encryption_key=base64.b64encode(secrets.token_bytes(32)).decode(),
                voice_accept_threshold=0.8,
                voice_reject_threshold=0.2,
                smallest_api_key="test",
                pyannote_api_key=None,
                openrouter_api_key="test",
                agent_model="test",
            )
        )
        doubles = BrowserSpeech()
        app.state.voice.encoder = doubles
        app.state.voice.provider = doubles
        app.state.voice.agent = doubles
        with transaction(app.state.engine) as db:
            seed(db, lambda _: "test-counter-123")
        uvicorn.run(
            app, host="127.0.0.1", port=18761, log_level="warning", access_log=False
        )


if __name__ == "__main__":
    main()
