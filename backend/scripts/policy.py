"""Side-effect-free Strands probe. Only --live uses network inference."""

import argparse
import os
from pathlib import Path

import cedarpy

from scripts.measure import timed

POLICY = Path(__file__).with_name("probe.cedar").read_text()


def check(quantity, policy=POLICY):
    req = {
        "principal": 'Employee::"probe"',
        "action": 'Action::"quote"',
        "resource": 'Resource::"agent"',
        "context": {"input": {"quantity": quantity}},
    }
    try:
        result = cedarpy.is_authorized(req, policy, [])
    except Exception:  # noqa: BLE001 - any evaluator failure denies the request
        return "error"
    if result.diagnostics.errors:
        return "error"
    return "allow" if result.allowed else "deny"


def build(live=False):
    from strands import Agent, tool
    from strands.models.openai import OpenAIModel
    from strands.vended_interventions.cedar import CedarAuthorization

    calls = []

    @tool
    def quote(quantity: int) -> int:
        """Quote tea in paise.

        Args:
            quantity: Number of teas.
        """
        calls.append(quantity)
        if check(quantity) != "allow":
            raise PermissionError
        return 1200 * quantity

    base = (
        os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
        if live
        else "http://127.0.0.1:1/v1"
    )
    if live and not base.startswith("https://"):
        raise ValueError("HTTPS required")
    model = OpenAIModel(
        model_id=os.environ["AGENT_MODEL"] if live else "unused",
        client_args={
            "api_key": os.environ["OPENROUTER_API_KEY"] if live else "unused",
            "base_url": base,
            "timeout": float(os.getenv("AGENT_TIMEOUT_SECONDS", "15")),
            "max_retries": 0,
        },
    )
    guard = CedarAuthorization(
        policies=POLICY, principal={"type": "Employee", "id": "probe"}, on_error="deny"
    )
    return Agent(
        model=model, tools=[quote], interventions=[guard], callback_handler=None
    ), calls


def local():
    for n, expected in [(2, "allow"), (6, "deny")]:
        with timed("cedar_" + expected):
            actual = check(n)
        if actual != expected:
            raise RuntimeError(actual)
    with timed("cedar_error"):
        if (
            check(
                2,
                POLICY + " permit(principal,action,resource) when { context.missing };",
            )
            != "error"
        ):
            raise RuntimeError("Missed evaluation error")
    agent, calls = build()
    with timed("strands"):
        ok = agent.tool.quote(quantity=2)
        bad = agent.tool.quote(quantity=6)
    print(ok, bad, calls)
    if (
        calls != [2]
        or ok["status"] != "success"
        or bad["status"] != "error"
        or ok["content"][0]["text"] != "2400"
        or "DENIED" not in bad["content"][0]["text"]
    ):
        raise RuntimeError("Intervention failed")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    a = p.parse_args()
    if not a.live:
        return local()
    if not all(os.getenv(k) for k in ("OPENROUTER_API_KEY", "AGENT_MODEL")):
        raise SystemExit("Set OPENROUTER_API_KEY and AGENT_MODEL")
    import asyncio

    async def run():
        agent, calls = build(True)
        with timed("live_agent"):
            await asyncio.wait_for(
                agent.invoke_async(
                    "Call quote exactly once with quantity 2 and report the result."
                ),
                float(os.getenv("COMMAND_TIMEOUT_SECONDS", "30")),
            )
        if calls != [2]:
            raise RuntimeError("Expected one quote")
        print("Live tool verified")

    asyncio.run(run())


if __name__ == "__main__":
    main()
