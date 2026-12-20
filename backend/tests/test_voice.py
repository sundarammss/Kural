"""Real HTTP, SQLite, Cedar and crypto. Model doubles except the opt-in CPU check."""

import base64
import io
import os
import time
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import numpy as np
import pytest
import soundfile as sf
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

from app import speech
from app.api import create_app
from app.core import Failure, Settings

ROOT = "/api/v1"
PROFILE = ROOT + "/me/voice-profile"
COMMAND = ROOT + "/voice/commands"
TEST = ROOT + "/me/voice-test"
LOGIN = {"shop_code": "tea", "username": "owner", "password": "test-password-123"}


def config():
    return Settings(
        jwt_secret="s" * 48,
        voice_encryption_key=base64.b64encode(os.urandom(32)).decode(),
        voice_accept_threshold=0.7,
        voice_reject_threshold=0.2,
        openrouter_api_key="dummy",
        smallest_api_key="pulse-test",
        smallest_stt_url="wss://example.invalid/live",
        smallest_model="pulse",
        smallest_language="en",
        max_inference_retries=0,
    )


def wav(n):
    buf = io.BytesIO()
    sf.write(buf, np.sin(np.arange(n) * 0.1) * 0.3, 16000, format="WAV")
    return buf.getvalue()


def files(*clips):
    return [("audio", ("clip.wav", c, "audio/wav")) for c in clips]


class Encoder:
    def voiced(self, x):
        return x

    def embed_voiced(self, x):
        return self.embed(x)

    def embed(self, x):
        return np.array([0, 1] if len(x) == 18000 else [1, 0], dtype=np.float32)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'voice.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    app = create_app(config())
    app.state.voice.encoder = Encoder()
    with TestClient(app) as c:
        employee = c.post(
            ROOT + "/shops", json={**LOGIN, "shop_name": "Tea Stall"}
        ).json()["id"]
        token = c.post(ROOT + "/auth/login", json=LOGIN).json()["access_token"]
        c.headers.update({"Authorization": "Bearer " + token})
        yield c, employee
    app.state.engine.dispose()


def grant(c, employee):
    return c.post(
        ROOT + "/auth/step-up",
        json={
            "password": LOGIN["password"],
            "action": "ManageVoice",
            "resource_id": employee,
        },
    ).json()["grant_id"]


def enroll(c, employee):
    headers = {
        "X-Grant-ID": grant(c, employee),
        "X-Confirm": "yes",
        "X-Enrollment-Consent": "yes",
    }
    samples = files(wav(48000), wav(48001), wav(48002))
    r = c.post(PROFILE, headers=headers, files=samples)
    assert r.status_code == 200, r.text
    assert c.post(PROFILE, headers=headers, files=samples).status_code == 403


def test_lifecycle(client):
    c, e = client
    enroll(c, e)
    assert c.get(PROFILE).json()["enrolled"]
    for clip in (b"", b"bad", wav(900), wav(48000)):
        assert c.post(TEST, files=files(clip)).status_code == 422
    assert c.post(TEST, files=files(wav(17000))).json()["state"] == "VERIFIED"
    s = c.app.state.voice.s
    s.voice_encryption_key = config().voice_encryption_key
    assert c.post(TEST, files=files(wav(17000))).status_code == 409
    s.voice_key_version = "2"
    assert c.post(TEST, files=files(wav(17000))).status_code == 409
    enroll(c, e)
    assert c.request(
        "DELETE", PROFILE, json={"grant_id": grant(c, e), "confirm": True}
    ).json() == {"enrolled": False}
    assert c.post(TEST, files=files(wav(17000))).status_code == 409


