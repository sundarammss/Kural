"""Real SDK and Cedar. Only the remote SSE model responses are simulated."""

import asyncio
import json
from time import time

import httpx2
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from test_checkout import pos as pos  # noqa: PLC0414 - shared pytest fixture

from app.agent import RouterAgent
from app.authorization import VoiceProof
from app.core import Failure, Settings, transaction
from app.identity import authenticate
from app.models import AuditLog
from app.proposals import DraftRef, Request, apply, match


def stream(calls):
    events = []
    for i, (name, args) in enumerate(calls):
        events.append(
            {
                "tool_calls": [
                    {
                        "index": i,
                        "id": f"call_{i}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                ]
            }
        )
    events.append({})
    chunks = []
    for delta in events:
        payload = {
            "id": "chatcmpl-test",
            "model": "test",
            "object": "chat.completion.chunk",
            "created": 123,
            "choices": [
                {
                    "index": 0,
                    "delta": delta,
                    "finish_reason": None if delta else "tool_calls",
                }
            ],
        }
        chunks.append("data: " + json.dumps(payload) + "\n\n")
    return httpx2.Response(
        200,
        headers={"Content-Type": "text/event-stream"},
        content="".join(chunks) + "data: [DONE]\n\n",
    )


def settings(**kw):
    return Settings(
        jwt_secret="t" * 48,
        agent_model="test",
        openrouter_api_key="fake",
        openrouter_base_url="https://example.invalid/api/v1",
        **kw,
    )


def add(product="tea", quantity=2):
    return ("add_item", {"product": product, "quantity": quantity})


@pytest.mark.asyncio
async def test_strands():
    seen = []

    def send(req):
        seen.append(req.url.path)
        if len(seen) == 1:
            return httpx2.Response(429, headers={"retry-after": "0.01"})
        return stream([add(), add("kaapi", 1), add("வடை", 3)])

    model = RouterAgent(settings(max_inference_retries=1), httpx2.MockTransport(send))
    calls = await model.interpret("abc", "Rendu tea, oru coffee, moonu vadai")
    assert [c.quantity for c in calls] == [2, 1, 3]
    assert seen == ["/api/v1/chat/completions"] * 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        [add(), add()],
        [add(quantity="2")],
        [("add_item", {"quantity": 1, "product": "tea", "price": 1})],
        [("confirm_bill", {})],
        [("add_item", {"quantity": 1, "product": "tea", "employee_id": "x"})],
        [add(), ("confirm_bill", {})],
    ],
)
async def test_tool_rejection(bad):
    model = RouterAgent(
        settings(max_tool_calls=1), httpx2.MockTransport(lambda req: stream(bad))
    )
    with pytest.raises(Failure) as err:
        await model.interpret("a", "order")
    assert err.value.status == 422


@pytest.mark.asyncio
async def test_timeout():
    async def slow(req):
        await asyncio.sleep(1)
        return stream([add()])

    with pytest.raises(Failure) as err:
        await RouterAgent(
            settings(agent_timeout_seconds=0.05), httpx2.MockTransport(slow)
        ).interpret("abc", "order")
    assert err.value.status == 504


def test_validation():
    for extra in (
        {"quantity": 0},
        {"quantity": 1000},
        {"quantity": True},
        {"employee": "a"},
        {"price_paise": 1},
        {"role": "OWNER"},
    ):
        with pytest.raises(ValidationError):
            Request.model_validate(
                {"action": "add_item", "product": "tea", "quantity": 1, **extra}
            )
    for name in ["unknown", "lemon tea"]:
        with pytest.raises(Failure):
            match(name, [{"name": "Lemon teas"}, {"name": "Lemon teaa"}])


def turn(pos, requests, previous=None, headers=None, wrong=False):
    with transaction(pos.engine) as db:
        actor = authenticate(
            db, pos.settings, (headers or pos.cash)["Authorization"][7:]
        )
        proof = VoiceProof(
            "wrong" if wrong else actor.session.id, "cmd", int(time()) + 10
        )
        return apply(db, actor, pos.settings, "cmd", proof, requests, previous)


def test_pronunciation_matches_only_unique_catalog_items():
    menu = [{"name": "Bajji"}, {"name": "Coffee"}, {"name": "Vadai"}]
    assert match("Budji!", menu) == menu[0]
    assert match("cofee", menu) == menu[1]
    assert match("wadai", menu) == menu[2]
    assert match("budji", [*menu, {"name": "Budji"}])["name"] == "Budji"
    with pytest.raises(Failure, match="clarify"):
        match("budji", [*menu, {"name": "Bhaji"}])
    with pytest.raises(Failure, match="Unknown"):
        match("budji", menu[1:])


