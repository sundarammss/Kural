"""Biometric profile and transcription adapters. No database or HTTP routes here."""

import asyncio
import base64
import json
import secrets
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Protocol
from urllib.parse import urlencode, urlsplit

import numpy as np
import structlog
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus, WebSocketException

from app.audio import RATE, Speaker, Vector, decode_bytes, unit
from app.core import Failure, Settings


class SpeakerVerificationProvider(Protocol):
    def embed(self, x: Vector) -> Vector: ...
    def voiced(self, x: Vector) -> Vector: ...
    def embed_voiced(self, speech: Vector) -> Vector: ...


class SpeechToTextProvider(Protocol):
    async def transcribe(self, audio: Vector) -> str: ...


def threshold(s: Settings) -> tuple[float, float]:
    low, high = s.voice_reject_threshold, s.voice_accept_threshold
    if low is None or high is None or not 0 <= low < high <= 1:
        raise Failure(503, "Calibrate voice thresholds before verification")
    return low, high


def key(s: Settings) -> AESGCM:
    try:
        raw = base64.b64decode(
            s.voice_encryption_key.get_secret_value() if s.voice_encryption_key else "",
            validate=True,
        )
        if len(raw) == 32:
            return AESGCM(raw)
    except ValueError:
        pass
    raise Failure(503, "Voice encryption key missing or invalid")


def model_id(s: Settings) -> str:
    return f"{s.speaker_model_id}@{s.speaker_model_revision}"


def load(s: Settings) -> SpeakerVerificationProvider:
    return Speaker(
        s.speaker_model_id,
        Path(s.model_dir) / "ecapa",
        s.cpu_threads,
        s.speaker_model_revision,
    )


def fingerprint(x: Vector) -> bytes:
    return sha256(x.tobytes()).digest()


def aggregate(vectors: list[Vector], minimum: float) -> Vector:
    vectors = [unit(vector) for vector in vectors]
    if len(vectors) != 3 or any(
        float(x @ y) < minimum for i, x in enumerate(vectors) for y in vectors[:i]
    ):
        raise Failure(
            422, "Inconsistent samples. Record three fresh phrases in a quiet room."
        )
    return unit(np.mean(vectors, axis=0))


def classify(score: float, low: float, high: float) -> str:
    if not np.isfinite(score):
        raise Failure(422, "Invalid voice score")
    return "VERIFIED" if score >= high else "REJECTED" if score < low else "REPEAT"


@dataclass(frozen=True)
class Binding:
    shop: str
    employee: str
    model: str
    version: str

    def aad(self) -> bytes:
        return json.dumps([self.shop, self.employee, self.model, self.version]).encode()


def enrollment_sample(
    s: Settings, encoder: SpeakerVerificationProvider, clip: bytes
) -> tuple[Vector, Vector]:
    try:
        audio = decode_bytes(clip, s.max_audio_bytes, s.max_audio_seconds)
    except ValueError as exc:
        raise Failure(422, str(exc)) from exc
    speech = encoder.voiced(audio)
    if len(speech) < 5 * RATE // 4:
        raise Failure(
            422,
            "Too little speech detected. Read the whole sentence close to the microphone.",
        )
    if len(speech) * 2 + 2 * RATE < len(audio):
        raise Failure(
            422, "Too much silence. Start speaking soon after recording begins."
        )
    return audio, speech


def enroll(
    s: Settings,
    encoder: SpeakerVerificationProvider,
    binding: Binding,
    clips: list[bytes],
) -> bytes:
    low, _ = threshold(s)
    samples = []
    for index, clip in enumerate(clips, start=1):
        try:
            samples.append(enrollment_sample(s, encoder, clip))
        except Failure as exc:
            raise Failure(exc.status, f"Sentence {index}. {exc}") from exc
    hashes = [fingerprint(audio) for audio, _ in samples]
    if len(set(hashes)) != 3:
        raise Failure(422, "Record three different phrases")
    profile = aggregate([encoder.embed_voiced(voiced) for _, voiced in samples], low)
    nonce = secrets.token_bytes(12)
    payload = b"".join(hashes) + profile.astype("<f4").tobytes()
    return nonce + key(s).encrypt(nonce, payload, binding.aad())


@dataclass(frozen=True)
class Reference:
    fingerprints: tuple[bytes, ...]
    embedding: Vector


def open_reference(s: Settings, binding: Binding, ciphertext: bytes) -> Reference:
    try:
        data = key(s).decrypt(ciphertext[:12], ciphertext[12:], binding.aad())
    except (InvalidTag, ValueError) as exc:
        raise Failure(
            409, "Voice profile cannot be opened. Check the key or replace the profile."
        ) from exc
    if len(data) <= 96 or (len(data) - 96) % 4:
        raise Failure(409, "Invalid voice profile. Replace your profile.")
    return Reference(
        tuple(data[i : i + 32] for i in range(0, 96, 32)),
        np.frombuffer(data[96:], dtype="<f4"),
    )


