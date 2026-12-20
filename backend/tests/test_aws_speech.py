"""Offline AWS adapter tests. No credentials, sockets or microphone."""

import asyncio
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest

from app import dictation, replies, speech
from app.core import Failure, Settings


@pytest.fixture
def settings():
    return Settings(
        _env_file=None, jwt_secret="x" * 40, stt_provider="aws", tts_provider="aws"
    )


@pytest.fixture
def aws(monkeypatch):
    done = asyncio.Event()
    events = [("tea", True), ("two teas", False), ("please", False)]

    async def output():
        await done.wait()
        for text, partial in events:
            result = Obj(alternatives=[Obj(transcript=text)], is_partial=partial)
            yield Obj(transcript=Obj(results=[result]))

    upstream = Obj(
        send_audio_event=AsyncMock(), end_stream=AsyncMock(side_effect=done.set)
    )
    start = AsyncMock(return_value=Obj(input_stream=upstream, output_stream=output()))
    client = Mock(return_value=Obj(start_stream_transcription=start))
    monkeypatch.setattr(speech, "TranscribeStreamingClient", client)
    return Obj(client=client, start=start, events=events, upstream=upstream)


@pytest.mark.asyncio
async def test_verified(settings, aws):
    updates = []
    stt = speech.provider(settings)
    with pytest.raises(Failure, match="Invalid recording"):
        await stt.transcribe(np.array([np.nan]))
    aws.client.assert_not_called()
    assert (
        await stt.transcribe(np.array([1.0, -1.0]), updates.append) == "two teas please"
    )
    assert updates == ["tea", "two teas", "two teas please"]
    aws.client.assert_called_once_with(region=settings.aws_region)
    aws.start.assert_awaited_once_with(
        language_code=settings.aws_transcribe_language_code,
        media_sample_rate_hz=16000,
        media_encoding="pcm",
    )
    aws.upstream.send_audio_event.assert_awaited_once_with(
        audio_chunk=b"\xff\x7f\x00\x80"
    )
    aws.upstream.end_stream.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", [True, False])
async def test_live(settings, aws, invalid):
    ws = AsyncMock()
    ws.receive.side_effect = [
        {"type": "websocket.receive", "bytes": b"ab"},
        {"type": "websocket.receive", "text": "stop"},
    ]
    if invalid:
        aws.events[:] = [("partial", True)]
        with pytest.raises(Failure, match="No transcript"):
            await dictation.relay(ws, Obj(s=settings))
    else:
        assert await dictation.relay(ws, Obj(s=settings)) == "two teas please"
        ws.send_json.assert_awaited_with({"partial": "two teas please"})
    aws.upstream.end_stream.assert_awaited_once()


@pytest.mark.asyncio
async def test_disconnect(settings, aws):
    ws = AsyncMock()
    ws.receive.return_value = {"type": "websocket.disconnect"}
    with pytest.raises(dictation.WebSocketDisconnect):
        await dictation.relay(ws, Obj(s=settings))
    aws.upstream.end_stream.assert_awaited_once()


@pytest.mark.asyncio
async def test_unavailable(settings, aws):
    aws.start.side_effect = RuntimeError("private details")
    with pytest.raises(Failure, match="^Amazon Transcribe unavailable$"):
        await speech.provider(settings).transcribe(np.ones(10))
    aws.upstream.send_audio_event.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data", [b"mp3", b"", b"x" * 2000001], ids=["ok", "empty", "oversize"]
)
async def test_polly(settings, monkeypatch, data):
    session = Mock()
    monkeypatch.setattr(replies.boto3, "Session", session)
    client = session.return_value.client.return_value
    body = Mock()
    body.iter_chunks.return_value = [data]
    client.synthesize_speech.return_value = {
        "ContentType": "audio/mpeg",
        "AudioStream": body,
    }
    tts = replies.provider(settings)
    if data == b"mp3":
        assert await tts.speak("Two teas") == data
    else:
        with pytest.raises(Failure):
            await tts.speak("Two teas")
    client.synthesize_speech.assert_called_once_with(
        Text="Two teas",
        TextType="text",
        OutputFormat="mp3",
        VoiceId=settings.aws_polly_voice_id,
        Engine=settings.aws_polly_engine,
    )
    body.close.assert_called_once()
    settings.tts_enabled = False
    with pytest.raises(Failure):
        await tts.speak("Disabled")
    session.assert_called_once()
