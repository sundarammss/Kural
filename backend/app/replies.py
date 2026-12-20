"""Short, opt-in readbacks of completed, authorized voice results."""

import asyncio
from contextlib import closing
from time import perf_counter
from typing import Protocol
from urllib.parse import urlsplit

import boto3
import httpx
import structlog
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core import Failure, Settings
from app.identity import Json


def money(value: int) -> str:
    rupees, paise = divmod(value, 100)
    return f"{rupees} rupees" + (f" and {paise} paise" if paise else "")


def summary(job: Json) -> str | None:
    if (
        job.get("state") != "COMPLETED"
        or (not job.get("verified") and job.get("speaker_path") != "free")
        or not job.get("authorized")
    ):
        return None
    if draft := job.get("draft"):
        items = ", ".join(f"{i['quantity']} {i['name']}" for i in draft["items"])
        if len(items) > 300:
            items = f"{len(draft['items'])} lines"
        return f"Draft bill. {items}. Total {money(draft['total_paise'])}. Please review before confirming."
    if charge := job.get("charge"):
        return f"Please review the credit charge of {money(charge['amount_paise'])} before confirming."
    if due := job.get("due"):
        return f"The outstanding balance is {money(due['due_paise'])}."
    if change := job.get("stock_change"):
        return f"Review {change['name']}. New balance would be {change['balance']} {change['unit']}."
    if "low_stock" in job:
        items = job["low_stock"]
        names = ", ".join(item["name"] for item in items[:4])
        return (
            f"{len(items)} low stock items. {names}"
            if items
            else "No ingredients below or at their minimum."
        )
    if stock := job.get("stock"):
        return f"{stock['name']} remaining, {stock['balance']} {stock['unit']}."
    if item := job.get("performance"):
        return f"{item['units']} {item['name']} sold today. Gross sales of {money(item['gross_paise'])}."
    if sales := job.get("sales"):
        return f"{sales['bill_count']} bills totaling {money(sales['total_paise'])}."
    if "price_paise" in job:
        return f"{job['name']} costs {money(job['price_paise'])}."
    return None


class TextToSpeechProvider(Protocol):
    async def speak(self, text: str) -> bytes: ...


def configured(s: Settings) -> bool:
    if s.tts_provider == "aws":
        return s.tts_enabled and bool(
            s.aws_polly_voice_id.strip() and s.aws_polly_engine.strip()
        )
    return deepgram_configured(s)


def deepgram_configured(s: Settings) -> bool:
    try:
        url = urlsplit(s.deepgram_tts_url)
        _ = url.port
    except ValueError:
        return False
    return bool(
        s.tts_enabled
        and s.deepgram_api_key
        and s.deepgram_tts_model.strip()
        and url.scheme == "https"
        and url.hostname
        and url.username is None
        and not url.query
        and not url.fragment
    )


class DeepgramTTS:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.s = settings
        self.transport = transport

    async def speak(self, text: str) -> bytes:
        s = self.s
        if not deepgram_configured(s) or not s.deepgram_api_key:
            raise Failure(503, "Spoken replies unavailable")
        start = perf_counter()
        attempt = 0
        try:
            async with (
                asyncio.timeout(s.tts_timeout_seconds),
                httpx.AsyncClient(
                    transport=self.transport,
                    timeout=httpx.Timeout(
                        s.tts_timeout_seconds, connect=s.connect_timeout_seconds
                    ),
                ) as client,
            ):
                for attempt in range(s.max_inference_retries + 1):
                    async with client.stream(
                        "POST",
                        s.deepgram_tts_url,
                        params={"model": s.deepgram_tts_model, "encoding": "mp3"},
                        headers={
                            "Authorization": "Token "
                            + s.deepgram_api_key.get_secret_value()
                        },
                        json={"text": text},
                    ) as response:
                        code = response.status_code
                        if code == 200:
                            if response.headers.get("content-type", "").split(";")[
                                0
                            ] not in {"audio/mpeg", "audio/mp3"}:
                                raise Failure(502, "Invalid speech response")
                            data = bytearray()
                            async for chunk in response.aiter_bytes():
                                data.extend(chunk)
                                if len(data) > 2_000_000:
                                    raise Failure(502, "Speech response too large")
                            if not data:
                                raise Failure(502, "Empty speech response")
                            return bytes(data)
                        if code not in (429, 500, 502, 503, 504):
                            raise Failure(502, "Deepgram refused speech synthesis")
                        retry = response.headers.get("Retry-After", "0")
                        if (
                            attempt == s.max_inference_retries
                            or not retry.isdigit()
                            or len(retry) > 1
                            or int(retry) > 3
                        ):
                            raise Failure(
                                429 if code == 429 else 503,
                                "Speech busy. Try again later.",
                            )
                    await asyncio.sleep(max(float(retry), 0.25 * 2**attempt))
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise Failure(504, "Speech synthesis timed out") from exc
        except httpx.HTTPError as exc:
            raise Failure(502, "Speech synthesis failed") from exc
        finally:
            structlog.get_logger().info(
                "deepgram_tts",
                attempts=attempt + 1,
                characters=len(text),
                ms=round((perf_counter() - start) * 1000),
            )
        raise Failure(503, "Speech unavailable")


class AmazonPolly:
    def __init__(self, settings: Settings):
        self.s = settings

    def _synthesize(self, text: str) -> bytes:
        s = self.s
        config = Config(
            connect_timeout=s.connect_timeout_seconds,
            read_timeout=s.tts_timeout_seconds,
            retries={"total_max_attempts": 1},
        )
        with closing(
            boto3.Session().client("polly", region_name=s.aws_region, config=config)
        ) as client:
            result = client.synthesize_speech(
                Text=text,
                TextType="text",
                VoiceId=s.aws_polly_voice_id,
                Engine=s.aws_polly_engine,
                OutputFormat="mp3",
            )
            with closing(result["AudioStream"]) as stream:
                if result.get("ContentType") != "audio/mpeg":
                    raise Failure(502, "Invalid speech response")
                data = bytearray()
                for chunk in stream.iter_chunks(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise Failure(502, "Speech response too large")
                if not data:
                    raise Failure(502, "Empty speech response")
                return bytes(data)

    async def speak(self, text: str) -> bytes:
        if self.s.tts_provider != "aws" or not configured(self.s):
            raise Failure(503, "Spoken replies unavailable")
        try:
            async with asyncio.timeout(self.s.tts_timeout_seconds):
                return await asyncio.to_thread(self._synthesize, text)
        except TimeoutError as exc:
            raise Failure(504, "Speech synthesis timed out") from exc
        except (BotoCoreError, ClientError, OSError, KeyError, ValueError) as exc:
            raise Failure(502, "Amazon Polly synthesis failed") from exc


def provider(s: Settings) -> TextToSpeechProvider:
    return AmazonPolly(s) if s.tts_provider == "aws" else DeepgramTTS(s)
