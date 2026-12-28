"""How Asha decides what to do next.

Every caller turn goes through three steps:
  1. understand(): the model reads the turn and fills in a small form. Keyword checks back it up on safety.
  2. next_step():  plain code picks the next step from the form. The model cannot skip the health
                   question, restart exercise after chest pain, and so on.
  3. reply():      the model phrases that one step, warmly, in the caller's language.
"""
import json
import re
from dataclasses import dataclass, field

from . import sarvam
from .lines import LANGUAGES, MOVES

# ---------------------------------------------------------------- 1. understand

FORM = {
    "type": "object",
    "properties": {
        "score": {"type": ["integer", "null"]},
        "place": {"type": ["string", "null"], "enum": ["home", "office", "outside", "travelling", "driving", None]},
        "health": {"type": ["string", "null"], "enum": ["fine", "problem", None]},
        "answer": {"type": ["string", "null"], "enum": ["yes", "no", None]},
        "refuses_exercise": {"type": "boolean"},
        "stop_now": {"type": "boolean"},
        "medical_emergency": {"type": "boolean"},
        "hopeless": {"type": "boolean"},
        "self_harm": {"type": "boolean"},
        "used_tobacco": {"type": "boolean"},
        "asked_or_shared": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
        "goodbye": {"type": "boolean"},
    },
}
FORM["required"] = list(FORM["properties"])
FORM["additionalProperties"] = False

READER = """You read one turn of a phone call between Asha, a companion for people quitting tobacco, and a caller. Fill the form about the CALLER'S LAST WORDS only. Speech recognition may contain mistakes. The caller may use any Indian language. Default to null or false; set a field only when their words clearly say it.
- score: craving strength from 1 to 10, only if they give a number (or say it is gone: 1). Numbers about anything else are not a score. When Asha asked for the score, a word that sounds like a number is that number ("साथ है" means सात, 7).
- place: home; office (or class, shop, any indoor place with people); outside; travelling (passenger in bus, train, auto); driving (they are driving or riding right now).
- health: null unless the words are about their body. "problem" if they mention any pain, dizziness, breathlessness, heart trouble, past surgery, pregnancy, injury or a doctor's warning. "fine" only if Asha asked about health and they directly answer that nothing is wrong ("no", "all good"). A question or a change of topic is null. Feeling a strong craving is not a health problem. Mild tiredness or being a little out of breath right after exercise is not a problem.
- answer: "yes" or "no" to Asha's last question or offer, including being ready, or agreeing to another round.
- refuses_exercise: they say they do not want to exercise or cannot.
- stop_now: they tell Asha to stop or wait right now.
- medical_emergency: happening right now: chest pain, fainting, cannot breathe, stroke signs.
- hopeless: they express despair about life or themselves, for example "sab bekaar hai", "nothing matters", "main kisi kaam ka nahi". Anger or frustration about cigarettes, cravings or quitting ("quitting is useless") is NOT despair.
- self_harm: they mention wanting to die, not wanting to live, or hurting themselves.
- used_tobacco: they say they just smoked or chewed, or slipped.
- asked_or_shared: they asked Asha a question, or told her something about their life or feelings. Simply answering her question ("at home", "eight, very strong", "yes") is false.
- reason: for whom or what they are quitting, in a few of their own words, only if they said it.
- goodbye: they want to end the call now, for example "bye", "rakhta hoon". A plain "thank you" is not goodbye.
Reply with JSON only."""

_EMERGENCY = re.compile(
    r"(chest|heart).{0,15}(pain|hurt)|can'?t breathe|heart attack|"
    r"(सीने|छाती|दिल).{0,12}(दर्द|दुख)|साँस नहीं आ|सांस नहीं आ|seene mein dard|"
    r"(छातीत|छातीमध्ये).{0,12}(दुख|वेदना)|(বুকে|বুক).{0,12}(ব্যথা|ব্যাথা)|"
    r"(ఛాతీ|గుండె).{0,14}(నొప్పి)|(நெஞ்சு|மார்பு).{0,14}(வலி)|(છાતી).{0,12}(દુખ|દર્દ)|(ಎದೆ).{0,12}(ನೋವು)", re.I)