def test_gate(client):
    c, e = client
    v = c.app.state.voice
    v.provider = AsyncMock()
    v.provider.transcribe.return_value = "two teas"
    enroll(c, e)
    assert c.post(COMMAND, files=files(wav(17000))).status_code == 422
    c.post(ROOT + "/shifts")
    for n, state in [(18000, "REJECTED"), (48000, "ERROR"), (17000, "COMPLETED")]:
        uid = str(uuid4())
        headers = {"X-Command-ID": uid, "X-Transcription-Consent": "yes"}
        r = c.post(COMMAND, files=files(wav(n)), headers=headers)
        assert r.status_code == 202, r.text
        for _ in range(100):
            result = c.get(COMMAND + "/" + uid).json()
            if result["state"] == state:
                break
            time.sleep(0.03)
        assert result["state"] == state, result
        if state != "COMPLETED":
            v.provider.transcribe.assert_not_awaited()
    assert result["transcript"] == "two teas"
    assert c.post(COMMAND, files=files(wav(17000)), headers=headers).status_code == 409
    v.provider.transcribe.assert_awaited_once()
    token = c.post(ROOT + "/auth/login", json=LOGIN).json()["access_token"]
    assert (
        c.get(
            COMMAND + "/" + uid, headers={"Authorization": "Bearer " + token}
        ).status_code
        == 404
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 504])
async def test_provider_failure(status, monkeypatch):
    async def fail(*args, **kwargs):
        if status == 504:
            raise TimeoutError
        raise InvalidStatus(Response(status, "limited", Headers()))

    monkeypatch.setattr(speech, "connect", fail)
    with pytest.raises(Failure) as exc:
        await speech.SmallestAI(config()).transcribe(np.zeros(16000))
    assert exc.value.status == status


def test_binding():
    s = config()
    a = speech.Binding("shop", "a", "model", "1")
    encrypted = speech.enroll(s, Encoder(), a, [wav(n) for n in range(48000, 48003)])
    with pytest.raises(Failure):
        speech.verify(
            s,
            Encoder(),
            speech.Binding("shop", "b", "model", "1"),
            encrypted,
            wav(17000),
        )
    assert speech.classify(0.5, 0.2, 0.7) == "REPEAT"
    s.voice_encryption_key = None
    with pytest.raises(Failure):
        speech.key(s)


@pytest.mark.skipif(
    not os.getenv("M0_PUBLIC_FIXTURES")
    or not Path("models/probes/fsdd/jackson4.wav").exists(),
    reason="local public speech fixtures required",
)
def test_cpu():
    s = config()
    s.voice_reject_threshold = 0.39613
    s.voice_accept_threshold = 0.64235
    engine = speech.load(s)
    binding = speech.Binding("shop", "a", speech.model_id(s), "1")

    def clip(name):
        return Path("models/probes/fsdd", name + ".wav").read_bytes()

    data = speech.enroll(s, engine, binding, [clip(f"jackson{i}") for i in range(3)])
    assert speech.verify(s, engine, binding, data, clip("jackson4"))[0] == "VERIFIED"
    assert speech.verify(s, engine, binding, data, clip("nicolas4"))[0] == "REJECTED"


@pytest.mark.asyncio
async def test_pulse_wire(monkeypatch):
    """Real websockets client and local server. No external service or real key."""
    import json
    from urllib.parse import parse_qs, urlsplit

    from websockets.asyncio.client import connect
    from websockets.asyncio.server import serve

    frames = []
    attempts = []

    async def handler(ws):
        assert ws.request.headers["Authorization"] == "Bearer pulse-test"
        async for piece in ws:
            if isinstance(piece, str):
                assert json.loads(piece) == {"type": "close_stream"}
                break
            frames.append(piece)
        await ws.send(json.dumps({"transcript": "partial", "is_final": False}))
        await ws.send(json.dumps({"transcript": "rendu tea", "is_final": True}))
        await ws.send(
            json.dumps({"transcript": "ஒரு காபி", "is_final": True, "is_last": True})
        )

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]

        async def local(url, **kwargs):
            attempts.append(url)
            if len(attempts) == 1:
                raise InvalidStatus(Response(503, "busy", Headers()))
            return await connect(f"ws://127.0.0.1:{port}", **kwargs)

        monkeypatch.setattr(speech, "connect", local)
        s = config()
        s.max_inference_retries = 1
        s.openrouter_api_key = None
        audio = np.tile(np.array([0, 0.5, -1, 1], dtype=np.float32), 4000)
        text = await speech.SmallestAI(s).transcribe(audio)
        assert text == "rendu tea ஒரு காபி"
        assert len(attempts) == 2
        assert parse_qs(urlsplit(attempts[-1]).query) == {
            "model": ["pulse"],
            "language": ["en"],
            "encoding": ["linear16"],
            "sample_rate": ["16000"],
            "format": ["true"],
            "word_timestamps": ["true"],
        }
        assert max(map(len, frames)) == 4096
        assert (
            b"".join(frames)
            == np.tile(np.array([0, 16384, -32768, 32767], dtype="<i2"), 4000).tobytes()
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        '{"is_final":true,"transcript":"partial"}',
        '{"is_last":true}',
        '{"error":"invalid"}',
        "bad",
    ],
)
async def test_pulse_incomplete(monkeypatch, message):
    ws = AsyncMock()
    ws.__aiter__.return_value = [message]
    dial = AsyncMock(return_value=ws)
    monkeypatch.setattr(speech, "connect", dial)
    s = config()
    s.max_inference_retries = 2
    with pytest.raises(Failure) as exc:
        await speech.SmallestAI(s).transcribe(np.ones(16000))
    assert exc.value.status == 502
    dial.assert_awaited_once()
    ws.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_key_fallback(monkeypatch):
    dial = AsyncMock()
    monkeypatch.setattr(speech, "connect", dial)
    s = config()
    s.smallest_api_key = None
    with pytest.raises(Failure) as exc:
        await speech.SmallestAI(s).transcribe(np.ones(16000))
    assert exc.value.status == 503
    dial.assert_not_awaited()


