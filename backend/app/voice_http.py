"""Authenticated, memory-only multipart uploads. Never hold SQLite while waiting for audio."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response, WebSocket
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import HTTPConnection

from app.contracts import Input
from app.core import Failure
from app.dictation import dictate
from app.identity import Json
from app.proposals import DraftRef
from app.voice import Credentials, Voice


class Remove(Input):
    grant_id: str
    confirm: Literal[True]


async def samples(request: Request, count: int, limit: int) -> list[bytes]:
    if (
        not request.headers.get("content-type", "")
        .lower()
        .startswith("multipart/form-data")
    ):
        raise Failure(415, "Use multipart audio")
    maximum = count * limit + 8192

    async def chunks() -> AsyncGenerator[bytes, None]:
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > maximum:
                raise Failure(413, "Recording too large")
            yield chunk

    parser = MultiPartParser(request.headers, chunks(), max_files=count, max_fields=0)
    parser.spool_max_size = maximum + 1
    try:
        async with asyncio.timeout(12):
            form = await parser.parse()
    except TimeoutError as exc:
        raise Failure(408, "Upload timed out") from exc
    except (MultiPartException, ValueError) as exc:
        raise Failure(422, "Invalid multipart upload") from exc
    try:
        files = form.getlist("audio")
        if len(files) != count:
            raise Failure(422, f"Provide {count} recordings")
        result = []
        for item in files:
            if not isinstance(item, UploadFile) or not item.size:
                raise Failure(422, "Empty recording")
            if item.size > limit:
                raise Failure(413, "Recording too large")
            result.append(await item.read())
        return result
    finally:
        await form.close()


def routes(service: Voice, throttle: Callable[[HTTPConnection], None]) -> APIRouter:
    router = APIRouter()
    active_streams: set[str] = set()

    @router.websocket("/voice/dictation")
    async def free_mode(ws: WebSocket) -> None:
        await dictate(ws, service, throttle, active_streams)

    bearer = HTTPBearer(auto_error=False)

    async def credentials(
        request: Request,
        auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> Credentials:
        if not auth:
            raise Failure(401, "Sign in required")
        return Credentials(auth.credentials, request.state.request_id)

    auth_dep = Depends(credentials)

    async def upload(request: Request, c: Credentials, count: int) -> list[bytes]:
        await asyncio.to_thread(service.session_id, c)
        if service.busy:
            raise Failure(429, "Speech worker busy")
        return await samples(request, count, service.s.max_audio_bytes)

    @router.get("/me/voice-profile")
    def profile(c: Credentials = auth_dep) -> Json:
        return service.status(c)

    @router.post("/me/voice-profile/sample", dependencies=[Depends(throttle)])
    async def check_sample(
        request: Request,
        x_enrollment_consent: Annotated[Literal["yes"], Header()],
        c: Credentials = auth_dep,
    ) -> Json:
        clips = await upload(request, c, 1)
        return await service.check_enrollment_sample(clips[0])

    @router.post("/me/voice-profile", dependencies=[Depends(throttle)])
    async def enroll(
        x_pyannote_consent: Annotated[Literal["yes"], Header()],
        request: Request,
        x_grant_id: Annotated[str, Header(min_length=1)],
        x_confirm: Annotated[Literal["yes"], Header()],
        x_enrollment_consent: Annotated[Literal["yes"], Header()],
        c: Credentials = auth_dep,
    ) -> Json:
        return await service.register(c, x_grant_id, await upload(request, c, 3))

    @router.delete("/me/voice-profile")
    def delete(data: Remove, c: Credentials = auth_dep) -> Json:
        return service.manage(c, data.grant_id)

    @router.post("/me/voice-test", dependencies=[Depends(throttle)])
    async def test(
        x_pyannote_consent: Annotated[Literal["yes"], Header()],
        request: Request,
        c: Credentials = auth_dep,
    ) -> Json:
        clips = await upload(request, c, 1)
        return await service.test(c, clips[0])

    @router.post("/voice/commands", status_code=202, dependencies=[Depends(throttle)])
    async def submit(
        request: Request,
        x_command_id: Annotated[UUID, Header()],
        x_transcription_consent: Annotated[Literal["yes"], Header()],
        x_pyannote_consent: Annotated[Literal["yes"], Header()],
        x_interpret: Annotated[Literal["yes"] | None, Header()] = None,
        x_previous_command: Annotated[UUID | None, Header()] = None,
        x_draft_id: Annotated[UUID | None, Header()] = None,
        x_draft_version: Annotated[int | None, Header(ge=1)] = None,
        c: Credentials = auth_dep,
    ) -> Json:
        if (x_draft_id is None) != (x_draft_version is None) or (
            (x_previous_command or x_draft_id) and not x_interpret
        ):
            raise Failure(422, "Supply a draft ID and version only for interpretation")
        draft = (
            DraftRef(x_draft_id.hex, x_draft_version, None)
            if x_draft_id and x_draft_version
            else None
        )
        clips = await upload(request, c, 1)
        return await service.submit(
            c,
            str(x_command_id),
            clips[0],
            x_interpret == "yes",
            str(x_previous_command) if x_previous_command else None,
            draft,
        )

    @router.get("/voice/commands/{command_id}")
    async def status(command_id: UUID, c: Credentials = auth_dep) -> Json:
        session = await asyncio.to_thread(service.session_id, c)
        value = service.jobs.get((session, str(command_id)))
        if not value:
            raise Failure(404, "Command unavailable")
        return {key: item for key, item in value.items() if not key.startswith("_")}

    @router.post("/voice/commands/{command_id}/reply", dependencies=[Depends(throttle)])
    async def reply(
        command_id: UUID,
        x_speech_consent: Annotated[Literal["yes"], Header()],
        c: Credentials = auth_dep,
    ) -> Response:
        text = await asyncio.to_thread(service.reply_text, c, str(command_id))
        audio = await service.tts.speak(text)
        return Response(
            audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
        )

    return router
