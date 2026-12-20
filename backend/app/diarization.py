"""pyannoteAI speaker turns followed by local identity matching."""

import asyncio
import io
import re
from collections import defaultdict
from itertools import pairwise
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import numpy as np
import soundfile as sf
from pydantic import Field, TypeAdapter

from app import speech
from app.audio import RATE, Vector
from app.contracts import Input
from app.core import Settings


class DiarizationUnavailable(Exception):
    """Provider failure permits the locally verified fallback."""


class Turn(Input):
    speaker: str = Field(min_length=1, max_length=100)
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)


TURNS = TypeAdapter(list[Turn])
BASE = "https://api.pyannote.ai/v1"


class Pyannote:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.settings = settings
        self.transport = transport

    async def turns(self, audio: Vector) -> list[Turn]:
        key = self.settings.pyannote_api_key
        if not key:
            raise DiarizationUnavailable("Missing pyannoteAI key")
        wav = io.BytesIO()
        sf.write(wav, audio, RATE, format="WAV", subtype="PCM_16")
        media = f"media://kural-{uuid4().hex}"
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
        try:
            async with (
                asyncio.timeout(self.settings.pyannote_timeout_seconds),
                httpx.AsyncClient(
                    transport=self.transport, timeout=10, follow_redirects=False
                ) as client,
            ):
                response = await client.post(
                    f"{BASE}/media/input", headers=headers, json={"url": media}
                )
                url = response.raise_for_status().json()["url"]
                if not isinstance(url, str):
                    raise TypeError("Invalid upload URL")
                parsed = urlsplit(url)
                if (
                    parsed.scheme != "https"
                    or not parsed.hostname
                    or parsed.username is not None
                ):
                    raise ValueError("Invalid upload URL")
                upload = await client.put(
                    url,
                    content=wav.getvalue(),
                    headers={"Content-Type": "application/octet-stream"},
                )
                upload.raise_for_status()
                response = await client.post(
                    f"{BASE}/diarize", headers=headers, json={"url": media}
                )
                job = response.raise_for_status().json()["jobId"]
                if not isinstance(job, str) or not re.fullmatch(
                    r"[A-Za-z0-9_-]{1,128}", job
                ):
                    raise ValueError("Invalid job ID")
                while True:
                    result = (
                        (await client.get(f"{BASE}/jobs/{job}", headers=headers))
                        .raise_for_status()
                        .json()
                    )
                    if result["status"] == "succeeded":
                        turns = TURNS.validate_python(result["output"]["diarization"])
                        if len(turns) > 256 or any(
                            turn.end <= turn.start for turn in turns
                        ):
                            raise ValueError("Invalid diarization segments")
                        return turns
                    if result["status"] not in {
                        "created",
                        "queued",
                        "pending",
                        "running",
                    }:
                        raise ValueError("Diarization job failed")
                    await asyncio.sleep(0.5)
        except (
            TimeoutError,
            httpx.HTTPError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            raise DiarizationUnavailable("pyannoteAI unavailable") from exc


def employee_audio(
    audio: Vector,
    turns: list[Turn],
    encoder: speech.SpeakerVerificationProvider,
    reference: speech.Reference,
    accept: float,
) -> Vector | None:
    """Discard overlaps, group turns by speaker and accept only one clear match."""
    intervals = [
        (
            round(min(turn.start, len(audio) / RATE) * RATE),
            round(min(turn.end, len(audio) / RATE) * RATE),
            turn.speaker,
        )
        for turn in turns
    ]
    boundaries = sorted(
        {position for start, end, _ in intervals for position in (start, end)}
    )
    groups: dict[str, list[Vector]] = defaultdict(list)
    for start, end in pairwise(boundaries):
        speakers = {
            label for left, right, label in intervals if left <= start and end <= right
        }
        if len(speakers) == 1:
            groups[speakers.pop()].append(audio[start:end])

    match = None
    for parts in groups.values():
        if sum(len(part) for part in parts) < RATE:
            continue
        candidate = np.concatenate(parts)
        try:
            probe = encoder.embed(candidate)
        except ValueError:
            continue
        if probe.shape != reference.embedding.shape:
            continue
        score = float(reference.embedding @ probe)
        if np.isfinite(score) and score >= accept:
            if match is not None:
                return None
            match = candidate
    return match
