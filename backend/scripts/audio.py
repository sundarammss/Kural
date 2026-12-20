"""Run from backend with uv run python -m scripts.audio --help."""

import argparse
import os
from pathlib import Path

import numpy as np

from app.audio import RATE, decode_bytes, unit
from app.audio import Speaker as Encoder
from scripts.measure import timed

__all__ = ["RATE", "Speaker", "decode", "unit", "whisper"]
ROOT = Path(os.getenv("MODEL_DIR", "models"))
THREADS = int(os.getenv("CPU_THREADS", "2"))


def decode(path):
    limit = int(os.getenv("MAX_AUDIO_BYTES", "4000000"))
    with Path(path).open("rb") as f:
        data = f.read(limit + 1)
    return decode_bytes(data, limit, int(os.getenv("MAX_AUDIO_SECONDS", "20")))


class Speaker(Encoder):
    def __init__(self):
        super().__init__(
            os.getenv("SPEAKER_MODEL_ID", "speechbrain/spkrec-ecapa-voxceleb"),
            ROOT / "ecapa",
            THREADS,
            revision=os.getenv("SPEAKER_MODEL_REVISION")
            or "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286",
            online=os.getenv("HF_HUB_OFFLINE") != "1",
        )


def whisper():
    from faster_whisper import WhisperModel

    return WhisperModel(
        os.getenv("WHISPER_MODEL", "tiny"),
        device="cpu",
        compute_type="int8",
        cpu_threads=THREADS,
        download_root=str(ROOT / "whisper"),
        local_files_only=os.getenv("HF_HUB_OFFLINE") == "1",
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["decode", "speaker", "whisper"])
    p.add_argument(
        "paths",
        type=Path,
        nargs="+",
        help="For speaker, first is reference, remaining are probes",
    )
    p.add_argument("--repeat", type=int, default=2)
    p.add_argument("--show-text", action="store_true")
    a = p.parse_args()
    with timed("decode"):
        clips = [decode(f) for f in a.paths]
    print("mono float32 16000 Hz seconds", [len(x) / RATE for x in clips])
    if a.mode == "decode":
        return
    with timed("load"):
        model = Speaker() if a.mode == "speaker" else whisper()
    for i in range(a.repeat):
        if a.mode == "speaker":
            vectors = [model.embed(x) for x in clips]
            print("dimensions", vectors[0].size)
            with timed("cosine"):
                scores = [float(np.clip(vectors[0] @ v, -1, 1)) for v in vectors[1:]]
            print("reference vs probes", scores)
        else:
            for x in clips:
                with timed("whisper_int8"):
                    segments, info = model.transcribe(x, beam_size=1)
                    transcript = "".join(s.text for s in segments).strip()
                if not transcript:
                    raise ValueError("No transcription")
                print(info.language, len(transcript), transcript if a.show_text else "")


if __name__ == "__main__":
    main()