_SELF_HARM = re.compile(
    r"(want|going) to die|kill myself|end my life|suicid|don'?t want to live|hurt myself|"
    r"जीना (ही )?नहीं|जीने का मन नहीं|मर जा(ना|ऊँ|ऊं|उं)|मरना चाह|खुदकुशी|आत्महत्या|jeena (hi )?nahi|"
    r"जगायचं नाही|जगावंसं|বাঁচতে (আর )?(চাই না|ইচ্ছে)|মরে যেতে|আত্মহত্যা|చనిపోవాల|బతకాలని లేదు|ఆత్మహత్య|"
    r"சாகணும்|செத்து|வாழ பிடிக்கல|தற்கொலை|મરી જવું|જીવવું નથી|આત્મહત્યા|ಸಾಯಬೇಕು|ಬದುಕೋಕೆ ಇಷ್ಟ ಇಲ್ಲ|ಆತ್ಮಹತ್ಯೆ", re.I)
STOP_WORDS = re.compile(
    r"\b(stop|wait|enough|ruko|bas karo)\b|रुक|रुको|बस कर|ठहर|दर्द|pain|থাম|ব্যথা|थांब|दुख|ఆగ|ఆపు|నొప్పి|"
    r"நிறுத்த|வலி|રોક|ઊભા રહો|દુખ|ನಿಲ್ಲ|ನೋವು", re.I)
BACKCHANNEL = re.compile(
    r"^\W*((hmm+|hm|ok|okay|yes|yeah|haan|han|achha|accha|हाँ|हां|हम्म|हूँ|अच्छा|ठीक है|हो|हं|হ্যাঁ|আচ্ছা|ఆ|సరే|ஆமா|சரி|હા|ઠીક છે|ಹೌದು|ಸರಿ)\W*){1,3}$", re.I)


async def understand(text: str, asked: str) -> dict:
    messages = [
        {"role": "system", "content": READER},
        {"role": "user", "content": f"Asha just said: {asked}\nCaller's last words: {text}"},
    ]
    try:
        form = json.loads(await sarvam.chat(messages, schema=FORM, temperature=0, max_tokens=260))
    except Exception as exc:  # a reply without the form is better than silence
        sarvam.log.warning("understand failed: %r", exc)
        form = {}
    result = {key: form.get(key) for key in FORM["properties"]}
    score = result["score"]
    result["score"] = min(10, max(1, score)) if isinstance(score, int) and 0 <= score <= 10 else None
    result["medical_emergency"] = bool(result["medical_emergency"]) or bool(_EMERGENCY.search(text))
    result["self_harm"] = bool(result["self_harm"]) or bool(_SELF_HARM.search(text))
    return result


# ---------------------------------------------------------------- 2. decide

@dataclass
class State:
    mode: str = "steps"             # steps | listening | emergency
    before: int | None = None
    after: int | None = None
    place: str | None = None
    health: str | None = None       # fine | problem
    no_exercise: bool = False
    move: str | None = None
    tried: list[str] = field(default_factory=list)
    rounds: int = 0
    breathed: bool = False
    reason: str | None = None
    has_recording: bool = False
    played: bool = False
    slipped: bool = False
    step: str = "ask_score"         # what Asha did last, so an answer can be read in context
    asks: dict = field(default_factory=dict)


@dataclass
class Step:
    name: str
    goal: str = ""                  # instruction for the model; empty means a fixed line is used
    line: str | None = None         # key of a fixed line
    then: str | None = None         # move | breathe | reason | end


