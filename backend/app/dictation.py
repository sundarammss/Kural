"""Live captions with optional agent dispatch on the final server transcript."""

import asyncio
from collections.abc import Callable
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect
from starlette.requests import HTTPConnection
from websockets.exceptions import WebSocketException

from app import proposals, speech
from app.core import Failure
from app.voice import Credentials, Voice


async def relay(ws: WebSocket, service: Voice) -> str:
    settings = service.s
    url, headers = speech.stream_options(settings)
    limit = min(settings.max_audio_bytes, settings.max_audio_seconds * 32000)

    async def caption(text: str) -> None:
        await ws.send_json({"partial": text})

    async with speech.connect(
        url,
        additional_headers=headers,
        compression=None,
        open_timeout=settings.connect_timeout_seconds,
        close_timeout=1,
    ) as upstream:

        async def send_audio() -> None:
            size = 0
            while True:
                frame = await ws.receive()
                if frame["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect()
                if frame.get("text") == "stop" and size:
                    await upstream.send('{"type":"CloseStream"}')
                    return
                chunk = frame.get("bytes")
                if not chunk or len(chunk) % 2 or len(chunk) > 16000:
                    raise Failure(422, "Invalid or empty audio")
                size += len(chunk)
                if size > limit:
                    raise Failure(413, "Recording too long")
                await upstream.send(chunk)

        reader = asyncio.create_task(speech.receive(upstream, live=caption))
        sender = asyncio.create_task(send_audio())
        try:
            await asyncio.wait([reader, sender], return_when=asyncio.FIRST_COMPLETED)
            if not sender.done():
                await reader
                raise Failure(502, "Stream ended early")
            await sender
            async with asyncio.timeout(settings.stt_timeout_seconds):
                return await reader
        finally:
            for task in (reader, sender):
                task.cancel()
            await asyncio.gather(reader, sender, return_exceptions=True)


async def dictate(
    ws: WebSocket,
    service: Voice,
    throttle: Callable[[HTTPConnection], None],
    active: set[str],
) -> None:
    await ws.accept()
    try:
        throttle(ws)
        async with asyncio.timeout(5):
            data = await ws.receive_json()
        if (
            not isinstance(data, dict)
            or data.get("consent") is not True
            or not isinstance(data.get("token"), str)
        ):
            raise Failure(403, "Sign in and consent to transcription")
        credentials = Credentials(data["token"], str(uuid4()))
        turn = await asyncio.to_thread(service.authorize_dictation, credentials)
        session = turn.session_id
        interpret = data.get("interpret") is True
        previous = None
        prior = None
        if interpret:
            if data.get("previous"):
                prior = str(UUID(str(data["previous"])))
            if data.get("draft_id") is not None:
                version = data.get("version")
                if type(version) is not int or not 1 <= version <= 2147483647:
                    raise Failure(422, "Invalid bill version")
                previous = proposals.DraftRef(
                    UUID(str(data["draft_id"])).hex, version, None
                )
        if session in active or len(active) >= 4:
            raise Failure(429, "Dictation busy. Try again.")
        active.add(session)
        try:
            async with asyncio.timeout(
                service.s.max_audio_seconds + service.s.stt_timeout_seconds + 5
            ):
                result = await relay(ws, service)
            if turn != await asyncio.to_thread(
                service.authorize_dictation, credentials
            ):
                raise Failure(403, "Shift changed. Start again.")
            await ws.send_json({"transcript": result})
            if interpret:
                job = await service.free_command(
                    credentials, turn, result, prior, previous
                )
                await ws.send_json({"job": job})
        finally:
            active.remove(session)
    except WebSocketDisconnect:
        return
    except Failure as exc:
        await ws.send_json({"error": str(exc)})
    except (TimeoutError, WebSocketException, OSError, ValueError, KeyError):
        await ws.send_json({"error": "Transcription unavailable. Try again."})
    await ws.close()
