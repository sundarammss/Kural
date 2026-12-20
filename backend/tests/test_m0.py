from unittest.mock import Mock

import numpy as np
import pytest
import soundfile as sf

from scripts.audio import decode, unit
from scripts.policy import check, local
from scripts.router import gate


def test_real_strands_and_cedar():
    local()
    assert check(2, "broken") == "error"


@pytest.mark.parametrize("data", [b"", b"invalid"])
def test_invalid(tmp_path, data):
    path = tmp_path / "bad"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        decode(path)


@pytest.mark.parametrize("duration,volume", [(0.2, 0.2), (2, 0), (21, 0.2), (2, 1.5)])
def test_reject(tmp_path, duration, volume):
    path = tmp_path / "test.wav"
    sf.write(path, np.sin(np.arange(int(16000 * duration))) * volume, 16000)
    with pytest.raises(ValueError):
        decode(path)


def test_normalize(tmp_path):
    path = tmp_path / "test.wav"
    sf.write(path, np.tile(0.2 * np.sin(np.arange(96000)), (2, 1)).T, 48000)
    x = decode(path)
    assert x.shape == (32000,) and x.dtype == np.float32


def test_gate_with_synthetic_vectors():
    refs = [np.array([1.0, v]) for v in (0, 0.01, 0.02)]
    send = Mock()
    with pytest.raises(PermissionError):
        gate(refs, np.array([0.0, 1.0]), 0.9, unit, send)
    with pytest.raises(ValueError):
        gate(refs, refs[0], 0.9, unit, send)
    send.assert_not_called()
    command = np.array([1.0, 0.03])
    gate(refs, command, 0.9, unit, send)
    send.assert_called_once_with(command)


def test_cached_audio_models(monkeypatch):
    """Opt-in regression with public files only. Never downloads or calls a provider."""
    import os

    from scripts.audio import ROOT, Speaker, whisper

    if os.getenv("M0_PUBLIC_FIXTURES") != "1":
        pytest.skip("Enable with M0_PUBLIC_FIXTURES=1 after preparing public fixtures")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    folder = ROOT / "probes"
    speaker = Speaker()
    x = decode(folder / "a.webm")
    y = decode(folder / "b.wav")
    first = speaker.embed(x)
    second = speaker.embed(y)
    assert first.shape == second.shape == (192,)
    assert np.isclose(np.linalg.norm(first), 1)
    assert -1 <= first @ second <= 1
    send = Mock()
    with pytest.raises(ValueError, match="more speech"):
        gate(
            [x, y, decode(folder / "other.wav")],
            decode(folder / "noise.wav"),
            1.0,
            speaker.embed,
            send,
        )
    send.assert_not_called()
    segments, info = whisper().transcribe(decode(folder / "jfk.flac"), beam_size=1)
    assert "country" in " ".join(s.text for s in segments).lower()
    assert info.language == "en"
