import asyncio

import pytest

from app import phone


@pytest.mark.parametrize("given", ["9876543210", "+91 98765 43210", "09876543210", "919876543210", "98765-43210"])
def test_indian_mobiles_are_normalised(given):
    assert phone.normalise(given) == "+919876543210"


@pytest.mark.parametrize("given", ["", "112", "1800112356", "+14155550123", "5876543210", "98765432101", "abc"])
def test_everything_else_is_refused(given):
    assert phone.normalise(given) is None


def test_wrong_code_never_dials(monkeypatch):
    monkeypatch.setattr(phone, "PHONE_READY", True)
    monkeypatch.setitem(phone.PHONE, "code", "right")
    monkeypatch.setattr(phone.httpx, "AsyncClient", lambda **_: pytest.fail("dialled"))
    with pytest.raises(phone.RingError) as error:
        asyncio.run(phone.ring("9876543210", "wrong", {}, "hi-IN"))
    assert error.value.status == 403


def test_one_number_is_not_called_all_day(monkeypatch):
    sent = []

    class Client:
        def __init__(self, **_): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_): ...
        async def post(self, url, json, headers):
            sent.append(json)
            return type("Res", (), {"status_code": 200, "json": lambda self: {"attempt_id": "a1"}})()

    monkeypatch.setattr(phone, "PHONE_READY", True)
    monkeypatch.setitem(phone.PHONE, "code", "right")
    monkeypatch.setitem(phone.PHONE, "version", "2")
    monkeypatch.setattr(phone.httpx, "AsyncClient", Client)
    async def hello(profile, language):
        return f"greeting for {language}"
    monkeypatch.setattr(phone.brain, "hello", hello)
    async def stakes(reason, language):
        return f"It sets back {reason}"
    monkeypatch.setattr(phone.brain, "stakes", stakes)
    phone._calls.clear()
    for _ in range(phone.PER_NUMBER):
        assert asyncio.run(phone.ring("9876543210", "right", {"reason": "my daughter", "notes": ["Works at a bank"], "health": "fine"}, "ta-IN")) == "a1"
    with pytest.raises(phone.RingError) as error:
        asyncio.run(phone.ring("9876543210", "right", {}, "ta-IN"))
    assert error.value.status == 429 and len(sent) == phone.PER_NUMBER
    assert sent[0]["user_config"]["user_phone_number"] == "+919876543210"
    about = sent[0]["app_config"]["agent_variables"]["about_caller"]
    assert "It sets back my daughter" in about and "my daughter" in about and "Works at a bank" in about and "Do not ask the health question again" in about
    assert sent[0]["app_config"]["app_overrides"]["initial_bot_message"] == "greeting for ta-IN"


def test_a_known_health_problem_reaches_the_phone():
    about = phone.about({"health": "problem", "health_note": "high blood pressure"})
    assert "high blood pressure" in about and "Nothing physical" in about


ROW = {"attempt_id": "a1", "interaction_id": "20261228/x", "connectivity_status": "connected", "duration_in_seconds": 91.4, "start_datetime": "2026-12-28T11:13:24",
       "end_datetime": "2026-12-28T11:15:00", "agent_variables": {"call_summary": "They walked.", "craving_change": "easier", "exercise_done": "brisk walk", "next_plan": ""}}


def read_back(monkeypatch, rows):
    class Client:
        def __init__(self, **_): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_): ...
        async def get(self, url, headers, params=None):
            data = {"items": rows} if params else {"messages": [{"role": "assistant", "content": "Hi"}, {"role": "user", "content": "I'm Meera"}]}
            return type("Res", (), {"raise_for_status": lambda self: None, "json": lambda self: data})()
    monkeypatch.setattr(phone.httpx, "AsyncClient", Client)
    return asyncio.run(phone.outcome("a1"))


def test_a_phone_call_is_read_back(monkeypatch):
    call = read_back(monkeypatch, [{**ROW, "attempt_id": "someone else"}, ROW])
    assert call["connected"] and call["did"] == ["brisk_walk"] and call["change"] == "easier" and call["seconds"] == 91
    assert call["turns"][1] == {"who": "caller", "text": "I'm Meera"}


def test_only_the_call_that_was_asked_for_is_returned(monkeypatch):
    assert read_back(monkeypatch, [{**ROW, "attempt_id": "someone else"}]) is None


def test_a_call_nobody_answered(monkeypatch):
    call = read_back(monkeypatch, [{"attempt_id": "a1", "connectivity_status": "no_answer"}])
    assert not call["connected"] and call["turns"] == []
