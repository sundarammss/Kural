"""Biometric profile and transcription adapters. No database or HTTP routes here."""

import asyncio
import base64
import json
import secrets
from collections.abc import Awaitable, Callable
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
from pydantic import SecretStr
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus, WebSocketException

from app.audio import RATE, Speaker, Vector, decode_bytes, unit
from app.core import Failure, Settings


class Detector(Protocol):
    def voiced(self, x: Vector) -> Vector: ...


class SpeakerVerificationProvider(Detector, Protocol):
    def embed(self, x: Vector) -> Vector: ...
    def embed_voiced(self, speech: Vector) -> Vector: ...


class SpeechToTextProvider(Protocol):
    async def transcribe(
        self, audio: Vector, partial: Callable[[str], None] | None = None
    ) -> str: ...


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
    s: Settings, encoder: Detector, clip: bytes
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
        url = urlsplit(s.deepgram_stt_url)
        _ = url.port
    except ValueError:
        return False
    return bool(
        s.deepgram_api_key
        and s.deepgram_stt_model.strip()
        and s.deepgram_language.strip()
        and url.scheme == "wss"
        and url.hostname
        and url.username is None
        and not url.query
        and not url.fragment
    )


async def receive(
    ws: ClientConnection,
    partial: Callable[[str], None] | None = None,
    *,
    live: Callable[[str], Awaitable[None]] | None = None,
) -> str:
    final: list[str] = []
    async for message in ws:
        data = json.loads(message)
        if (
            not isinstance(data, dict)
            or data.get("error")
            or data.get("type") in ("error", "Error")
        ):
            raise Failure(502, "Deepgram rejected the recording")
        if data.get("type") == "Results":
            try:
                text = data["channel"]["alternatives"][0]["transcript"]
            except (KeyError, TypeError, IndexError) as exc:
                raise Failure(502, "Invalid transcription response") from exc
            if not isinstance(text, str):
                raise Failure(502, "Invalid transcription response")
            if text.strip():
                if live:
                    await live(" ".join([*final, text.strip()]))
                if partial:
                    partial(" ".join([*final, text.strip()]))
                if data.get("is_final") is True:
                    final.append(text.strip())
        elif data.get("type") == "Metadata":
            if not final:
                raise Failure(502, "No transcript returned. Repeat the command.")
            return " ".join(final)
    raise Failure(502, "Incomplete transcription")


async def exchange(
    ws: ClientConnection, pcm: bytes, partial: Callable[[str], None] | None = None
) -> str:
    receiver = asyncio.create_task(receive(ws, partial))
    try:
        for offset in range(0, len(pcm), 4096):
            await ws.send(pcm[offset : offset + 4096])
        await ws.send(json.dumps({"type": "CloseStream"}))
        return await receiver
    finally:
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)


def stream_options(s: Settings) -> tuple[str, dict[str, str]]:
    if not configured(s) or not s.deepgram_api_key:
        raise Failure(503, "Deepgram transcription is not configured")
    params = urlencode(
        {
            "model": s.deepgram_stt_model,
            "language": s.deepgram_language,
            "encoding": "linear16",
            "sample_rate": RATE,
            "channels": 1,
            "interim_results": "true",
            "smart_format": "true",
        }
    )
    url = s.deepgram_stt_url + "?" + params
    headers = {"Authorization": "Token " + s.deepgram_api_key.get_secret_value()}
    return url, headers


class DeepgramSTT:
    """Only verified complete utterances enter this adapter."""

    def __init__(self, s: Settings):
        self.s = s

    async def transcribe(
        self, audio: Vector, partial: Callable[[str], None] | None = None
    ) -> str:
        s = self.s
        if not configured(s) or not s.deepgram_api_key:
            raise Failure(503, "Deepgram transcription is not configured")
        if (
            audio.ndim != 1
            or not 0 < len(audio) <= RATE * s.max_audio_seconds
            or not np.isfinite(audio).all()
        ):
            raise Failure(422, "Invalid recording")
        url, headers = stream_options(s)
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
                                    502, "Deepgram refused the connection"
                                ) from exc
                            if status == 429:
                                code = 429
                            retry = exc.response.headers.get("Retry-After")
                            if retry:
                                if not retry.isdigit() or int(retry) > 3:
                                    raise Failure(
                                        code, "Deepgram busy. Retry later."
                                    ) from exc
                                delay = max(delay, float(retry))
                        if attempt == s.max_inference_retries:
                            raise Failure(
                                code, "Deepgram unavailable. Retry later."
                            ) from exc
                        await asyncio.sleep(delay)
                        continue
                    try:
                        return await exchange(ws, pcm, partial)
                    finally:
                        await ws.close()
        except TimeoutError as exc:
            raise Failure(504, "Transcription timed out") from exc
        except (WebSocketException, OSError, ValueError) as exc:
            raise Failure(502, "Deepgram transcription failed") from exc
        finally:
            structlog.get_logger().info(
                "deepgram_stt",
                attempts=attempt + 1,
                audio_ms=len(audio) * 1000 // RATE,
                ms=round((perf_counter() - start) * 1000),
            )
        raise Failure(503, "Transcription unavailable")


@dataclass(frozen=True)
class CloudReference:
    fingerprints: tuple[bytes, ...]
    voiceprint: SecretStr


def enrollment_audio(
    s: Settings, detector: Detector, clips: list[bytes]
) -> tuple[Vector, bytes]:
    voiced = []
    hashes = []
    for index, clip in enumerate(clips, 1):
        try:
            audio, speech = enrollment_sample(s, detector, clip)
        except Failure as exc:
            raise Failure(exc.status, f"Sentence {index}. {exc}") from exc
        hashes.append(fingerprint(audio))
        voiced.append(speech)
    if len(hashes) != 3 or len(set(hashes)) != 3:
        raise Failure(422, "Record three different phrases")
    if sum(map(len, voiced)) > 30 * RATE:
        raise Failure(422, "Keep total enrollment speech under 30 seconds.")
    return np.concatenate(voiced), b"".join(hashes)


def seal_cloud(s: Settings, binding: Binding, hashes: bytes, voiceprint: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + key(s).encrypt(
        nonce, hashes + voiceprint.encode("ascii"), binding.aad()
    )


def open_cloud(s: Settings, binding: Binding, ciphertext: bytes) -> CloudReference:
    try:
        data = key(s).decrypt(ciphertext[:12], ciphertext[12:], binding.aad())
        if len(data) <= 96:
            raise ValueError
        return CloudReference(
            tuple(data[i : i + 32] for i in range(0, 96, 32)),
            SecretStr(data[96:].decode("ascii")),
        )
    except (InvalidTag, ValueError) as exc:
        raise Failure(409, "Cannot open voiceprint. Replace your profile.") from exc


def command_audio(s: Settings, reference: CloudReference, clip: bytes) -> Vector:
    try:
        audio = decode_bytes(clip, s.max_audio_bytes, s.max_audio_seconds)
    except ValueError as exc:
        raise Failure(422, str(exc)) from exc
    if fingerprint(audio) in reference.fingerprints:
        raise Failure(422, "Use a new command recording")
    return audio
