"""Ring a real phone through Sarvam Voice Agents (Instant Outbound)."""
import hmac
import re
import time
from collections import defaultdict, deque

import httpx

from .config import PHONE, PHONE_READY
from .lines import LANGUAGES

URL = "https://apps.sarvam.ai/api/outbounds/v1/orgs/{org}/workspaces/{workspace}/outbounds"
PER_NUMBER = 3          # calls to one number per day
PER_DAY = 40            # calls overall per day
_calls: dict[str, deque] = defaultdict(deque)


class RingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def normalise(number: str) -> str | None:
    """Indian mobile numbers only."""
    digits = re.sub(r"\D", "", number)
    match = re.fullmatch(r"(?:91|0)?([6-9]\d{9})", digits)
    return f"+91{match[1]}" if match else None


def _allow(key: str, limit: int) -> bool:
    now, calls = time.time(), _calls[key]
    while calls and now - calls[0] > 86400:
        calls.popleft()
    return len(calls) < limit


def about(profile: dict) -> str:
    """One line of context, so Asha starts the phone call already knowing the caller."""
    facts = [f"Quitting {profile.get('habit') or 'tobacco'}."]
    if profile.get("name"):
        facts.append(f"Name: {profile['name']}.")
    if profile.get("reason"):
        facts.append(f"Reason, in their own words: {profile['reason']}")
    if profile.get("triggers"):
        facts.append(f"Triggers to avoid: {', '.join(profile['triggers'])}.")
    if profile.get("calls"):
        facts.append(f"Has talked with you {profile['calls']} time(s) before.")
    if profile.get("last_plan"):
        facts.append(f"Their plan from last time: {profile['last_plan']}")
    return " ".join(facts)


async def ring(number: str, code: str, profile: dict, language: str) -> None:
    if not PHONE_READY:
        raise RingError(503, "Phone calls are not switched on here.")
    if not hmac.compare_digest(code.encode(), PHONE["code"].encode()):
        raise RingError(403, "That access code is not right.")
    to = normalise(number)
    if not to:
        raise RingError(422, "Enter a 10-digit Indian mobile number.")
    if not _allow(to, PER_NUMBER) or not _allow("all", PER_DAY):
        raise RingError(429, "That is enough calls for today. The call in the browser still works.")
    body = {
        "app_config": {
            "app_id": PHONE["agent"],
            "app_version": int(PHONE["version"]),
            "app_type": "agent",
            "connection_config": {"connection_id": PHONE["connection"], "agent_phone_number": PHONE["from"]},
            "agent_variables": {"about_caller": about(profile)},
            "app_overrides": {"initial_language_name": LANGUAGES[language][0]},
        },
        "user_config": {"user_phone_number": to},
    }
    for key in (to, "all"):
        _calls[key].append(time.time())
    async with httpx.AsyncClient(timeout=15, transport=httpx.AsyncHTTPTransport(retries=3)) as client:
        res = await client.post(URL.format(**PHONE), json=body, headers={"X-API-Key": PHONE["key"]})
    if res.status_code >= 400:
        raise RingError(502, f"The phone line said no ({res.status_code}). Use the call in the browser.")