def test_misheard_snack_draft(pos):
    before = pos.balances()
    result = turn(
        pos,
        [
            Request(action="add_item", product="budji", quantity=2),
            Request(action="add_item", product="tea", quantity=1),
        ],
    )
    assert result["draft"]["total_paise"] == 3200
    preview = pos.preview(result["draft"])
    assert pos.balances() == before
    assert pos.confirm(preview).status_code == 200
    assert pos.confirm(preview).status_code == 200
    assert pos.balances()["Bajji"] == before["Bajji"] - 2


def test_draft(pos):
    initial = pos.balances()
    calls = [
        Request(action="add_item", product=name, quantity=q)
        for name, q in [("டீ", 2), ("kaapi", 1), ("Vadai", 3)]
    ]
    with pytest.raises(Failure):
        turn(pos, calls, wrong=True)
    result = turn(pos, calls)
    draft = result["draft"]
    assert draft["total_paise"] == 7400
    ref = DraftRef(draft["id"], draft["version"], result["last"])
    correct = [Request(action="set_quantity", product="last", quantity=2)]
    with pytest.raises(Failure):
        turn(pos, correct, ref, pos.manager)
    changed = turn(pos, correct, ref)
    assert changed["draft"]["total_paise"] == 6400
    with pytest.raises(Failure):
        turn(pos, correct, ref)
    assert (
        turn(
            pos,
            [Request(action="remove_item", product="last")],
            DraftRef(ref.id, 2, ref.last),
        )["draft"]["total_paise"]
        == 4400
    )
    assert pos.balances() == initial
    assert turn(pos, [Request(action="get_sales")])["sales"]["bill_count"] == 0
    assert (
        turn(pos, [Request(action="check_stock", product="milk")])["stock"]["balance"]
        == 20000
    )
    with pytest.raises(Failure):
        turn(pos, [Request(action="export_report")])
    with transaction(pos.engine) as db:
        assert db.scalar(
            select(AuditLog).filter_by(
                channel="VOICE", action="ExportReport", outcome="DENY"
            )
        )
        assert db.scalar(
            select(AuditLog).filter_by(
                channel="VOICE", action="CreateDraft", outcome="ALLOW"
            )
        )


