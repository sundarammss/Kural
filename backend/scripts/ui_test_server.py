"""Isolated loopback API for Playwright. Never connects to the developer's shop."""

import base64
import os
import secrets
import tempfile
from collections.abc import Callable
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import WebSocket, WebSocketDisconnect

from app import dictation
from app.api import create_app
from app.audio import RATE, Vector
from app.core import Failure, Settings, transaction
from app.diarization import Identification
from app.proposals import Request
from app.voice import Voice
from scripts.seed import seed


class BrowserSpeech:
    """Deterministic doubles for Chromium's synthetic microphone in this test process only."""

    def __init__(self) -> None:
        self.samples = 0
        self.commands = iter(["Rendu tea, oru coffee, moonu vadai", "Email sales"])

    def voiced(self, x: Vector) -> Vector:
        return x

    async def voiceprint(self, audio: Vector) -> str:
        return "fixture"

    async def identify(self, audio: Vector, voiceprint: str) -> Identification:
        self.samples += 1
        return (
            Identification("REJECTED", audio[:0], len(audio) / RATE, "below_threshold")
            if self.samples == 2
            else Identification("VERIFIED", audio, len(audio) / RATE)
        )

    async def transcribe(
        self, audio: Vector, partial: Callable[[str], None] | None = None
    ) -> str:
        result = next(self.commands, None)
        if not result:
            raise Failure(503, "Provider offline")
        return result

    async def interpret(self, employee: str, transcript: str) -> list[Request]:
        if transcript == "Add two litres of milk to stock":
            return [Request(action="add_stock", product="Milk", unit="l", amount="2")]
        if transcript == "Check Kumar credit":
            return [Request(action="get_due", customer="Kumar")]
        if transcript == "What is low?":
            return [Request(action="low_stock")]
        if transcript == "Email sales":
            return [Request(action="export_report")]
        return [
            Request(action="add_item", product=p, quantity=n)
            for p, n in [("tea", 2), ("coffee", 1), ("vadai", 3)]
        ]


free_turns = iter(
    [
        "Two teas, one coffee and three vadai",
        "Add two litres of milk to stock",
        "What is low?",
        "Check Kumar credit",
    ]
)


async def synthetic_relay(ws: WebSocket, service: Voice) -> str:
    await ws.receive_bytes()
    await ws.send_json({"partial": "Two"})
    while True:
        frame = await ws.receive()
        if frame.get("text") == "stop":
            return next(free_turns)
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()


def main() -> None:
    dictation.relay = synthetic_relay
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
                deepgram_api_key="test",
                tts_enabled=False,
                pyannote_api_key="test",
                openrouter_api_key="test",
                agent_model="test",
            )
        )
        doubles = BrowserSpeech()
        app.state.voice.encoder = doubles
        app.state.voice.diarizer = doubles
        app.state.voice.provider = doubles
        app.state.voice.agent = doubles
        with transaction(app.state.engine) as db:
            seed(db, lambda _: "test-counter-123")
        uvicorn.run(
            app, host="127.0.0.1", port=18761, log_level="warning", access_log=False
        )


if __name__ == "__main__":
    main()
