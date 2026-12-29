"""Ring a real phone through Sarvam Voice Agents (Instant Outbound), and read back how the call went."""
import asyncio
import hmac
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import httpx

from . import brain
from .config import PHONE, PHONE_READY
from .lines import ACTIVITIES, LANGUAGES
from .memory import activities_in

URL = "https://apps.sarvam.ai/api/outbounds/v1/orgs/{org}/workspaces/{workspace}/outbounds"
RESULTS = "https://apps.sarvam.ai/api/analytics/v1/{org}/{workspace}/{agent}"
PER_NUMBER = 8          # calls to one number per day
PER_DAY = 100           # calls overall per day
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


def about(profile: dict, stakes: str = "") -> str:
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
    if profile.get("best"):
        facts.append(f"What has helped them most: {ACTIVITIES[profile['best']]['name']}.")
    if profile.get("health") == "problem":
        facts.append(f"Health: they already said they have {profile.get('health_note') or 'a health problem'}. Nothing physical on this call.")
    elif profile.get("health") == "fine":
        facts.append("Health: already answered, they have none of the six problems. Do not ask the health question again.")
    if profile.get("notes"):
        facts.append("Remembered from earlier calls: " + " ".join(f"{n}." for n in profile["notes"]))
    facts.append("This call: the greeting asked how they are, not where they are. Answer what they say like a friend, in one short sentence, then ask where they are. "
                 "Never say \"I remember\" or \"you are doing this for\" about why they are quitting.")
    if stakes:
        facts.append(f'Once, right before you first offer an exercise, say this, in the language of the call: "{stakes}"')
    return " ".join(facts)


async def ring(number: str, code: str, profile: dict, language: str) -> str:
    """Start the call. Returns the attempt id, which is how its result is found later."""
    if not PHONE_READY:
        raise RingError(503, "Phone calls are not switched on here.")
    if not hmac.compare_digest(code.encode(), PHONE["code"].encode()):
        raise RingError(403, "That access code is not right.")
    to = normalise(number)
    if not to:
        raise RingError(422, "Enter a 10-digit Indian mobile number.")
    if not _allow(to, PER_NUMBER) or not _allow("all", PER_DAY):
        raise RingError(429, "That is enough calls for today. The call in the browser still works.")
    greeting, stakes = await asyncio.gather(brain.hello(profile, language), brain.stakes(profile["reason"], language) if profile.get("reason") else asyncio.sleep(0, ""))
    body = {
        "app_config": {
            "app_id": PHONE["agent"],
            "app_version": int(PHONE["version"]),
            "app_type": "agent",
            "connection_config": {"connection_id": PHONE["connection"], "agent_phone_number": PHONE["from"]},
            "agent_variables": {"about_caller": about(profile, stakes)},
            "app_overrides": {"initial_language_name": LANGUAGES[language][0], "initial_bot_message": greeting},
        },
        "user_config": {"user_phone_number": to},
    }
    for key in (to, "all"):
        _calls[key].append(time.time())
    async with httpx.AsyncClient(timeout=15, transport=httpx.AsyncHTTPTransport(retries=3)) as client:
        res = await client.post(URL.format(**PHONE), json=body, headers={"X-API-Key": PHONE["key"]})
    if res.status_code >= 400:
        raise RingError(502, f"The phone line said no ({res.status_code}). Use the call in the browser.")
    return str(res.json().get("attempt_id") or "")


async def outcome(attempt: str) -> dict | None:
    """The result of one phone call, or None while it is still going on or not recorded yet."""
    now = datetime.now(timezone.utc)
    window = {"start_datetime": f"{now - timedelta(days=3):%Y-%m-%dT%H:%M:%SZ}", "end_datetime": f"{now + timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "limit": 200}
    base, headers = RESULTS.format(**PHONE), {"X-API-Key": PHONE["key"]}
    async with httpx.AsyncClient(timeout=15, transport=httpx.AsyncHTTPTransport(retries=3)) as client:
        res = await client.get(f"{base}/attempts", params=window, headers=headers)
        res.raise_for_status()
        row = next((r for r in res.json().get("items", []) if r.get("attempt_id") == attempt), None)
        if row is None:
            return None
        known, turns = row.get("agent_variables") or {}, []
        if row.get("connectivity_status") == "connected" and row.get("interaction_id"):
            ended = datetime.fromisoformat(row.get("end_datetime") or "2000-01-01").replace(tzinfo=timezone.utc)
            if not known.get("call_summary") and now - ended < timedelta(minutes=2):    # it is written a little after the call
                return None
            res = await client.get(f"{base}/transcripts/{row['interaction_id']}", headers=headers)
            res.raise_for_status()
            turns = [{"who": "asha" if m.get("role") == "assistant" else "caller", "text": m.get("content") or ""} for m in res.json().get("messages", [])]
    change = known.get("craving_change")
    return {
        "connected": bool(turns), "seconds": round(row.get("duration_in_seconds") or 0),
        "at": f"{row['start_datetime']}Z" if row.get("start_datetime") else None,
        "change": change if change in ("easier", "same", "harder") else None,
        "did": activities_in(known.get("exercise_done") or ""), "plan": (known.get("next_plan") or "")[:160] or None, "turns": turns,
    }