def test_voice_to_draft(pos, monkeypatch):
    """Synthetic mic encoder and model responses, real session, SDK, policies and draft."""
    from time import sleep
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from pydantic import SecretStr
    from test_checkout import PASSWORD, ROOT
    from test_voice import COMMAND, PROFILE, Encoder, config, files, mock_pyannote, wav

    c = pos.client
    v = c.app.state.voice
    s = pos.settings
    synthetic = config()
    s.voice_accept_threshold = 0.7
    s.voice_reject_threshold = 0.2
    s.voice_encryption_key = synthetic.voice_encryption_key
    s.openrouter_api_key = synthetic.openrouter_api_key
    s.deepgram_api_key = synthetic.deepgram_api_key
    s.agent_model = "test"
    s.pyannote_api_key = SecretStr("test")
    v.diarizer = mock_pyannote()
    v.encoder = Encoder()
    transcripts = iter(
        [
            "Rendu tea, oru coffee, moonu vadai",
            "Make that two instead",
            "Email the sales report",
            "Make it three vadai",
            "Add one tea",
            "Add one tea",
        ]
    )

    async def deepgram(url, **kwargs):
        assert kwargs["additional_headers"]["Authorization"] == "Token deepgram-test"
        ws = AsyncMock()
        ws.__aiter__.return_value = [
            json.dumps(
                {
                    "type": "Results",
                    "is_final": True,
                    "channel": {"alternatives": [{"transcript": next(transcripts)}]},
                }
            ),
            json.dumps({"type": "Metadata"}),
        ]
        return ws

    monkeypatch.setattr("app.speech.connect", deepgram)
    responses = iter(
        [
            [add(), add("coffee", 1), add("vadai", 3)],
            [("set_quantity", {"product": "last", "quantity": 2})],
            [("export_report", {})],
            [("set_quantity", {"product": "vadai", "quantity": 3})],
            [add("tea", 1)],
            [add("tea", 1)],
        ]
    )

    def chat(req):
        assert req.headers["authorization"] == "Bearer dummy"
        assert "deepgram-test" not in req.content.decode()
        return stream(next(responses))

    v.agent = RouterAgent(s, httpx2.MockTransport(chat))
    with transaction(pos.engine) as db:
        eid = authenticate(db, s, pos.cash["Authorization"][7:]).employee.id
    grant = c.post(
        ROOT + "/auth/step-up",
        headers=pos.cash,
        json={"password": PASSWORD, "action": "ManageVoice", "resource_id": eid},
    ).json()["grant_id"]
    r = c.post(
        PROFILE,
        headers={
            **pos.cash,
            "X-Grant-ID": grant,
            "X-Confirm": "yes",
            "X-Enrollment-Consent": "yes",
            "X-Pyannote-Consent": "yes",
        },
        files=files(*[wav(n) for n in range(48000, 48003)]),
    )
    assert r.status_code == 200

    def run(n, prior=None, draft=None):
        uid = str(uuid4())
        headers = {
            **pos.cash,
            "X-Command-ID": uid,
            "X-Interpret": "yes",
            "X-Pyannote-Consent": "yes",
            "X-Transcription-Consent": "yes",
        }
        if draft:
            headers.update(
                {"X-Draft-ID": draft["id"], "X-Draft-Version": str(draft["version"])}
            )
        if prior:
            headers["X-Previous-Command"] = prior
        r = c.post(COMMAND, headers=headers, files=files(wav(n)))
        assert r.status_code == 202, r.text
        for _ in range(200):
            job = c.get(COMMAND + "/" + uid, headers=pos.cash).json()
            if job["state"] in {"REJECTED", "COMPLETED", "ERROR"}:
                return job
            sleep(0.03)
        pytest.fail("job timed out")

    before = pos.balances()
    v.tts.speak = AsyncMock(return_value=b"mp3")

    def reply(job, auth):
        return c.post(
            COMMAND + "/" + job["command_id"] + "/reply",
            headers={**auth, "X-Speech-Consent": "yes"},
        )

    rejected = run(18000)
    assert rejected["state"] == "REJECTED"
    assert reply(rejected, pos.cash).status_code == 404
    v.diarizer.identify.assert_awaited_once()
    first = run(17000)
    assert first.get("authorized"), first
    assert first["speaker_path"] == "pyannote"
    assert first["transcript"] == "Rendu tea, oru coffee, moonu vadai"
    assert first["draft"]["total_paise"] == 7400
    assert "_profile" not in first
    assert reply(first, pos.manager).status_code == 404
    assert (
        c.post(
            COMMAND + "/" + first["command_id"] + "/reply", headers=pos.cash
        ).status_code
        == 422
    )
    v.tts.speak.assert_not_awaited()
    audio = reply(first, pos.cash)
    assert audio.content == b"mp3"
    assert audio.headers["cache-control"] == "no-store"
    assert "74 rupees" in v.tts.speak.await_args.args[0]
    changed = run(17001, first["command_id"])
    assert changed["draft"]["total_paise"] == 6400
    assert changed["draft"]["id"] == first["draft"]["id"]
    assert run(17002)["authorized"] is False
    restored = run(17003, draft=changed["draft"])["draft"]
    assert restored["id"] == first["draft"]["id"]
    assert run(17004, draft=changed["draft"])["code"] == 409
    other = pos.draft(auth=pos.manager)
    assert run(17005, draft=other)["code"] == 403
    assert pos.balances() == before
    assert v.diarizer.identify.await_count == 7
    preview = pos.preview(restored, "Cash")
    receipt = pos.confirm(preview).json()
    assert receipt["total_paise"] == 7400
    assert pos.confirm(preview).json() == receipt
    assert pos.get("/reports/sales", pos.owner)["total_paise"] == 7400
    assert (
        "₹74.00"
        in c.get(ROOT + "/bills/" + receipt["id"] + "/invoice", headers=pos.cash).text
    )
    after = pos.balances()
    assert {k: v - after[k] for k, v in before.items() if v != after[k]} == {
        "Milk": 260,
        "Sugar": 30,
        "Coffee powder": 5,
        "Tea powder": 6,
        "Vadai": 3,
    }
    with transaction(pos.engine) as db:
        assert (
            len(
                db.scalars(
                    select(AuditLog).filter_by(action="ConfirmBill", outcome="ALLOW")
                ).all()
            )
            == 1
        )
        assert db.scalar(
            select(AuditLog).filter_by(
                action="ExportReport", channel="VOICE", outcome="DENY"
            )
        )
    s.deepgram_api_key = None
    assert (
        pos.confirm(pos.preview(pos.draft([pos.item("Tea", 1)])), "manual").status_code
        == 200
    )
    assert pos.get("/reports/sales", pos.owner)["total_paise"] == 8600
    assert (
        c.get(COMMAND + "/" + first["command_id"], headers=pos.owner).status_code == 404
    )


@pytest.mark.asyncio
async def test_live_proposal(pos):
    """Opt-in only. The only outbound input is a synthetic text order."""
    import os

    if os.getenv("M6_LIVE") != "1":
        pytest.skip("Set M6_LIVE=1 with configured OpenRouter credentials")
    if not pos.settings.openrouter_api_key or not pos.settings.agent_model:
        pytest.fail("Configure OPENROUTER_API_KEY and AGENT_MODEL")
    with transaction(pos.engine) as db:
        eid = authenticate(db, pos.settings, pos.cash["Authorization"][7:]).employee.id
    initial_stock = pos.balances()
    calls = await RouterAgent(pos.settings).interpret(
        eid, "Rendu tea, oru coffee, moonu vadai."
    )
    assert [call.action for call in calls] == ["add_item"] * 3
    draft = turn(pos, calls)["draft"]
    assert draft["status"] == "DRAFT"
    assert draft["tender"] is None
    assert pos.balances() == initial_stock
    assert draft["total_paise"] == 7400
    assert {r["name"]: r["quantity"] for r in draft["items"]} == {
        "Tea": 2,
        "Coffee": 1,
        "Vadai": 3,
    }


