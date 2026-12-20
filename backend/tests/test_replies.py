import json

import httpx
import pytest
from test_voice import config

from app.core import Failure
from app.replies import DeepgramTTS, summary


def test_readback():
    job = {
        "state": "COMPLETED",
        "verified": True,
        "authorized": True,
        "transcript": "private",
        "due": {"customer": "Kumar", "due_paise": 3010},
    }
    assert summary(job) == "The outstanding balance is 30 rupees and 10 paise."
    for key in ("authorized", "verified", "state"):
        assert summary({**job, key: False}) is None


@pytest.mark.asyncio
async def test_deepgram_speech():
    def respond(request):
        assert request.headers["authorization"] == "Token deepgram-test"
        assert request.url.params["encoding"] == "mp3"
        assert json.loads(request.content) == {"text": "Draft bill"}
        return httpx.Response(
            200, content=b"audio", headers={"content-type": "audio/mpeg"}
        )

    assert (
        await DeepgramTTS(config(), httpx.MockTransport(respond)).speak("Draft bill")
        == b"audio"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "code,expected", [(401, 502), (429, 429), (503, 503), (200, 502), (0, 504)]
)
async def test_failure(code, expected):
    def respond(request):
        if not code:
            raise httpx.ReadTimeout("private")
        return httpx.Response(code, text="private")

    s = config()
    s.max_inference_retries = 0
    with pytest.raises(Failure) as err:
        await DeepgramTTS(s, httpx.MockTransport(respond)).speak("test")
    assert err.value.status == expected
    assert "private" not in str(err.value)
