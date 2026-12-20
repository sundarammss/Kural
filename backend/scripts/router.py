"""Explicit opt-in transcription check with a verified command."""

import argparse
import asyncio
from pathlib import Path

import numpy as np

from app.core import Failure, Settings
from app.speech import configured, provider
from scripts.audio import Speaker, decode, unit
from scripts.measure import timed


def gate(refs, command, threshold, embed, send):
    if not np.isfinite(threshold) or not 0 < threshold <= 1:
        raise ValueError("Supply an independently calibrated threshold")
    if len(refs) < 3 or any(np.array_equal(x, command) for x in refs):
        raise ValueError("Need separate reference and command clips")
    if any(np.array_equal(x, y) for i, x in enumerate(refs) for y in refs[:i]):
        raise ValueError("Duplicate reference")
    profile = unit(np.mean([embed(x) for x in refs], axis=0))
    score = float(profile @ embed(command))
    if not np.isfinite(score) or score < threshold:
        raise PermissionError("Rejected locally")
    return send(command)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--reference", type=Path, nargs=3)
    p.add_argument("--command", type=Path)
    p.add_argument("--consent-to-upload-command", action="store_true")
    p.add_argument("--show-text", action="store_true")
    a = p.parse_args()
    if not (a.command and a.reference and a.consent_to_upload_command):
        p.error("Provide three references, a separate command and explicit consent")
    settings = Settings()
    if not configured(settings) or settings.voice_accept_threshold is None:
        p.error("Configure the selected STT provider and VOICE_ACCEPT_THRESHOLD")

    def send(audio):
        with timed(f"{settings.stt_provider}_stt"):
            try:
                text = asyncio.run(provider(settings).transcribe(audio))
            except Failure as exc:
                raise SystemExit(str(exc)) from exc
        print("characters", len(text))
        if a.show_text:
            print(text)

    with timed("command"):
        gate(
            [decode(x) for x in a.reference],
            decode(a.command),
            settings.voice_accept_threshold,
            Speaker().embed,
            send,
        )


if __name__ == "__main__":
    main()