@pytest.mark.asyncio
async def test_rate_limit():
    seen = []

    def limited(req):
        seen.append(1)
        return httpx2.Response(429, json={"error": {"message": "limited"}})

    agent = RouterAgent(
        settings(max_inference_retries=0), httpx2.MockTransport(limited)
    )
    with pytest.raises(Failure) as err:
        await agent.interpret("abc", "order")
    assert err.value.status == 429
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_cedar_intervention(monkeypatch, tmp_path):
    (tmp_path / "agent.cedar").write_text("forbid(principal,action,resource);")
    monkeypatch.setattr("app.agent.ROOT", tmp_path)
    agent = RouterAgent(settings(), httpx2.MockTransport(lambda req: stream([add()])))
    with pytest.raises(Failure) as err:
        await agent.interpret("abc", "tea")
    assert err.value.status == 422


def test_invalid_batch_leaves_draft_unchanged(pos):
    first = turn(pos, [Request(action="add_item", product="tea", quantity=2)])
    draft = first["draft"]
    ref = DraftRef(draft["id"], draft["version"], first["last"])
    with pytest.raises(Failure) as error:
        turn(
            pos,
            [
                Request(action="add_item", product="coffee", quantity=1),
                Request(action="add_item", product="unknown", quantity=1),
            ],
            ref,
        )
    assert error.value.status == 422
    assert turn(pos, [Request(action="current_bill")], ref)["draft"] == draft


@pytest.mark.asyncio
async def test_whole_order(pos):
    items = [add()[1], add("காபி", 1)[1], add("vadai", 3)[1]]

    def send(req):
        return stream([("add_order", {"items": items})])

    agent = RouterAgent(settings(), httpx2.MockTransport(send))
    calls = await agent.interpret("abc", "Rendu tea oru coffee moonu vadai")
    assert turn(pos, calls)["draft"]["total_paise"] == 7400
    agent.s.max_tool_calls = 2
    with pytest.raises(Failure):
        await agent.interpret("abc", "order")
    agent.s.max_tool_calls = 5
    items[1]["price_paise"] = 1
    with pytest.raises(Failure):
        await agent.interpret("abc", "order")


def test_free_agent(pos, monkeypatch):
    from unittest.mock import AsyncMock

    from pydantic import SecretStr

    from app import dictation
    from app.replies import summary

    v = pos.client.app.state.voice
    v.s.openrouter_api_key = SecretStr("test")
    v.s.agent_model = "test"
    v.agent.interpret = AsyncMock()
    v.diarizer.identify = AsyncMock()
    monkeypatch.setattr(dictation, "relay", AsyncMock(return_value="final speech"))

    def run(auth, call, **extra):
        v.agent.interpret.return_value = [call]
        with pos.client.websocket_connect("/api/v1/voice/dictation") as ws:
            ws.send_json(
                {
                    "token": auth["Authorization"][7:],
                    "consent": True,
                    "interpret": True,
                    **extra,
                }
            )
            assert ws.receive_json() == {"transcript": "final speech"}
            return ws.receive_json()

    before = pos.balances()
    first = run(pos.cash, Request(action="add_item", product="tea", quantity=2))["job"]
    assert first["authorized"] and not first["verified"]
    assert "24 rupees" in summary(first)
    corrected = run(
        pos.cash,
        Request(action="set_quantity", product="last", quantity=3),
        previous=first["command_id"],
    )["job"]
    assert corrected["draft"]["id"] == first["draft"]["id"]
    assert corrected["draft"]["total_paise"] == 3600
    assert "sales" in run(pos.cash, Request(action="get_sales"))["job"]
    due = Request(action="get_due", customer="Kumar")
    assert "error" in run(pos.cash, due)
    assert "due" in run(pos.manager, due)["job"]
    assert "error" in run(pos.manager, Request(action="export_report"))
    assert pos.balances() == before
    v.diarizer.identify.assert_not_called()
    with transaction(pos.engine) as db:
        audits = db.scalars(select(AuditLog).where(AuditLog.channel == "FREE")).all()
        assert any(a.action == "CreateDraft" and a.outcome == "ALLOW" for a in audits)
        assert any(a.action == "ViewCredit" and a.outcome == "DENY" for a in audits)
