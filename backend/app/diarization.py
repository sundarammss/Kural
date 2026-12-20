"""pyannoteAI voiceprints and identification for the signed-in employee."""

import asyncio
import io
import re
from itertools import pairwise
from typing import Any, Literal, NamedTuple
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import numpy as np
import soundfile as sf
from pydantic import Field, TypeAdapter

from app.audio import RATE, Vector
from app.contracts import Input
from app.core import Failure, Settings

LABEL = "employee"
MODEL = "pyannoteAI/voiceprint-v1"


class Turn(Input):
    speaker: str = Field(min_length=1, max_length=100)
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)


TURNS = TypeAdapter(list[Turn])
BASE = "https://api.pyannote.ai/v1"


class Identification(NamedTuple):
    verdict: Literal["VERIFIED", "REJECTED", "REPEAT"]
    audio: Vector
    detected_seconds: float
    reason: str | None = None

    def feedback(self) -> dict[str, object]:
        return {
            "detected_seconds": self.detected_seconds,
            "speech_seconds": round(len(self.audio) / RATE, 1),
            "verification_reason": self.reason,
        }


class Pyannote:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.settings = settings
        self.transport = transport

    async def voiceprint(self, audio: Vector) -> str:
        output = await self._job(audio, "voiceprint", {})
        value = output.get("voiceprint")
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= 65536
            or not value.isascii()
            or not value.strip()
        ):
            raise Failure(502, "Invalid pyannoteAI voiceprint")
        return value

    async def identify(self, audio: Vector, voiceprint: str) -> Identification:
        threshold = self.settings.pyannote_match_threshold
        output = await self._job(
            audio,
            "identify",
            {
                "voiceprints": [{"label": LABEL, "voiceprint": voiceprint}],
                "matching": {"threshold": threshold, "exclusive": True},
            },
        )
        try:
            return select_employee(output, audio, threshold)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise Failure(502, "Invalid pyannoteAI identification result") from exc

    async def _job(
        self,
        audio: Vector,
        operation: Literal["voiceprint", "identify"],
        options: dict[str, Any],
    ) -> dict[str, Any]:
        key = self.settings.pyannote_api_key
        if not key:
            raise Failure(503, "Missing pyannoteAI key")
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
                    f"{BASE}/{operation}",
                    headers=headers,
                    json={"url": media, **options},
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
                        output = result["output"]
                        if not isinstance(output, dict):
                            raise ValueError("Invalid job output")
                        return output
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
            raise Failure(
                503, "pyannoteAI unavailable. Check access or use manual entry."
            ) from exc


def select_employee(
    output: dict[str, Any], audio: Vector, threshold: int
) -> Identification:
    """Require one confident match, then remove every overlapping interval."""
    turns = TURNS.validate_python(output["diarization"])
    if len(turns) > 256 or any(t.end <= t.start for t in turns):
        raise ValueError("Invalid turns")
    matches = []
    seen = set()
    for row in output["voiceprints"]:
        speaker = row["speaker"]
        score = row["confidence"][LABEL]
        if speaker in seen or type(score) not in (int, float) or not 0 <= score <= 100:
            raise ValueError("Invalid speaker confidence")
        seen.add(speaker)
        if score >= threshold:
            matches.append(row)
    target = matches[0]["speaker"] if len(matches) == 1 else None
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
    detected = 0
    parts = []
    for start, end in pairwise(boundaries):
        speakers = {
            label for left, right, label in intervals if left <= start and end <= right
        }
        if speakers:
            detected += end - start
        if speakers == {target}:
            parts.append(audio[start:end])
    seconds = round(detected / RATE, 1)
    if detected == 0:
        return Identification("REPEAT", audio[:0], 0, "no_speech")
    if not matches:
        return Identification("REJECTED", audio[:0], seconds, "below_threshold")
    if len(matches) != 1 or matches[0]["match"] != LABEL:
        return Identification("REPEAT", audio[:0], seconds, "ambiguous")
    if sum(map(len, parts)) < RATE:
        return Identification("REPEAT", audio[:0], seconds, "insufficient_match")
    return Identification("VERIFIED", np.concatenate(parts), seconds)