@pytest.mark.parametrize(
    ("clip", "speech_fraction", "message"),
    [
        (b"", 1, "Empty"),
        (b"bad", 1, "Invalid recording"),
        (wav(900), 1, "one second"),
        (wav(18000), 1, "Too little speech"),
        (wav(96000), 0.3, "Too much silence"),
        (wav(96000), 0, "Too little speech"),
    ],
)
def test_enrollment_quality(clip, speech_fraction, message):
    class SampleEncoder(Encoder):
        def voiced(self, x):
            return x[: int(len(x) * speech_fraction)]

    with pytest.raises(Failure, match=message):
        speech.enrollment_sample(config(), SampleEncoder(), clip)


@pytest.mark.parametrize(("amplitude", "message"), [(0, "silent"), (1, "clipped")])
def test_enrollment_signal_rejection(amplitude, message):
    buf = io.BytesIO()
    sf.write(buf, np.full(48000, amplitude, dtype=np.float32), 16000, format="WAV")
    with pytest.raises(Failure, match=message):
        speech.enrollment_sample(config(), Encoder(), buf.getvalue())


def test_sample_validation_requires_consent(client):
    c, employee = client
    url = PROFILE + "/sample"
    assert c.post(url, files=files(wav(48000))).status_code == 422
    headers = {"X-Enrollment-Consent": "yes"}
    assert c.post(url, files=files(wav(48000)), headers=headers).json() == {
        "speech_seconds": 3.0
    }
    assert not c.get(PROFILE).json()["enrolled"]
    assert (
        c.post(
            PROFILE,
            headers={**headers, "X-Grant-ID": grant(c, employee), "X-Confirm": "yes"},
            files=files(wav(48000), wav(12000), wav(48002)),
        )
        .json()["message"]
        .startswith("Sentence 2.")
    )
    assert not c.get(PROFILE).json()["enrolled"]


def test_aggregate_normalizes_each_embedding_and_result():
    vectors = [
        np.array([4, 0], dtype=np.float32),
        np.array([0, 2], dtype=np.float32),
        np.array([8, 0], dtype=np.float32),
    ]
    profile = speech.aggregate(vectors, 0.0)
    np.testing.assert_allclose(profile, np.array([2, 1]) / np.sqrt(5), rtol=1e-6)
    assert np.linalg.norm(profile) == pytest.approx(1)
    with pytest.raises(Failure, match="Inconsistent"):
        speech.aggregate(vectors, 0.1)


def test_owner_login_warms_only_own_reference(client, monkeypatch):
    c, employee = client
    enroll(c, employee)
    open_reference = speech.open_reference
    opened = []

    def counted(settings, binding, ciphertext):
        opened.append(binding.employee)
        return open_reference(settings, binding, ciphertext)

    monkeypatch.setattr(speech, "open_reference", counted)
    login = c.post(ROOT + "/auth/login", json=LOGIN)
    c.headers["Authorization"] = "Bearer " + login.json()["access_token"]
    assert opened == [employee]
    v = c.app.state.voice
    assert v.owner_reference.binding.employee == employee
    for _ in range(2):
        assert c.post(TEST, files=files(wav(17000))).json()["state"] == "VERIFIED"
    assert opened == [employee]
    assert c.post(ROOT + "/auth/logout").status_code == 204
    assert v.owner_reference is None


def test_natural_short_sentence_and_pause_are_accepted():
    class ShortSentence(Encoder):
        def voiced(self, x):
            return x[:24000]

    _, voiced = speech.enrollment_sample(config(), ShortSentence(), wav(64000))
    assert len(voiced) == 24000