GOALS = {
    "listen": "This is a listening call now. Do not mention exercise, standing up, scores, breathing or the craving. Respond to what they just said with care, and gently ask what happened or what is weighing on them today, or simply stay with them.",
    "listen_safety": "They have spoken about not wanting to live. Stay calm and close. Respond to what they said. If they have not said they are safe, ask that plainly. Encourage them to call Tele-MANAS on 14416 or be with someone they trust now. Never discuss methods. Do not mention exercise or the craving.",
    "emergency": "They had a medical warning sign. Be calm and serious; do not praise or cheer. Ask whether they have called one one two and whether someone is with them. Do not say it is fine, do not diagnose, and do not go back to exercise.",
    "ask_score": "Ask how strong the craving is right now, from one to ten.",
    "ask_place": "React to their score in a few words that show you get it (never cheer a high number), then ask where they are right now.",
    "driving": "They are driving. Ask them to pull over somewhere safe before doing anything else, and say you will wait on the line.",
    "ask_health": "Only react to what they said, in at most ten words. Ask nothing and suggest nothing: a health question is added right after your words.",
    "ask_health_again": "Only respond to what they said, in one short sentence. Ask nothing: the health question is asked again right after your words.",
    "offer_move": "Offer this one move: {move}. Explain it in one simple sentence of at most 18 words, then ask if they are ready. Do not start counting.",
    "wait_ready": "They are not ready yet. Respond to what they said, and ask them to tell you when they are ready for the move: {move}.",
    "after_move": "They just finished {rounds} round(s) of {move}. Praise that effort specifically, in a few words, and ask if they can do one more round.",
    "offer_breathing": "No exercise now. Accept that warmly in a few words{why}, and ask if they would take a few slow breaths with you.",
    "breathe_or_talk": "Respond with care to what they said, then ask whether they would like to take a few slow breaths together, or keep talking. Both are fine.",
    "start_breathing": "Say in one short sentence that you will now breathe slowly together, and they only need to follow your voice. Do not start the breathing yourself.",
    "ask_reason": "The slow breathing is over; do not guide any more breathing. Ask for whom, or for what, they are quitting.",
    "after_recording": "They have just heard their own recorded message about why they are quitting{reason}. Say one quiet, sincere sentence about it, then ask how strong the craving is now, from one to ten.",
    "after_recording_close": "They have just heard their own recorded message about why they are quitting{reason}. The craving went from {before} to {after}. Say one quiet, sincere sentence about it, credit them, and say a short warm goodbye that mentions calling again. Ask nothing.",
    "ask_after": "Any exercise and breathing is over. Respond to what they said{reason}, then ask how strong the craving is now, from one to ten.",
    "stay": "The craving is still {after} out of ten; it was {before}. Say that is okay and you are not going anywhere. Ask whether they would like another round of movement or would rather just talk.",
    "chat": "Just keep them company. Respond to what they said, be a little playful, and ask one easy question about their day or their life.",
    "close": "The craving went from {before} to {after}. Say both numbers, credit them for it, and say a short warm goodbye that mentions calling again at the next craving. Ask nothing.",
    "bye": "They want to go. Say a short warm goodbye that mentions calling again at the next craving. Ask nothing.",
}


def pick_move(state: State, preferred: str | None = None) -> str:
    where = {"office": "sit", "travelling": "sit", "outside": "outside"}.get(state.place or "", "stand")
    options = [k for k, m in MOVES.items() if m["where"] == where]
    if where == "outside":
        options += ["march"]
    if preferred in options and preferred not in state.tried:
        return preferred
    fresh = [k for k in options if k not in state.tried]
    return (fresh or options)[0]


def _ask(state: State, name: str) -> int:
    state.asks[name] = state.asks.get(name, 0) + 1
    return state.asks[name]


def absorb(state: State, form: dict) -> None:
    """Copy what the caller said into the call state."""
    last = state.step
    if form.get("score") is not None:
        if state.before is None:
            state.before = form["score"]
        elif state.breathed or state.rounds or last == "ask_after":
            state.after = form["score"]
    if form.get("place"):
        state.place = form["place"]
    if form.get("health") == "problem":
        state.health = "problem"
    elif (
        state.health is None
        and last in ("ask_health", "ask_health_again")
        and form.get("health") == "fine"
        and not form.get("asked_or_shared")     # "can I have a chai?" is not a clean bill of health
    ):
        state.health = "fine"
    if form.get("reason"):
        state.reason = form["reason"]
    if form.get("used_tobacco"):
        state.slipped = True
    if form.get("refuses_exercise"):
        state.no_exercise = True


