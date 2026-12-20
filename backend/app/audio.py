"""Shared CPU-only audio processing, imported lazily by the voice worker."""

import io
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter

import av
import numpy as np
import structlog
from numpy.typing import NDArray

Vector = NDArray[np.float32]
RATE = 16000


@contextmanager
def timed(stage: str) -> Iterator[None]:
    started = perf_counter()
    try:
        yield
    finally:
        structlog.get_logger().info(
            "audio", stage=stage, ms=round(1000 * (perf_counter() - started), 2)
        )


def decode_bytes(data: bytes, limit: int, seconds: int) -> Vector:
    if not data or len(data) > limit:
        raise ValueError("Empty or oversized input")
    frames: list[Vector] = []
    count = 0
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=RATE)
    try:
        with av.open(
            io.BytesIO(data), mode="r", options={"protocol_whitelist": "pipe"}
        ) as src:
            if not src.streams.audio:
                raise ValueError("Missing audio")

            def append(frame: av.AudioFrame | None) -> None:
                nonlocal count
                for out in resampler.resample(frame):
                    count += out.samples
                    if count > RATE * seconds:
                        raise ValueError("Recording too long")
                    frames.append(
                        out.to_ndarray().astype(np.float32, copy=False).reshape(-1)
                    )

            for frame in src.decode(audio=0):
                append(frame)
            append(None)
    except av.FFmpegError as e:
        raise ValueError("Invalid recording") from e
    if count < RATE:
        raise ValueError("Need at least one second")
    x = np.concatenate(frames)
    if not np.isfinite(x).all() or np.max(abs(x)) < 1e-4:
        raise ValueError("Recording is silent or invalid")
    if np.mean(abs(x) >= 0.999) > 0.05:
        raise ValueError("Recording is clipped. Move farther from the microphone.")
    return x


class SpeechDetector:
    """Silero checks enrollment quality only."""

    def __init__(self, threads: int):
        import torch
        from silero_vad import load_silero_vad

        torch.set_num_threads(threads)
        self.vad = load_silero_vad()

    def voiced(self, x: Vector) -> Vector:
        import torch
        from silero_vad import get_speech_timestamps

        with torch.inference_mode(), timed("vad"):
            spans = get_speech_timestamps(
                torch.from_numpy(x), self.vad, sampling_rate=RATE
            )
            if not spans:
                return x[:0]
            return np.concatenate([x[s["start"] : s["end"]] for s in spans])


class Speaker(SpeechDetector):
    def __init__(
        self,
        source: str,
        folder: Path,
        threads: int,
        revision: str | None = None,
        online: bool = False,
    ) -> None:
        from speechbrain.inference.classifiers import EncoderClassifier
        from speechbrain.utils.fetching import FetchConfig

        super().__init__(threads)
        self.encoder = EncoderClassifier.from_hparams(
            source=source,
            fetch_config=FetchConfig(allow_network=online, revision=revision),
            savedir=str(folder),
            run_opts={"device": "cpu"},
        )

    def embed(self, x: Vector) -> Vector:
        speech = self.voiced(x)
        if len(speech) < RATE:
            raise ValueError("Repeat with more speech")
        return self.embed_voiced(speech)

    def embed_voiced(self, speech: Vector) -> Vector:
        import torch

        with torch.inference_mode(), timed("ecapa"):
            return unit(
                self.encoder.encode_batch(torch.from_numpy(speech)[None, :])
                .flatten()
                .numpy()
            )


def unit(v: Vector) -> Vector:
    norm = np.linalg.norm(v)
    if not np.isfinite(norm) or norm < 1e-8:
        raise ValueError("Invalid embedding")
    return v / norm