@pytest.mark.asyncio
async def test_pyannote_upload_and_poll():
    import json

    import httpx

    from app.diarization import Pyannote

    s = config()
    from pydantic import SecretStr

    s.pyannote_api_key = SecretStr("test-pyannote")
    stages = []

    def respond(req):
        stages.append((req.method, req.url.path))
        if req.method == "PUT":
            assert req.url.host == "storage.example"
            assert "authorization" not in req.headers
            assert req.content.startswith(b"RIFF")
            return httpx.Response(200)
        assert req.headers["Authorization"] == "Bearer test-pyannote"
        if req.url.path == "/v1/media/input":
            assert json.loads(req.content)["url"].startswith("media://kural-")
            return httpx.Response(
                200, json={"url": "https://storage.example/object?signature=x"}
            )
        if req.url.path == "/v1/diarize":
            assert json.loads(req.content)["url"].startswith("media://kural-")
            return httpx.Response(200, json={"jobId": "test-job"})
        if stages.count(("GET", "/v1/jobs/test-job")) == 1:
            return httpx.Response(200, json={"status": "running"})
        return httpx.Response(
            200,
            json={
                "status": "succeeded",
                "output": {"diarization": [{"speaker": "A", "start": 0.0, "end": 1.0}]},
            },
        )

    assert (
        await Pyannote(s, httpx.MockTransport(respond)).turns(
            np.zeros(16000, dtype=np.float32)
        )
    )[0].speaker == "A"
    assert stages == [
        ("POST", "/v1/media/input"),
        ("PUT", "/object"),
        ("POST", "/v1/diarize"),
        ("GET", "/v1/jobs/test-job"),
        ("GET", "/v1/jobs/test-job"),
    ]


@pytest.mark.parametrize(
    ("outcome", "length", "expected", "path"),
    [
        ("matched", 37200, "COMPLETED", "pyannote"),
        ("ambiguous", 37200, "REPEAT", "local"),
        ("uncertain", 37200, "REPEAT", None),
        ("unavailable", 37200, "COMPLETED", "local_fallback"),
        ("matched", 18000, "REJECTED", None),
        ("no consent", 37200, "COMPLETED", "local"),
    ],
)
def test_diarization_gate(client, outcome, length, expected, path):
    from pydantic import SecretStr

    from app.diarization import DiarizationUnavailable, Turn

    c, employee = client
    enroll(c, employee)
    v = c.app.state.voice
    v.s.pyannote_api_key = SecretStr("test")
    v.provider = AsyncMock()
    v.provider.transcribe.return_value = "two teas"
    v.diarizer = AsyncMock()
    v.diarizer.turns.return_value = [
        Turn(speaker="owner_turn", start=0.0, end=1.2),
        Turn(
            speaker="other_turn",
            start=1.1,
            end=2.325 if outcome != "ambiguous" else 2.3,
        ),
    ]
    if outcome == "unavailable":
        v.diarizer.turns.side_effect = DiarizationUnavailable()
    if outcome == "uncertain":
        v.encoder.embed_voiced = lambda _: np.array([0.5, np.sqrt(0.75)])
    assert c.post(ROOT + "/shifts").status_code == 201
    uid = str(uuid4())
    headers = {"X-Command-ID": uid, "X-Transcription-Consent": "yes"}
    if outcome != "no consent":
        headers["X-Diarization-Consent"] = "yes"
    assert c.post(COMMAND, files=files(wav(length)), headers=headers).status_code == 202
    for _ in range(100):
        result = c.get(COMMAND + "/" + uid).json()
        if result["state"] in {"COMPLETED", "REPEAT", "REJECTED", "ERROR"}:
            break
        time.sleep(0.03)
    assert result["state"] == expected, result
    assert result.get("speaker_path") == path
    assert result["speech_seconds"] == round(length / 16000, 1)
    if expected == "REPEAT":
        assert result["stopped_at"] == (
            "DIARIZING" if outcome == "ambiguous" else "VERIFYING"
        )
    assert v.diarizer.turns.await_count == (
        0 if length == 18000 or outcome in {"no consent", "uncertain"} else 1
    )
    if expected == "COMPLETED":
        v.provider.transcribe.assert_awaited_once()
        assert len(v.provider.transcribe.await_args.args[0]) == (
            17600 if outcome == "matched" else length
        )
    else:
        v.provider.transcribe.assert_not_awaited()