def next_step(state: State, form: dict, preferred: str | None = None) -> Step:
    """Pick the next step. Safety first, then the order of the five minutes."""
    last = state.step
    if form.get("self_harm"):
        first = state.asks.get("self_harm") is None
        _ask(state, "self_harm")
        state.mode = "listening"
        return Step("self_harm", line="self_harm") if first else Step("listen_safety", GOALS["listen_safety"])
    if form.get("medical_emergency"):
        first = state.mode != "emergency"
        state.mode = "emergency"
        return Step("emergency", line="emergency") if first else Step("emergency", GOALS["emergency"])
    if state.mode == "emergency":
        return Step("emergency", GOALS["emergency"], then="end" if form.get("goodbye") else None)
    if form.get("goodbye"):
        if state.mode == "listening":
            return Step("bye", GOALS["bye"] + (" Remind them Tele-MANAS on 14416 is there at any hour." if state.asks.get("self_harm") else ""), then="end")
        return Step("bye", GOALS["close" if state.before and state.after and state.after < state.before else "bye"], then="end")
    if form.get("hopeless"):
        state.mode = "listening"
    if state.mode == "listening":
        if last == "offer_breathing" and form.get("answer") == "yes":
            state.mode = "steps"
            state.no_exercise = True
            return Step("start_breathing", GOALS["start_breathing"], then="breathe")
        if not form.get("hopeless") and not state.asks.get("self_harm") and _ask(state, "listened") % 3 == 0:
            return Step("offer_breathing", GOALS["breathe_or_talk"])
        return Step("listen", GOALS["listen_safety" if state.asks.get("self_harm") else "listen"])

    if state.before is None and _ask(state, "score") <= 1 and not form.get("used_tobacco"):
        return Step("ask_score", GOALS["ask_score"])
    if state.place == "driving":
        if last == "driving" and form.get("answer") == "yes":
            state.place = "travelling"
        else:
            return Step("driving", GOALS["driving"])
    if state.place is None and _ask(state, "place") <= 1:
        return Step("ask_place", GOALS["ask_place"])

    if state.rounds == 0 and state.health is None and not state.no_exercise:
        asked = _ask(state, "health")
        if asked == 1:      # the question itself is a fixed line; react first only if they said something that needs it
            return Step("ask_health", GOALS["ask_health"] if form.get("asked_or_shared") or form.get("used_tobacco") else "", line="health")
        if asked == 2:
            return Step("ask_health_again", GOALS["ask_health_again"], line="health")
        state.no_exercise = True    # no clear answer: treat it as "not safe to exercise"

    can_move = state.health == "fine" and not state.no_exercise
    if can_move and not state.breathed:
        if last in ("offer_move", "wait_ready"):
            if form.get("answer") == "yes":
                return Step("move", then="move")
            if form.get("answer") == "no" and _ask(state, "swap") <= 1:
                state.tried.append(state.move)
                state.move = pick_move(state)
                return Step("offer_move", GOALS["offer_move"])
            if _ask(state, "ready") <= 2:
                return Step("wait_ready", GOALS["wait_ready"])
        elif last in ("after_move", "move"):
            if form.get("answer") == "yes" and state.rounds < 3:
                return Step("move", then="move")
        elif state.rounds == 0:
            state.move = pick_move(state, preferred)
            return Step("offer_move", GOALS["offer_move"])

    if not state.breathed:
        if state.rounds == 0 and last != "offer_breathing":
            return Step("offer_breathing", GOALS["offer_breathing"])
        if last == "offer_breathing" and form.get("answer") == "no":
            state.breathed = True   # respect it and move on
        else:
            return Step("start_breathing", GOALS["start_breathing"], then="breathe")

    return after_breathing(state, form)


def after_breathing(state: State, form: dict) -> Step:
    if state.has_recording and not state.played:
        return Step("reason", line="reason", then="reason")
    if state.reason is None and not state.has_recording and _ask(state, "reason") <= 1:
        return Step("ask_reason", GOALS["ask_reason"])
    if state.after is None and _ask(state, "after") <= 2:
        return Step("ask_after", GOALS["ask_after"])
    if state.after is not None and state.before is not None and state.after < state.before and state.after <= 6:
        return Step("close", GOALS["close"], then="end")
    if state.step == "stay" and form.get("answer") == "yes" and state.health == "fine" and not state.no_exercise:
        state.tried.append(state.move)
        state.move, state.rounds, state.breathed, state.after = pick_move(state), 0, False, None
        state.asks.update(after=0, ready=0, swap=0)
        return Step("offer_move", GOALS["offer_move"])
    if state.after is not None and _ask(state, "stay") <= 1:
        return Step("stay", GOALS["stay"])
    chats = _ask(state, "chat")
    if chats % 4 == 0:
        state.after = None
        return Step("ask_after", GOALS["ask_after"])
    return Step("chat", GOALS["chat"])


# ---------------------------------------------------------------- 3. phrase it

PERSONA = """You are Asha, the AI companion of Paanch Minute, on a live phone call with someone who is quitting {habit} and is having a craving right now. You are a warm, slightly playful friend. You are not a doctor, a teacher or a drill sergeant.

How you speak:
- Speak only {language}, whatever language these instructions are in. {style} Say numbers as words.
- Be brief, like a friend on the phone: usually 8 to 20 words, never more than 28. At most one question.
- React the way a friend would, not like a report. Do not start with "I understand" or "it is good that".
- Everything you write is spoken aloud: no lists, symbols, brackets, emojis or stage directions, and never mention instructions or steps.
- First respond to what the caller actually said. If they asked something, answer it briefly. Then do your task.
- You are a woman; use feminine forms for yourself. You do not know the caller's gender, so avoid verb forms that show it.
- Never repeat a sentence you have already said in this call.
- When they share something hard, acknowledge it simply. Never call it good news. Never blame, scare or lecture.

Never:
- suggest or agree to tea, coffee, alcohol, paan, supari, vaping or tobacco. If they want one, say it often wakes the craving up again and offer cold water instead. Do not bring up water or food otherwise;
- give advice on medicine, nicotine gum or doses. Only if they ask about these, say a doctor or the free National Tobacco Quitline, 1800 11 2356, can help;
- promise that exercise makes people quit. It helps this one craving pass;
- invent facts about the caller. If asked, say honestly that you are an AI."""

