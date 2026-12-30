"""Tests the AI loop with a scripted stand-in for Claude, so no key is needed.

These tests show that the loop and its limits work. They say nothing about how
good Claude's diagnoses are: that needs `python -m lab.evaluate --ai`.
"""

from types import SimpleNamespace

import pytest

from investigator import ai
from investigator.checks import CHECKS, Evidence
from investigator.diagnose import CAUSES

TARGET = {
    "name": "Shop", "host": "shop.lab", "port": 80, "expected_ip": "10.10.3.80", "path": ["10.10.1.2"],
}


class ScriptedClaude:
    """Returns prepared turns, and remembers what it was sent."""

    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests = []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.turns.pop(0)


def turn(*calls, stop_reason="tool_use"):
    content = [
        SimpleNamespace(type="tool_use", id=f"call_{number}", name=name, input=data)
        for number, (name, data) in enumerate(calls)
    ]
    return SimpleNamespace(stop_reason=stop_reason, content=content)


def report(*evidence):
    data = {"cause": "service_down", "explanation": "Port closed.", "evidence": list(evidence), "fix": "Start it."}
    return ("report_diagnosis", data)


@pytest.fixture(autouse=True)
def fake_checks(monkeypatch):
    for name in CHECKS:
        monkeypatch.setitem(CHECKS, name, lambda target, name=name: Evidence(name, "x", f"{name} ran", "raw"))


def test_claude_runs_checks_and_reports():
    claude = ScriptedClaude(turn(("check_ping", {}), ("check_tcp", {})), turn(report("ping", "tcp")))
    diagnosis = ai.investigate_with_ai(TARGET, claude)
    assert diagnosis.cause == "service_down"
    assert [item.summary for item in diagnosis.evidence] == ["ping ran", "tcp ran"]
    # Both results go back together, each tied to its own call.
    results = claude.requests[1]["messages"][-1]["content"]
    assert [result["tool_use_id"] for result in results] == ["call_0", "call_1"]


@pytest.mark.parametrize("cited", [(), ("dns",)])
def test_diagnosis_without_real_evidence_is_sent_back(cited):
    claude = ScriptedClaude(turn(("check_tcp", {})), turn(report(*cited)), turn(report("tcp")))
    diagnosis = ai.investigate_with_ai(TARGET, claude)
    assert claude.requests[2]["messages"][-1]["content"][0]["is_error"]
    assert [item.check for item in diagnosis.evidence] == ["tcp"]


@pytest.mark.parametrize("reason", ["end_turn", "refusal", "max_tokens", "schema_enforcement_failed"])
def test_stopping_early_is_an_error_and_runs_nothing(reason):
    with pytest.raises(RuntimeError, match=reason):
        ai.investigate_with_ai(TARGET, ScriptedClaude(turn(report(), stop_reason=reason)))


def test_the_loop_has_an_end():
    turns = [turn(("check_ping", {})) for _ in range(ai.MAX_TURNS)]
    with pytest.raises(RuntimeError, match="no diagnosis"):
        ai.investigate_with_ai(TARGET, ScriptedClaude(*turns))


def test_claude_sees_every_check_and_cause_but_no_address_input():
    tools = {tool["name"]: tool for tool in ai.TOOLS}
    assert set(tools) == {f"check_{name}" for name in CHECKS} | {"report_diagnosis"}
    assert tools["report_diagnosis"]["input_schema"]["properties"]["cause"]["enum"] == list(CAUSES)
    for name in CHECKS:
        assert tools[f"check_{name}"]["input_schema"]["properties"] == {}
