"""What Asha remembers between calls.

The memory belongs to the caller: it is a short list of notes kept in their own browser, sent along when a call starts
and updated when it ends. This server keeps nothing. The same notes feed the browser call and the phone call.
"""
import json
import re

from . import sarvam
from .lines import ACTIVITIES

MOST = 10
FORM = {
    "type": "object",
    "properties": {
        "notes": {"type": "array", "items": {"type": "string"}},
        "health": {"type": ["string", "null"], "enum": ["fine", "problem", None]},
        "health_note": {"type": ["string", "null"]},
    },
    "required": ["notes", "health", "health_note"],
    "additionalProperties": False,
}

KEEPER = """You keep the memory of Asha, a companion who talks on the phone with people quitting tobacco. You get her old notes about one person and the words of the call that just ended. Write the new notes, so that next time she remembers them like a friend would.

notes: at most ten, in English, each one plain fact in at most 14 words, starting with a verb or a noun, not with "The caller". Most useful first.
- Keep every old note that is still true. Replace it when the call says something newer. Merge notes that say the same thing.
- Worth remembering: what to call them, who they are quitting for, family and friends they named, work, city, daily routine, what sets off a craving, which exercise they did and whether it helped, what they liked or did not like (jokes, stories, an exercise), something coming up in their life that she could ask about, their plan for next time.
- Only what THE CALLER said or clearly agreed to. Never guess, and never connect two facts yourself: mentioning a daughter does not mean they are quitting for her. What Asha suggested, or what they did only because she offered it, is not something they like or prefer. Write "likes" or "prefers" only if they said so. Never write he, she, his or her about the caller.
- Leave out greetings, where they are at this moment, the general fact that they had a craving, obvious jokes and exaggerations, anything about wanting to die or feeling hopeless, and anything about their health (it goes in the next field).
- If the call added nothing, return the old notes.
health: "problem" if the caller said in this call that they have pain, dizziness, pregnancy, an injury, or trouble with heart, blood pressure or breathing. "fine" if they were asked and clearly said they have none of these. Otherwise null. Being out of breath after exercise, or an obvious joke, is null.
health_note: when it is "problem", what it is, in at most six words of English, for example "high blood pressure". Otherwise null.
Reply with JSON only."""

_BODY = re.compile(r"blood pressure|\bbp\b|\bheart\b|pregnan|asthma|diabet|dizz|medicat|medicine|surgery|\bpain|injur|breathing (trouble|problem)", re.I)      # health has its own field
_DARK = re.compile(r"suicid|self.?harm|\bkill|\b(to|of) (die|dying|live|living)\b|\bend(ing)? (it|their|his|her) (all|life)|\bdeath wish|hopeless|worthless|despair|depress|\blife (is|feels|was)\b", re.I)
_NOW = re.compile(r"\b(is|are) (currently|now|right now)\b|^currently\b", re.I)      # where they were during the call is stale by the next one


def tidy_notes(notes) -> list[str]:
    out = []
    for note in notes if isinstance(notes, list) else []:
        text = re.sub(r"\s+", " ", str(note)).strip(" -•\n")[:140].rstrip(".")
        if text and not _DARK.search(text) and text.lower() not in (n.lower() for n in out):
            out.append(text)
    return out[:MOST]


def tidy_transcript(turns) -> list[dict]:
    out = []
    for turn in (turns if isinstance(turns, list) else [])[-120:]:
        if isinstance(turn, dict) and (text := str(turn.get("text") or "").strip()[:400]):
            out.append({"who": "Asha" if turn.get("who") == "asha" else "Caller", "text": text})
    return out


async def remember(notes, turns) -> dict:
    """The notes after a call. If the model cannot be reached, the old notes stay as they were."""
    old, turns = tidy_notes(notes), tidy_transcript(turns)
    if not any(t["who"] == "Caller" for t in turns):
        return {"notes": old, "health": None, "health_note": None}
    words = "\n".join(f"{t['who']}: {t['text']}" for t in turns)
    listed = "\n".join(f"- {n}" for n in old) or "(none yet)"
    form = json.loads(await sarvam.chat(
        [{"role": "system", "content": KEEPER}, {"role": "user", "content": f"Old notes:\n{listed}\n\nThe call:\n{words}"}],
        schema=FORM, temperature=0, max_tokens=500))
    health = form.get("health") if form.get("health") in ("fine", "problem") else None
    note = str(form.get("health_note") or "").strip()[:60] if health == "problem" else ""
    return {"notes": [n for n in tidy_notes(form.get("notes")) if not _BODY.search(n) and not _NOW.search(n)] or old, "health": health, "health_note": note or None}


# "brisk walk and slow breathing", as the phone agent records it, back to the names the app uses.
_DID = [("chair_squats", "squat"), ("wall_pushups", "push"), ("march", "march"), ("brisk_walk", "walk"), ("palm_press", "palm"),
        ("leg_hold", "leg"), ("slow_breathing", "breath"), ("urge_surfing", "wave|surf"), ("picture", "pictur|imagin|favou?rite place")]


def activities_in(text: str) -> list[str]:
    return [key for key, words in _DID if key in ACTIVITIES and re.search(words, text or "", re.I)]