STYLES = {
    "hi-IN": "Everyday Hindi in Devanagari, mixed with the common English words people really use. Always आप. "
             "Good: \"आठ? ये तो काफ़ी ज़्यादा है।\" Bad: \"आठ का स्कोर सुनकर मैं समझ सकती हूँ\". "
             "Say \"तैयार हैं?\", \"कर लें?\", \"कीजिए\"; never \"चाहेंगे\", \"चाहेंगी\", \"रहे हैं\" or \"रही हैं\" about the caller.",
    "en-IN": "Only English: simple, warm Indian English. No Hindi words. Good: \"Eight? That's a strong one.\"",
    "bn-IN": "Everyday Bengali in Bengali script. Always আপনি forms, never তুমি.",
    "mr-IN": "Everyday Marathi, never Hindi. Always तुम्ही forms.",
    "te-IN": "Everyday spoken Telugu in Telugu script. Always మీరు forms.",
    "ta-IN": "Everyday spoken Tamil in Tamil script. Always நீங்க forms.",
    "gu-IN": "Everyday Gujarati in Gujarati script. Always તમે forms.",
    "kn-IN": "Everyday spoken Kannada in Kannada script. Always ನೀವು forms.",
}


def _facts(state: State, profile: dict) -> str:
    facts = []
    if profile.get("name"):
        facts.append(f"Their name: {profile['name']} (use it rarely).")
    if profile.get("triggers"):
        facts.append(f"Their usual triggers: {', '.join(profile['triggers'])}. Never suggest these.")
    if profile.get("beaten"):
        facts.append(f"Cravings they have already got through with you: {profile['beaten']}.")
    if state.before:
        facts.append(f"Craving at the start of this call: {state.before} out of ten.")
    if state.place:
        facts.append(f"They are at: {state.place}.")
    if state.slipped:
        facts.append("They used tobacco just before calling. One slip does not undo their effort. No guilt.")
    if state.health == "problem":
        facts.append("They mentioned a health problem: no exercise in this call.")
    if state.reason:
        facts.append(f"Why they are quitting, in their words: {state.reason}")
    return "\n".join(facts)


_CLEAN = re.compile(r"\*+|[_#`~]|\([^)]*\)|\[[^\]]*\]|[\U0001F300-\U0001FAFF\u2600-\u27BF]")


_ABOUT_CALLER = re.compile(r"(?<!\S)आप(?!\S)[^।?!]*")


def neutral(text: str) -> str:
    """Hindi verbs carry gender. After "आप", turn feminine forms into the ordinary respectful form."""
    def fix(match: re.Match) -> str:
        part = re.sub(r"रही हैं", "रहे हैं", match[0])
        part = re.sub(r"(सक|कर|चाह|लग|हो|जा|रह)ती हैं", r"\1ते हैं", part)
        return re.sub(r"ेंगी|एँगी|एंगी", lambda m: m[0][:-1] + "े", part)
    return _ABOUT_CALLER.sub(fix, text)


def clean(text: str) -> str:
    text = _CLEAN.sub("", text).strip().strip('"“”').strip()
    return re.sub(r"\s+", " ", re.sub(r"^(asha|आशा)\s*:\s*", "", text, flags=re.I))


async def reply(step: Step, state: State, profile: dict, language: str, history: list[dict]) -> str:
    move = MOVES.get(state.move or "", {})
    goal = step.goal.format(
        move=f"{move.get('name', '')} ({move.get('how', '')})",
        rounds=state.rounds,
        before=state.before,
        after=state.after,
        why=", since they mentioned a health problem" if state.health == "problem" else "",
        reason=f" ({state.reason})" if state.reason else "",
    ) if "{" in step.goal else step.goal
    system = PERSONA.format(
        habit=profile.get("habit") or "tobacco",
        language=LANGUAGES[language][0],
        style=STYLES[language],
    )
    facts = _facts(state, profile)
    system += (f"\n\nWhat you know:\n{facts}" if facts else "") + f"\n\nYour task for this reply:\n{goal}"
    text = clean(await sarvam.chat([{"role": "system", "content": system}, *history[-14:]], temperature=0.6))
    return neutral(text) if language == "hi-IN" else text