def verify_reference(
    s: Settings, encoder: SpeakerVerificationProvider, reference: Reference, clip: bytes
) -> tuple[str, Vector, float]:
    low, high = threshold(s)
    audio = decode_bytes(clip, s.max_audio_bytes, s.max_audio_seconds)
    if fingerprint(audio) in reference.fingerprints:
        raise Failure(422, "Use a new command recording")
    voiced = encoder.voiced(audio)
    if len(voiced) < RATE:
        raise Failure(
            422, "Too little speech detected. Say the full order in one sentence."
        )
    probe = encoder.embed_voiced(voiced)
    if reference.embedding.shape != probe.shape:
        raise Failure(409, "Voice model mismatch")
    verdict = classify(float(reference.embedding @ probe), low, high)
    return verdict, audio, round(len(voiced) / RATE, 1)


def verify(
    s: Settings,
    encoder: SpeakerVerificationProvider,
    binding: Binding,
    ciphertext: bytes,
    clip: bytes,
) -> tuple[str, Vector]:
    verdict, audio, _ = verify_reference(
        s, encoder, open_reference(s, binding, ciphertext), clip
    )
    return verdict, audio


def configured(s: Settings) -> bool:
    try:
        url = urlsplit(s.smallest_stt_url)
        _ = url.port
    except ValueError:
        return False
    return bool(
        s.smallest_api_key
        and s.smallest_model.strip()
        and s.smallest_language.strip()
        and url.scheme == "wss"
        and url.hostname
        and url.username is None
        and not url.query
        and not url.fragment
    )


async def receive(ws: ClientConnection) -> str:
    final = []
    async for message in ws:
        data = json.loads(message)
        if (
            not isinstance(data, dict)
            or data.get("error")
            or data.get("type") == "error"
        ):
            raise Failure(502, "Smallest AI rejected the recording")
        if data.get("is_final") is True:
            text = data.get("transcript", "")
            if not isinstance(text, str):
                raise Failure(502, "Invalid transcription response")
            if text.strip():
                final.append(text.strip())
        if data.get("is_last") is True:
            if not final:
                raise Failure(502, "No transcript returned. Repeat the command.")
            return " ".join(final)
    raise Failure(502, "Incomplete transcription")


async def exchange(ws: ClientConnection, pcm: bytes) -> str:
    receiver = asyncio.create_task(receive(ws))
    try:
        for offset in range(0, len(pcm), 4096):
            await ws.send(pcm[offset : offset + 4096])
        await ws.send(json.dumps({"type": "close_stream"}))
        return await receiver
    finally:
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)


class SmallestAI:
    """Only verified complete utterances enter this adapter."""

    def __init__(self, s: Settings):
        self.s = s

    async def transcribe(self, audio: Vector) -> str:
        s = self.s
        if not configured(s) or not s.smallest_api_key:
            raise Failure(503, "Smallest AI transcription is not configured")
        if (
            audio.ndim != 1
            or not 0 < len(audio) <= RATE * s.max_audio_seconds
            or not np.isfinite(audio).all()
        ):
            raise Failure(422, "Invalid recording")
        params = urlencode(
            {
                "model": s.smallest_model,
                "language": s.smallest_language,
                "encoding": "linear16",
                "sample_rate": RATE,
                "word_timestamps": "true",
                "format": "true",
            }
        )
        url = s.smallest_stt_url + "?" + params
        headers = {"Authorization": "Bearer " + s.smallest_api_key.get_secret_value()}
        pcm = np.clip(np.rint(audio * 32768), -32768, 32767).astype("<i2").tobytes()
        start = perf_counter()
        attempt = 0
        try:
            async with asyncio.timeout(s.stt_timeout_seconds):
                for attempt in range(s.max_inference_retries + 1):
                    # Never replay audio once a connection has been established.
                    try:
                        ws = await connect(
                            url,
                            additional_headers=headers,
                            open_timeout=s.connect_timeout_seconds,
                            close_timeout=1,
                            compression=None,
                        )
                    except (InvalidStatus, OSError) as exc:
                        delay = 0.25 * 2**attempt + secrets.randbelow(100) / 1000
                        code = 504 if isinstance(exc, TimeoutError) else 503
                        if isinstance(exc, InvalidStatus):
                            status = exc.response.status_code
                            if status not in (429, 500, 502, 503, 504):
                                raise Failure(
                                    502, "Smallest AI refused the connection"
                                ) from exc
                            if status == 429:
                                code = 429
                            retry = exc.response.headers.get("Retry-After")
                            if retry:
                                if not retry.isdigit() or int(retry) > 3:
                                    raise Failure(
                                        code, "Smallest AI busy. Retry later."
                                    ) from exc
                                delay = max(delay, float(retry))
                        if attempt == s.max_inference_retries:
                            raise Failure(
                                code, "Smallest AI unavailable. Retry later."
                            ) from exc
                        await asyncio.sleep(delay)
                        continue
                    try:
                        return await exchange(ws, pcm)
                    finally:
                        await ws.close()
        except TimeoutError as exc:
            raise Failure(504, "Transcription timed out") from exc
        except (WebSocketException, OSError, ValueError) as exc:
            raise Failure(502, "Smallest AI transcription failed") from exc
        finally:
            structlog.get_logger().info(
                "smallest_stt",
                attempts=attempt + 1,
                audio_ms=len(audio) * 1000 // RATE,
                ms=round((perf_counter() - start) * 1000),
            )
        raise Failure(503, "Transcription unavailable")
