"""Short authorization transactions around a single bounded CPU worker."""

import asyncio
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from time import perf_counter, time
from typing import TypeVar

import structlog
from pydantic import SecretStr
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import proposals, replies, speech
from app.agent import AgentModelProvider, RouterAgent
from app.audio import SpeechDetector
from app.authorization import Actor, FreeTurn, Target, VoiceProof, decide, require
from app.core import Failure, Settings, transaction
from app.diarization import MODEL, Identification, Pyannote
from app.identity import Json, authenticate, current, iso
from app.models import Grant, VoiceCommand, VoiceProfile

T = TypeVar("T")


@dataclass(frozen=True)
class Credentials:
    token: str
    request_id: str


@dataclass(frozen=True)
class OwnerReference:
    session_id: str
    profile_id: str
    binding: speech.Binding
    key: SecretStr | None
    expires: int
    reference: speech.CloudReference


class Voice:
    def __init__(self, engine: Engine, settings: Settings):
        self.engine = engine
        self.s = settings
        self.encoder: speech.Detector | None = None
        self.diarizer = Pyannote(settings)
        self.tts: replies.TextToSpeechProvider = replies.provider(settings)
        self.provider: speech.SpeechToTextProvider = speech.provider(settings)
        self.agent: AgentModelProvider = RouterAgent(settings)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kural-speech")
        self.busy = False
        self.owner_reference: OwnerReference | None = None
        self.jobs: dict[tuple[str, str], Json] = {}
        self.tasks: set[asyncio.Task[None]] = set()

    async def close(self) -> None:
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self.jobs.clear()
        await asyncio.to_thread(self.pool.shutdown)

    @contextmanager
    def scope(self, credentials: Credentials) -> Iterator[tuple[Session, Actor]]:
        with transaction(self.engine) as db:
            db.info["request_id"] = credentials.request_id
            actor = authenticate(db, self.s, credentials.token)
            yield db, actor

    def check_provider(self) -> None:
        if not self.s.pyannote_api_key:
            raise Failure(503, "Configure PYANNOTE_API_KEY for voice identification.")

    def status(self, credentials: Credentials) -> Json:
        with self.scope(credentials) as (db, a):
            require(db, a, "Self", Target.employee(a.employee))
            row = profile(db, a)
            reason = None
            try:
                self.check_provider()
                speech.key(self.s)
            except Failure as exc:
                reason = str(exc)
            return {
                "enrolled": bool(
                    row
                    and row.model == MODEL
                    and row.key_version == self.s.voice_key_version
                ),
                "needs_replacement": bool(
                    row
                    and (
                        row.model != MODEL
                        or row.key_version != self.s.voice_key_version
                    )
                ),
                "created_at": iso(row.created) if row else None,
                "configuration_error": reason,
                "verification_provider": "pyannoteAI",
                "stt_provider": "Amazon Transcribe Streaming"
                if self.s.stt_provider == "aws"
                else "Deepgram",
                "tts_provider": "Amazon Polly"
                if self.s.tts_provider == "aws"
                else "Deepgram",
                "tts": replies.configured(self.s),
                "cloud": speech.configured(self.s),
                "agent": bool(self.s.openrouter_api_key and self.s.agent_model.strip()),
                "max_seconds": self.s.max_audio_seconds,
            }

    def clear_owner_reference(self, employee_id: str) -> None:
        cached = self.owner_reference
        if cached and cached.binding.employee == employee_id:
            self.owner_reference = None

    def reference(
        self, actor: Actor, row: VoiceProfile, binding: speech.Binding
    ) -> speech.CloudReference:
        cached = self.owner_reference
        if (
            actor.employee.role == "OWNER"
            and cached
            and (
                cached.session_id == actor.session.id
                and cached.profile_id == row.id
                and cached.binding == binding
                and cached.key == self.s.voice_encryption_key
                and cached.expires > time()
            )
        ):
            return cached.reference
        decoded = speech.open_cloud(self.s, binding, row.ciphertext)
        if actor.employee.role == "OWNER":
            self.owner_reference = OwnerReference(
                actor.session.id,
                row.id,
                binding,
                self.s.voice_encryption_key,
                actor.session.expires,
                decoded,
            )
        return decoded

    def binding(self, actor: Actor) -> speech.Binding:
        return speech.Binding(
            actor.employee.shop_id,
            actor.employee.id,
            MODEL,
            self.s.voice_key_version,
        )

    def warm_owner(self, db: Session, actor: Actor) -> None:
        if actor.employee.role != "OWNER":
            return
        self.clear_owner_reference(actor.employee.id)
        row = profile(db, actor)
        binding = self.binding(actor)
        if row and row.model == binding.model and row.key_version == binding.version:
            try:
                self.reference(actor, row, binding)
            except Failure:
                # A broken biometric profile must leave password login available.
                pass

    def prepare(
        self,
        credentials: Credentials,
        grant: str | None = None,
        command: str | None = None,
    ) -> tuple[str, speech.Binding, VoiceProfile | None, speech.CloudReference | None]:
        with self.scope(credentials) as (db, a):
            target = Target.employee(a.employee)
            if grant is not None:
                proof = db.get(Grant, grant)
                if not decide(
                    db, a, "ManageVoice", target, confirmed=True, grant=proof
                ).allowed:
                    require(
                        db, a, "ManageVoice", target, confirmed=True, grant_id=grant
                    )
            else:
                require(db, a, "Self", target)
            speech.key(self.s)
            self.check_provider()
            row = profile(db, a)
            binding = self.binding(a)
            if grant is None:
                if not row:
                    raise Failure(409, "Enroll your voice first")
                if row.model != binding.model or row.key_version != binding.version:
                    raise Failure(409, "Profile version changed. Replace your profile.")
            if command:
                if not current(db, a):
                    raise Failure(403, "Start a shift first")
                if not speech.configured(self.s):
                    raise Failure(503, "Cloud transcription is not configured")
                db.add(VoiceCommand(session_id=a.session.id, command_id=command))
            reference = (
                self.reference(a, row, binding) if row and grant is None else None
            )
            return a.session.id, binding, row, reference

    def manage(
        self,
        credentials: Credentials,
        grant: str,
        encrypted: bytes | None = None,
        prior_id: str | None = None,
    ) -> Json:
        with self.scope(credentials) as (db, a):
            require(
                db,
                a,
                "ManageVoice",
                Target.employee(a.employee),
                grant_id=grant,
                confirmed=True,
            )
            row = profile(db, a)
            if encrypted and (row.id if row else None) != prior_id:
                raise Failure(409, "Voice profile changed. Start again.")
            if row:
                db.delete(row)
                db.flush()
            if encrypted:
                db.add(
                    VoiceProfile(
                        employee_id=a.employee.id,
                        model=MODEL,
                        key_version=self.s.voice_key_version,
                        ciphertext=encrypted,
                        created=int(time()),
                    )
                )
            self.clear_owner_reference(a.employee.id)
            return {"enrolled": bool(encrypted)}

    async def infer(self, work: Callable[[speech.Detector], T]) -> T:
        if self.busy:
            raise Failure(429, "Speech worker busy. Retry shortly.")
        self.busy = True

        def run() -> T:
            if self.encoder is None:
                try:
                    self.encoder = SpeechDetector(self.s.cpu_threads)
                except Exception as exc:
                    raise Failure(
                        503, "Enrollment speech detector unavailable"
                    ) from exc
            return work(self.encoder)

        task = asyncio.get_running_loop().run_in_executor(self.pool, run)

        def release(future: asyncio.Future[T]) -> None:
            self.busy = False
            if not future.cancelled():
                future.exception()

        task.add_done_callback(release)
        try:
            return await asyncio.wait_for(
                asyncio.shield(task), self.s.local_inference_timeout_seconds
            )
        except TimeoutError as exc:
            raise Failure(504, "Speaker check timed out") from exc
        except ValueError as exc:
            raise Failure(
                422, "Repeat with clear speech for at least two seconds."
            ) from exc
        except Failure:
            raise
        except Exception as exc:
            raise Failure(503, "Speaker processing failed") from exc

    async def check_enrollment_sample(self, clip: bytes) -> Json:
        _, voiced = await self.infer(
            lambda encoder: speech.enrollment_sample(self.s, encoder, clip)
        )
        return {"speech_seconds": round(len(voiced) / speech.RATE, 2)}

    async def register(self, c: Credentials, grant: str, clips: list[bytes]) -> Json:
        _, binding, prior, _ = await asyncio.to_thread(self.prepare, c, grant)
        audio, hashes = await self.infer(
            lambda detector: speech.enrollment_audio(self.s, detector, clips)
        )
        voiceprint = await self.diarizer.voiceprint(audio)
        ciphertext = speech.seal_cloud(self.s, binding, hashes, voiceprint)
        return await asyncio.to_thread(
            self.manage, c, grant, ciphertext, prior.id if prior else None
        )

    def recheck(
        self,
        c: Credentials,
        profile_id: str,
        command: str | None = None,
        verified: bool = False,
    ) -> None:
        with self.scope(c) as (db, a):
            row = profile(db, a)
            if not row or row.id != profile_id:
                raise Failure(409, "Voice profile changed")
            if command:
                proof = (
                    VoiceProof(a.session.id, command, int(time()) + 10)
                    if verified
                    else None
                )
                require(
                    db,
                    a,
                    "Transcribe",
                    Target.employee(a.employee),
                    command_id=command,
                    voice=proof,
                )
            else:
                require(db, a, "Self", Target.employee(a.employee))

    async def identify(
        self, reference: speech.CloudReference, clip: bytes
    ) -> Identification:
        audio = await asyncio.to_thread(speech.command_audio, self.s, reference, clip)
        return await self.diarizer.identify(
            audio, reference.voiceprint.get_secret_value()
        )

    async def test(self, c: Credentials, clip: bytes) -> Json:
        _, _, row, reference = await asyncio.to_thread(self.prepare, c)
        if not row or reference is None:
            raise Failure(409, "Missing profile")
        result = await self.identify(reference, clip)
        await asyncio.to_thread(self.recheck, c, row.id)
        return {"state": result.verdict, **result.feedback()}

    def dispatch(
        self,
        c: Credentials,
        profile_id: str,
        command: str,
        proof: VoiceProof,
        calls: list[proposals.Request],
        previous: proposals.DraftRef | None,
    ) -> Json:
        with self.scope(c) as (db, actor):
            row = profile(db, actor)
            if not row or row.id != profile_id:
                raise Failure(409, "Voice profile changed")
            return proposals.apply(db, actor, self.s, command, proof, calls, previous)

    def resolve_previous(
        self,
        sid: str,
        prior: str | None,
        previous: proposals.DraftRef | None,
        interpret: bool,
    ) -> proposals.DraftRef | None:
        if prior:
            previous_job = self.jobs.get((sid, prior), {})
            draft = previous_job.get("draft")
            if (
                previous
                and draft
                and (previous.id, previous.version) != (draft["id"], draft["version"])
            ):
                raise Failure(409, "Refresh the current bill")
            if not interpret or not draft:
                raise Failure(409, "Voice draft unavailable. Refresh the counter.")
            previous = proposals.DraftRef(
                draft["id"], draft["version"], previous_job.get("last")
            )
        return previous

    def dispatch_free(
        self,
        c: Credentials,
        turn: FreeTurn,
        calls: list[proposals.Request],
        previous: proposals.DraftRef | None,
    ) -> Json:
        with self.scope(c) as (db, actor):
            db.add(
                VoiceCommand(session_id=actor.session.id, command_id=turn.command_id)
            )
            return proposals.apply(
                db, actor, self.s, turn.command_id, turn, calls, previous
            )

    async def free_command(
        self,
        c: Credentials,
        turn: FreeTurn,
        text: str,
        prior: str | None,
        previous: proposals.DraftRef | None,
    ) -> Json:
        if not (self.s.openrouter_api_key and self.s.agent_model.strip()):
            raise Failure(503, "Agent unavailable. Use manual entry.")
        previous = self.resolve_previous(turn.session_id, prior, previous, True)
        calls = await self.agent.interpret(turn.employee_id, text)
        result = await asyncio.to_thread(self.dispatch_free, c, turn, calls, previous)
        state: Json = {
            **result,
            "command_id": turn.command_id,
            "verified": False,
            "speaker_path": "free",
            "state": "COMPLETED",
            "authorized": True,
            "can_speak": replies.configured(self.s),
            "actions": [call.action for call in calls],
            "transcript": text,
        }
        index = (turn.session_id, turn.command_id)
        self.jobs[index] = {**state, "_shift": turn.shift_id}
        asyncio.get_running_loop().call_later(240, self.jobs.pop, index, None)
        return state

    async def submit(
        self,
        c: Credentials,
        command: str,
        clip: bytes,
        interpret: bool = False,
        prior: str | None = None,
        previous: proposals.DraftRef | None = None,
    ) -> Json:
        if interpret and not (self.s.openrouter_api_key and self.s.agent_model.strip()):
            raise Failure(503, "Agent unavailable. Use manual entry.")
        if self.tasks or self.busy:
            raise Failure(429, "Speech worker busy")
        sid, binding, row, reference = await asyncio.to_thread(
            self.prepare, c, None, command
        )
        if not row or reference is None:
            raise Failure(409, "Missing profile")
        previous = self.resolve_previous(sid, prior, previous, interpret)
        index = (sid, command)
        state: Json = {"state": "VERIFYING", "verified": False, "command_id": command}
        self.jobs[index] = state
        task = asyncio.create_task(
            self.process(
                c,
                command,
                state,
                binding,
                row,
                reference,
                clip,
                sid,
                interpret,
                previous,
            )
        )
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        asyncio.get_running_loop().call_later(240, self.jobs.pop, index, None)
        return state.copy()

    async def process(
        self,
        c: Credentials,
        command: str,
        state: Json,
        binding: speech.Binding,
        row: VoiceProfile,
        reference: speech.CloudReference,
        clip: bytes,
        sid: str,
        interpret: bool,
        previous: proposals.DraftRef | None,
    ) -> None:
        start = perf_counter()
        try:
            check = await self.identify(reference, clip)
            verdict, audio = check.verdict, check.audio
            state.update(speaker_path="pyannote", **check.feedback())
            if verdict != "VERIFIED":
                try:
                    await asyncio.to_thread(self.recheck, c, row.id, command, False)
                except Failure as exc:
                    if exc.status != 403:
                        raise
                state.update(state=verdict, stopped_at="VERIFYING")
                return
            await asyncio.to_thread(self.recheck, c, row.id, command, True)
            proof = VoiceProof(
                sid,
                command,
                int(
                    time()
                    + self.s.stt_timeout_seconds
                    + self.s.agent_timeout_seconds
                    + 5
                ),
            )
            state.update(state="TRANSCRIBING", verified=True)
            text = await self.provider.transcribe(
                audio, partial=lambda value: state.update(transcript=value)
            )
            await asyncio.to_thread(self.recheck, c, row.id)
            state.update(transcript=text)
            if interpret:
                state.update(state="INTERPRETING")
                calls = await self.agent.interpret(binding.employee, text)
                state.update(
                    state="AUTHORIZING", actions=[call.action for call in calls]
                )
                result = await asyncio.to_thread(
                    self.dispatch, c, row.id, command, proof, calls, previous
                )
                state.update(
                    result,
                    authorized=True,
                    can_speak=replies.configured(self.s),
                    _profile=row.id,
                )
            state.update(state="COMPLETED")
        except Failure as exc:
            if exc.status == 403:
                state.update(authorized=False)
            state.update(state="ERROR", message=str(exc), code=exc.status)
        except Exception:  # noqa: BLE001 - never expose provider or model payloads
            state.update(state="ERROR", message="Speech unavailable. Use manual entry.")
        finally:
            structlog.get_logger().info(
                "speech_command",
                state=state["state"],
                stopped_at=state.get("stopped_at"),
                ms=round((perf_counter() - start) * 1000),
                request_id=c.request_id,
            )

    def reply_text(self, c: Credentials, command: str) -> str:
        with self.scope(c) as (db, a):
            require(db, a, "Self", Target.employee(a.employee))
            job = self.jobs.get((a.session.id, command))
            if not job or not job.get("can_speak"):
                raise Failure(404, "Reply unavailable")
            shift = current(db, a)
            if not shift:
                raise Failure(403, "Start a shift first")
            if job.get("speaker_path") == "free":
                require(db, a, "FreeTranscribe", Target.employee(a.employee))
                if job.get("_shift") != shift.id:
                    raise Failure(404, "Reply unavailable")
            else:
                row = profile(db, a)
                if not row or row.id != job.get("_profile"):
                    raise Failure(404, "Reply unavailable")
            text = replies.summary(job)
            if not text:
                raise Failure(404, "Reply unavailable")
            return text

    def authorize_dictation(self, c: Credentials) -> FreeTurn:
        with self.scope(c) as (db, a):
            require(db, a, "FreeTranscribe", Target.employee(a.employee))
            shift = current(db, a)
            if not shift:
                raise Failure(403, "Start a shift first")
            return FreeTurn(a.session.id, a.employee.id, shift.id, c.request_id)

    def session_id(self, c: Credentials) -> str:
        with self.scope(c) as (db, a):
            require(db, a, "Self", Target.employee(a.employee))
            return a.session.id


def profile(db: Session, actor: Actor) -> VoiceProfile | None:
    return db.scalar(
        select(VoiceProfile).where(VoiceProfile.employee_id == actor.employee.id)
    )
