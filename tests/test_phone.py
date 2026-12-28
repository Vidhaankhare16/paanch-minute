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
            return type("Res", (), {"status_code": 200})()

    monkeypatch.setattr(phone, "PHONE_READY", True)
    monkeypatch.setitem(phone.PHONE, "code", "right")
    monkeypatch.setitem(phone.PHONE, "version", "2")
    monkeypatch.setattr(phone.httpx, "AsyncClient", Client)
    phone._calls.clear()
    for _ in range(phone.PER_NUMBER):
        asyncio.run(phone.ring("9876543210", "right", {"reason": "my daughter"}, "ta-IN"))
    with pytest.raises(phone.RingError) as error:
        asyncio.run(phone.ring("9876543210", "right", {}, "ta-IN"))
    assert error.value.status == 429 and len(sent) == phone.PER_NUMBER
    assert sent[0]["user_config"]["user_phone_number"] == "+919876543210"
    assert "my daughter" in sent[0]["app_config"]["agent_variables"]["about_caller"]
