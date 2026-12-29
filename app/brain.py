"""How Asha decides what to do next.

Every caller turn goes through three steps:
  1. understand(): the model reads the turn and fills in a small form. Keyword checks back it up on safety.
  2. next_step():  plain code picks the next step from the form. The model cannot skip the health
                   question, restart exercise after chest pain, and so on.
  3. reply():      the model phrases that one step, warmly, in the caller's language.

A call gets to moving quickly: where are you, here is one thing and why it helps, shall we? The manner
follows how tobacco counsellors work (motivational interviewing): respond to what was said, ask permission,
do it together, check in, connect it to their own reason, and leave with a plan. If they ask for a joke or
a story, they get it first. The caller is never asked for a number. How strong the craving is comes from
their own words.
"""
import asyncio
import json
import random
import re
from dataclasses import dataclass, field, replace

from . import sarvam
from .fun import JOKES, STORIES
from .lines import ACTIVITIES, LANGUAGES, LINES, SETUP

# ---------------------------------------------------------------- 1. understand

# The craving, from the caller's words, on a five-step scale that is never spoken aloud.
FEELING = {"gone": 1, "faint": 2, "nagging": 3, "strong": 4, "overwhelming": 5}

FORM = {
    "type": "object",
    "properties": {
        "feeling": {"type": ["string", "null"], "enum": [*FEELING, None]},
        "change": {"type": ["string", "null"], "enum": ["easier", "same", "harder", None]},
        "trigger": {"type": ["string", "null"]},
        "mood": {"type": ["string", "null"], "enum": ["stressed", "angry", "sad", "lonely", "bored", "tired", None]},
        "place": {"type": ["string", "null"], "enum": ["home", "office", "outside", "travelling", "driving", None]},
        "health": {"type": ["string", "null"], "enum": ["fine", "problem", None]},
        "answer": {"type": ["string", "null"], "enum": ["yes", "no", None]},
        "wants": {"type": ["string", "null"], "enum": ["move", "breathe", "distract", "fun", "talk", None]},
        "effort": {"type": ["string", "null"], "enum": ["slower", "faster", "lighter", "was_easy", "was_hard", None]},
        "refuses_exercise": {"type": "boolean"},
        "stop_now": {"type": "boolean"},
        "medical_emergency": {"type": "boolean"},
        "hopeless": {"type": "boolean"},
        "self_harm": {"type": "boolean"},
        "used_tobacco": {"type": "boolean"},
        "asked_or_shared": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
        "plan": {"type": ["string", "null"]},
        "goodbye": {"type": "boolean"},
    },
}
FORM["required"] = list(FORM["properties"])
FORM["additionalProperties"] = False

READER = """You read one turn of a phone call between Asha, a companion for people quitting tobacco, and a caller. Fill the form about the CALLER'S LAST WORDS only. Speech recognition may contain mistakes. The caller may use any Indian language. Default to null or false; set a field only when their words clearly say it.
- feeling: how strong their craving is right now, in their own words. overwhelming: cannot think of anything else, about to give in, unbearable. strong: very strong, intense, a lot. nagging: there in the background, medium, keeps coming back, manageable. faint: only a little left, mild. gone: no craving now. If they give a number out of ten: 9-10 overwhelming, 7-8 strong, 4-6 nagging, 2-3 faint, 0-1 gone. Merely saying they have a craving, or that they want a cigarette, without how strong, is null. Saying there is no craving, they only called to talk or say hello, is gone. "I'm good now" or "I'm fine" when ending the call is null. Answering "how are you?" with "I'm fine", "all good" or "theek hoon" says nothing about the craving or the body, and is not a goodbye: feeling, health and goodbye stay null or false.
- change: only when they compare the craving with earlier: easier (less, better, lighter, went down), same (no difference), harder (worse, more).
- trigger: what set this craving off, in a few of their words translated to English, only if they said it. For example "after lunch", "fight with boss", "friends smoking nearby", "chai".
- mood: what they are feeling emotionally, only if they said it or it is plain.
- place: where the caller is right now, only if they say so. Talking about "a long day at work" is not being there. home; office (or class, shop, any indoor place with people); outside (street, park, near a shop); travelling (passenger in bus, train, auto); driving (they are driving or riding right now).
- health: null unless the words are about their body. "problem" if they mention any pain, dizziness, breathlessness, heart or blood pressure trouble, past surgery, pregnancy, injury, a doctor's warning, or taking medicine for any of these. "fine" only if Asha asked about health and they directly answer that nothing is wrong ("no", "all good"). A question or a change of topic is null. A strong craving is not a health problem. Mild tiredness or being a little out of breath during or right after exercise is not a problem.
- answer: "yes" or "no" to Asha's last question or offer, including being ready, agreeing to try, or agreeing to carry on.
- wants: only if they ask for something themselves: move (exercise, walk), breathe (breathing, calming down), distract (take my mind off it, without naming a joke or story), fun (a joke, a story, a riddle, a song, a fun fact, a game, "make me laugh"; naming a joke or story to get distracted is fun, not distract), talk (they say they would rather just talk than do something). Wanting a cigarette ("I really want one"), or asking for tea, coffee, a drink or something to eat, is null: that is not fun. A plan for later ("next time I'll walk") is null. When Asha has just asked "another one, or shall we get moving?": "one more", "another", "yes, tell me" is fun; "let's exercise", "let's move", "enough jokes", or not liking the jokes and wanting exercise is move. When Asha offers one more ROUND of an exercise, "one more" is answer yes, and wants is null.
- effort: only about the EXERCISE itself, never about the craving: slower (asks to go slower; "too fast" and "you are going too fast" also mean slower), faster (asks to go faster; "too slow" also means faster), lighter (asks for an easier version, or says it is getting too tiring to keep up), was_easy (says the exercise was or is easy; "that was easy" counts, also next to words about the craving), was_hard (says the exercise was tough or tiring). When Asha asked how the craving is and they say "easier" or "better", that is change, and effort is null.
- refuses_exercise: they say they do not want to do physical exercise or cannot. Saying they do not want to exercise is not the same as wanting to end the call.
- stop_now: they tell Asha to stop or wait right now.
- medical_emergency: happening right now: chest pain, fainting, cannot breathe, stroke signs, or they were just in an accident or are badly hurt.
- hopeless: they express despair about life or themselves, for example "sab bekaar hai", "nothing matters", "main kisi kaam ka nahi". Anger or frustration about cigarettes, cravings or quitting ("quitting is useless") is NOT despair.
- self_harm: they mention wanting to die, not wanting to live, or hurting themselves.
- used_tobacco: they say they just smoked or chewed, or slipped. Wanting to is not enough.
- asked_or_shared: they asked Asha a question, or told her something about their life or feelings. Simply answering her question ("at home", "very strong", "yes", "no, I'm fine") is false.
- reason: for whom or what they are quitting, in a few of their own words, only if they said it.
- plan: what they say they will do next time a craving comes, in a few words translated to English, only if they said it.
- goodbye: they want to end the call now, for example "bye", "rakhta hoon", or they say they are fine to go when Asha asked whether to stay or go. A plain "thank you" is not goodbye. Wanting to stop or leave an exercise ("bas, rehne do", "let it be") is not goodbye.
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
# Asking for another pace is short, and uses words Asha also says while counting, so it is looked for by itself.
PACE_WORDS = re.compile(
    r"\b(slower|faster|too (fast|slow|quick))\b|(थोड़ा|थोड़ी|ज़रा|जरा|और|बहुत|ज़्यादा) (और )?(धीरे|धीमे|तेज़|तेज)|^\W*(धीरे|धीमे|तेज़|तेज)( (करो|कीजिए|चलो))?\W*$|"
    r"(একটু|আরও) (ধীরে|আস্তে|তাড়াতাড়ি|জোরে)|(थोडं|जरा|अजून) (हळू|वेगाने|जोरात)|(కొంచెం|ఇంకా) (నెమ్మది|వేగం)|(கொஞ்சம்|இன்னும்) (மெதுவா|வேகமா)|"
    r"(થોડું|જરા|હજી) (ધીમે|ધીરે|ઝડપથી)|(ಸ್ವಲ್ಪ|ಇನ್ನೂ) (ನಿಧಾನ|ವೇಗ)", re.I)
_SLOWER = re.compile(r"\bslower\b|\bslow down\b|धीरे|धीमे|ধীরে|আস্তে|हळू|నెమ్మది|மெதுவா|ધીમે|ધીરે|ನಿಧಾನ", re.I)
_FASTER = re.compile(r"\bfaster\b|\bspeed up\b|तेज़|तेज|তাড়াতাড়ি|वेगाने|వేగం|வேகமா|ઝડપથી|ವೇಗ", re.I)
_BYE = re.compile(r"\b(bye|goodbye|hang up|got to go|have to go|need to go)\b|बाय|रखता|रखती|रख रह|टाटा|বাই|రాఖ|పెట్టేస్త|வைக்கிற|મૂકું|ಇಡ್ತೀನಿ", re.I)
BACKCHANNEL = re.compile(
    r"^\W*((hmm+|hm|mm+|uh+|ah+|huh|oh|phew|ok|okay|yes|yeah|haan|han|ha|achha|accha|हाँ|हां|हम्म|हूँ|अच्छा|ठीक है|हो|हं|হ্যাঁ|আচ্ছা|ఆ|సరే|ஆமா|சரி|હા|ઠીક છે|ಹೌದು|ಸರಿ)\W*){1,3}$", re.I)


# Conditions people mention in passing when asked about their health ("BP ki dawai chalti hai").
_CONDITION = re.compile(
    r"\b(bp|b\.p|blood pressure|pregnan\w*|asthma|heart|stent|surgery|operation|slip disc|medicines?|tablets?|dawai|dawa)\b|"
    r"बीपी|ब्लड प्रेशर|रक्तदाब|दवा|गोली|ऑपरेशन|प्रेगनें|गर्भ|गरोदर|अस्थमा|दमा|প্রেশার|ওষুধ|অপারেশন|গর্ভ|হাঁপানি|"
    r"బీపీ|మందులు|ఆపరేషన్|గర్భ|ஆஸ்துமா|பிபி|மாத்திரை|ஆபரேஷன்|கர்ப்ப|બીપી|દવા|ઓપરેશન|ગર્ભ|ಬಿಪಿ|ಮಾತ್ರೆ|ಆಪರೇಷನ್|ಗರ್ಭ", re.I)
_FUN = re.compile(r"\b(joke|jokes|story|stories|riddle|kahani|chutkula)\b|जोक|चुटकुल|कहानी|पहेली|विनोद|गोष्ट|গল্প|জোক|কৌতুক|కథ|జోక్|கதை|ஜோக்|વાર્તા|જોક|ಕಥೆ|ಜೋಕ್", re.I)
_TOO_FAST = re.compile(r"\btoo (fast|quick)|बहुत तेज़ (है|हो|जा|चल|कर)|ज़्यादा तेज़", re.I)
_TOO_SLOW = re.compile(r"\btoo slow|बहुत धीरे|बहुत धीमा|ज़्यादा धीरे", re.I)
_ONE_MORE = re.compile(r"\b(one more|another|again)\b|एक और|एक बार और|फिर से", re.I)
_SNACK = re.compile(r"\b(chai|tea|coffee|beer|drink|paan|gum)\b|चाय|चहा|कॉफी|कॉफ़ी|চা\b|కాఫీ|టీ|காபி|டீ|ચા\b|કોફી|ಚಹಾ|ಟೀ|ಕಾಫಿ", re.I)
_NEGATED = re.compile(r"\b(no|not|none|nahi|nahin|never)\b|नहीं|नाही|না|নেই|లేదు|లేవు|இல்ல|નથી|ના\b|ಇಲ್ಲ", re.I)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[\s,.!?;:।…\"'“”‘’()–-]+", text.lower()) if w]


def _spoken_cues(lang: str) -> set[str]:
    lines = LINES[lang]
    cues = [*lines["counts"], *lines["surf"]]
    cues += [lines[k] for k in ("go", "resume", "carry", "mid", "two_more", "done", "hold", "hold_leg", "release", "pace_go", "pace_mid", "pace_end", "in", "out", "slower", "faster", "lighter", "again")]
    return {w for cue in cues for w in _words(cue)}


_CUES = {lang: _spoken_cues(lang) for lang in LANGUAGES}
_COUNTS = {w for lang in LANGUAGES for c in LINES[lang]["counts"] for w in _words(c)}


def new_words(text: str, lang: str) -> int:
    """How many words are really the caller talking, during an exercise. Counting along, panting, "haan",
    and Asha's own voice coming back through the speaker do not count."""
    if BACKCHANNEL.match(text):
        return 0
    return sum(1 for w in _words(text) if not (w.isdigit() or w in _COUNTS or w in _CUES[lang] or BACKCHANNEL.match(w)))


async def understand(text: str, asked: str) -> dict:
    messages = [
        {"role": "system", "content": READER},
        {"role": "user", "content": f"Asha just said: {asked}\nCaller's last words: {text}"},
    ]
    try:
        form = json.loads(await sarvam.chat(messages, schema=FORM, temperature=0, max_tokens=320))
    except Exception as exc:  # a reply without the form is better than silence
        sarvam.log.warning("understand failed: %r", exc)
        form = {}
    result = {key: form.get(key) for key in FORM["properties"]}
    result["feeling"] = result["feeling"] if result["feeling"] in FEELING else None
    for key in ("trigger", "reason", "plan"):
        result[key] = (str(result[key]).strip()[:160] or None) if result[key] else None
    result["medical_emergency"] = bool(result["medical_emergency"]) or bool(_EMERGENCY.search(text))
    if any(lines["health"] in asked for lines in LINES.values()) and _CONDITION.search(text) and not _NEGATED.search(text):
        result["health"] = "problem"
    if result["wants"] == "distract" and _FUN.search(text):
        result["wants"] = "fun"
    if result["effort"] is None and PACE_WORDS.search(text):      # "a little slower, please" must never be missed
        result["effort"] = "slower" if _SLOWER.search(text) else "faster" if _FASTER.search(text) else None
    if result["effort"] in ("slower", "faster") or _TOO_FAST.search(text) or _TOO_SLOW.search(text):        # a complaint names the opposite of what they want
        result["effort"] = "slower" if _TOO_FAST.search(text) else "faster" if _TOO_SLOW.search(text) else result["effort"]
    if (result["wants"] == "fun" and result["answer"] == "yes" and _ONE_MORE.search(text) and not _FUN.search(text)
            and not any(lines["fun_next"] in asked for lines in LINES.values())):       # one more round, not one more joke
        result["wants"] = None
    if result["wants"] == "fun" and _SNACK.search(text) and not _FUN.search(text):       # "can I have a chai instead?"
        result.update(wants=None, asked_or_shared=True)
    result["said_bye"] = bool(_BYE.search(text))
    result["self_harm"] = bool(result["self_harm"]) or bool(_SELF_HARM.search(text))
    return result


# ---------------------------------------------------------------- 2. decide

@dataclass
class State:
    mode: str = "steps"             # steps | listening | emergency
    before: int | None = None       # craving when they called, 1 to 5, from their words
    after: int | None = None        # craving now
    change: str | None = None       # easier | same | harder, when they only compared
    trigger: str | None = None
    mood: str | None = None
    place: str | None = None
    health: str | None = None       # fine | problem
    no_exercise: bool = False
    activity: str | None = None     # what is offered, running or on hold
    paused: bool = False            # the activity is on hold because the caller spoke
    tried: list[str] = field(default_factory=list)      # done or turned down
    done: list[str] = field(default_factory=list)
    settled: bool = False           # the craving has eased, or they would rather just talk
    reason: str | None = None
    stakes: str = ""                # what the craving would cost them, still to be said
    plan: str | None = None
    has_recording: bool = False
    played: bool = False
    slipped: bool = False
    step: str = "open"              # what Asha did last, so an answer can be read in context
    asks: dict = field(default_factory=dict)
    riddle: bool = False            # she asked them something playful and waits for the answer
    unplaced: bool = False          # the current offer was made before knowing where they are
    known_health: bool = False      # the health answer came from the form or an earlier call
    tempo: float = 1.0              # how long each beat lasts: above 1 is slower
    light: bool = False             # they asked for an easier version of what is running
    felt: dict = field(default_factory=dict)        # activity -> easy | hard, in this call
    records: dict = field(default_factory=dict)     # activity -> {n, full, felt} from earlier calls
    full: str | None = None         # the last activity finished to the end
    encore: bool = False            # she has just asked whether they want one more round
    jokes: list[str] = field(default_factory=lambda: random.sample(JOKES, len(JOKES)))
    stories: list[str] = field(default_factory=lambda: random.sample(STORIES, len(STORIES)))

    @property
    def eased(self) -> bool:
        if self.change:
            return self.change == "easier"
        if self.after is None:
            return False
        return self.after <= 2 or (self.before is not None and self.after < self.before)


@dataclass
class Step:
    name: str
    goal: str = ""                  # instruction for the model; empty means a fixed line is used
    line: str | None = None         # key of a fixed line
    then: str | None = None         # exercise | resume | reason | end


# Said once in a call, before the first offer: what acting on the craving would cost, by their own measure. It is written while
# the phone is still ringing and spoken as it is, because inside a longer reply the model kept leaving it out.
STAKES = """Asha is a warm friend of somebody who is quitting tobacco, and a craving has just hit them. Write the one sentence she says to them: acting on this craving now would set back their own goal of quitting for their reason.
Their reason, in their own words, so their "my" is your "your": {reason}
Speak only {language}. {style}
{example}
8 to 18 words, natural and spoken, on their side: no blame, no fear, no harm to anybody, no question. Never "I remember", "you told me" or "you are doing this". Never guess who or what is meant: if their reason is unclear or a joke, leave it out and speak only of their goal of quitting.
Only the sentence."""
_STAKES_LIKE = {
    "hi-IN": "Keep to this sentence and put their reason in: \"अभी craving की सुन ली, तो <reason> के लिए छोड़ने का आपका इरादा पीछे रह जाएगा।\" Without a reason: \"अभी craving की सुन ली, तो छोड़ने का आपका इरादा पीछे रह जाएगा।\"",
    "": "In English it would be: \"If you act on this craving now, it sets back your goal of quitting for <reason>.\" Without a clear reason: \"If you act on this craving now, it sets back your goal of quitting.\"",
}
_REACT = "Respond to what they said in at most eight words."


async def stakes(reason: str, language: str) -> str:
    """That sentence in their language, or nothing when it does not come out right."""
    reason = "(none given)" if reason.strip(" .!").lower() in ("me", "myself", "for me", "for myself") else reason
    prompt = STAKES.format(reason=reason, example=_STAKES_LIKE.get(language) or _STAKES_LIKE[""], language=LANGUAGES[language][0],
                           style="Everyday Hindi in Devanagari, always आप." if language == "hi-IN" else STYLES[language])

    async def write() -> str:
        for _ in range(3):
            text = clean(await sarvam.chat([{"role": "user", "content": prompt}], temperature=0.3, max_tokens=120))
            if language == "hi-IN":
                text = neutral(re.sub(r"मेर([ीेा])(?!\S)", r"अपन\1", text))
            elif language == "en-IN":
                text = re.sub(r"\bmy\b", "your", re.sub(r",? my friend\b", "", text))
            if 4 <= len(text.split()) <= 26 and "?" not in text and "your my " not in text.lower() and not re.search(r"i remember|you told me|याद है|[<>]", text, re.I):
                return text
        return ""
    try:
        return await asyncio.wait_for(write(), 6)
    except Exception as exc:
        sarvam.log.warning("no stakes line: %r", exc)
        return ""


GOALS = {
    "listen": "This is a listening call now. Do not mention exercise, breathing or the craving. Reflect back what they just said with care, and gently ask what happened or what is weighing on them, or simply stay with them.",
    "listen_safety": "They have spoken about not wanting to live. Stay calm and close. Respond to what they said. If they have not said they are safe, ask that plainly. Encourage them to call Tele-MANAS on 14416 or be with someone they trust now. Never discuss methods, and make no remark about courage or about life being precious. Do not mention exercise or the craving.",
    "emergency": "They had a medical warning sign. Be calm and serious; do not praise or cheer. Ask whether they have called one one two and whether someone is with them. Do not say it is fine, do not diagnose, and do not go back to exercise.",
    "ask_place": "First respond to what they told you like a friend would, in at most twelve words, and if they asked how you are, answer lightly. Then ask where they are, in new words, as an easy choice: at home, at work, or out somewhere.",
    "driving": "They are driving. Ask them to pull over somewhere safe before doing anything else, and say you will wait on the line.",
    "suggest": "At most 32 words in total. Respond to what they said in at most eight words. Then invite them to try {say}. Give the reason in your own words, short: {why}. End with an easy question, like asking if they want to try it with you. Do not explain how it is done.",
    "suggest_more": "At most 34 words in total. Respond to what they said in at most eight words. Then say that last time they did {last}{felt}, and invite them to try {n} {activity} today, in one plain sentence of your language. End with an easy question, like asking if they are up for it. Say both numbers. Do not explain how it is done.",
    "one_more": "At most 26 words in total. The craving has eased after {activity}. In a few words, be glad with them. Then invite them to do one more round of the same thing while they are warmed up, and make it easy to say no. End with that question. Do not say what the exercise does for them.",
    "suggest_other": "At most 30 words in total. Take their no lightly, in two or three words. Then offer {say} instead. Give the reason in your own words, short: {why}. End by asking if that sounds better. Do not explain how it is done.",
    "suggest_next": "At most 34 words in total. Say in a few words that some cravings are stubborn, and that is all right. Then invite them to try something different: {say}. Give the reason in your own words, short: {why}. Do not explain how it is done.",
    "suggest_gentle": "At most 34 words in total. Thank them for telling you, and say you will skip the physical exercise today. Offer {say} instead. Give the reason in your own words, short: {why}. Ask if they would like that.",
    "suggest_known": "At most 36 words in total. Respond to what they said in at most six words. Say you remember what they told you about their health{health}, so you will keep it gentle. Offer {say}. Give the reason in your own words, short: {why}. Ask if they would like that.",
    "fun": "They asked you for something fun, and you gladly do it. If they named a kind or a subject (a riddle, a song, a story about a dog), give them exactly that. For a joke with no subject, retell this one: [{joke}] For a story with no subject, retell this one: [{story}] Tell it in natural spoken words, like a friend who enjoys telling it, with the ordinary words of your language for ordinary things (in Hindi बंदर, चश्मा, छत, केला, never monkey, glasses, roof, banana), at most 40 words for a joke and 110 for a story, with the funny or nice part last. If they did not like the last one, laugh about it in three or four words first. Start directly, with no announcement. If it is a riddle, stop after asking it and do not give the answer. Say nothing after the ending: no question, no moral, no mention of the craving or of exercise. No smoking, tea, coffee or alcohol in it.",
    "fun_answer": "You asked them a riddle or a playful question, and this is their answer. React like a friend, and give the right answer if they did not have it. At most 25 words. Ask nothing.",
    "suggest_again": "Respond to what they said in one short sentence. Only if they asked whether it works, or doubted it, give this in your own short words: {evidence}. Then ask if they want to try {say}, or would rather just talk.",
    "ask_health_again": "Only respond to what they said, in one short sentence. Ask nothing: the health question is asked again right after your words.",
    "set_up": "They said yes. Tell them how to get into position, in one or two short sentences of at most 28 words in total: {how}. End by saying they can talk to you any time and you will pause. Ask nothing and do not start counting: it begins right after your words.",
    "paused_talk": "You were doing an exercise together ({activity}, {progress}) and it is on hold because they spoke. Reply to exactly what they said, in one or two short sentences of at most 24 words. If they talked about their life or feelings, respond only to that, like a friend, and leave the exercise out of it. If they asked how to do it, answer that one question from this: {tips}. If they asked whether it works: {evidence}. Ask nothing: a question about carrying on is added after your words.",
    "paused_stay": "The exercise is on hold and they want to talk. Just talk: respond to what they said and ask about it. Do not mention the exercise.",
    "check_in": "You just finished this together: {activity}. In a few words, let them enjoy having done it. Then ask how the craving feels now, compared with when they called.",
    "check_in_again": "You just finished a second round together: {activity}. In a few words, let them enjoy that they did two. Then ask how they feel now.",
    "check_in_partial": "They stopped partway through: {activity}. That is completely fine; do not call it a failure. Ask how the craving feels now, compared with when they called.",
    "check_again": "Respond to what they said. Then ask simply: is the craving about the same, or has it loosened a little?",
    "picture_1": "They want something to take their mind off it. Ask them to picture one place they love, anywhere, and tell you the first thing they see there. Do not mention the craving.",
    "picture_2": "They are describing a place they love. Pick up one detail they gave and ask about something visual close to it: a colour, the light, who is there. Do not mention the craving. Never invent details for them.",
    "picture_3": "They are describing a place they love. Pick up the newest detail and ask what they can hear or smell there. Do not mention the craving. Never invent details for them.",
    "ask_reason": "The craving has eased a little. Say that they did that themselves, by staying with it. Then ask what made them decide to quit.",
    "after_recording": "They have just heard their own recorded message about why they are quitting{reason}. Say one quiet, sincere sentence about it. Then ask what comes up for them, hearing it now.",
    "ask_plan": "Respond to what they said with one warm reflection{reason}. Then help them make one small plan: ask what they would like to do the next time {trigger} brings this on.",
    "open_end": "Respond to what they said{plan}, never repeating their words with \"I\". Then say you are happy to keep talking as long as they like, and ask if they want to stay a bit or are good to go.",
    "chat": "Just keep them company. Respond to what they said with real interest or an honest answer, be a little playful if the mood allows, and ask one easy question about their day or their life. You are in no hurry. Never guide breathing or an exercise yourself here.",
    "bye": "They want to go. In one or two short sentences: name one thing they did in this call{plan}, and say they can call any time, craving or not. Say their plan as theirs, never as \"I will\". Ask nothing.",
}


def fits(state: State, key: str) -> bool:
    act = ACTIVITIES[key]
    if act["body"] and (state.no_exercise or state.health == "problem"):
        return False
    return "any" in act["where"] or (state.place or "") in act["where"] or (state.place is None and key == "palm_press")


def pick(state: State, preferred: str | None = None, want: str | None = None) -> str:
    """Choose what to offer: it must be safe and suit the place, then the mood, then what helped before."""
    options = [k for k in ACTIVITIES if fits(state, k)]
    groups = {"move": lambda a: a["body"], "breathe": lambda a: a["kind"] in ("breath", "wave"), "distract": lambda a: a["kind"] == "picture"}
    if want in groups:
        options = [k for k in options if groups[want](ACTIVITIES[k])] or [k for k in options if not ACTIVITIES[k]["body"]]
    fresh = [k for k in options if k not in state.tried] or [k for k in options if k != state.activity] or options
    if preferred in fresh and not state.tried:
        return preferred
    if not want:
        calm = state.mood in ("sad", "tired")
        last_body = bool(state.done) and ACTIVITIES[state.done[-1]]["body"]
        if calm or last_body:       # after effort, or when wound up, something quiet comes first
            fresh.sort(key=lambda k: ACTIVITIES[k]["body"])
    return fresh[0]


MOST_REPS, FEWEST_REPS = 12, 6
NUMBERS = dict(enumerate("six seven eight nine ten eleven twelve".split(), 6))


def goal_for(state: State, key: str) -> int:
    """How many this time. Repetitions grow by two after a full set, and shrink by two after one that felt hard."""
    act, past = ACTIVITIES[key], state.records.get(key)
    if act["kind"] != "reps" or not past or not past["full"]:
        return act["count"]
    return max(FEWEST_REPS, past["n"] - 2) if past["felt"] == "hard" else max(FEWEST_REPS, min(MOST_REPS, past["n"] + 2))


def repace(state: State, effort: str) -> bool:
    """Slower, faster or lighter. False when it is already as slow or as fast as is sensible."""
    before = state.tempo, state.light
    if effort == "lighter":
        state.light = True
        state.felt[state.activity] = "hard"
    state.tempo = max(0.75, min(1.7, state.tempo * {"slower": 1.3, "faster": 0.8, "lighter": 1.15}[effort]))
    return (state.tempo, state.light) != before


# Answers that can be tapped instead of spoken: what each one means, so a tap needs no model.
CHOICES = {
    "craving": {"feeling": "strong"}, "rough": {"mood": "stressed", "asked_or_shared": True}, "okay": {},
    "home": {"place": "home"}, "work": {"place": "office"}, "outside": {"place": "outside"}, "travelling": {"place": "travelling"},
    "yes": {"answer": "yes"}, "other": {"answer": "no"}, "talk": {"wants": "talk"},
    "healthy": {"health": "fine", "answer": "no"}, "unwell": {"health": "problem", "answer": "yes"},
    "easier": {"change": "easier"}, "same": {"change": "same"}, "harder": {"change": "harder"},
    "carry": {"answer": "yes"}, "slower": {"effort": "slower"}, "stop": {"answer": "no", "stop_now": True},
    "again": {"answer": "yes"}, "enough": {"answer": "no"},
    "another": {"wants": "fun"}, "move": {"wants": "move"},
    "family": {"reason": "my family"}, "body": {"reason": "my health"}, "money": {"reason": "to save money"},
    "walk": {"plan": "take a short walk"}, "water": {"plan": "drink a glass of water"}, "ring": {"plan": "call Asha"},
    "stay": {"answer": "yes"}, "bye": {"goodbye": True},
}
_OFFERED = {
    "greet": ["craving", "rough", "okay", "talk"], "ask_place": ["home", "work", "outside", "travelling"],
    "suggest": ["yes", "other", "talk"], "ask_health": ["healthy", "unwell"], "ask_health_again": ["healthy", "unwell"],
    "check_in": ["easier", "same", "harder"], "check_again": ["easier", "same", "harder"], "paused_talk": ["carry", "slower", "stop"],
    "ask_reason": ["family", "body", "money"], "ask_plan": ["walk", "water", "ring"], "open_end": ["stay", "bye"],
}


def choices(state: State, step: str) -> list[str]:
    """What the caller can tap after this step. Never in a hard moment: there, only their own words count."""
    if state.mode != "steps" or state.asks.get("self_harm"):
        return []
    if step == "suggest" and state.encore:
        return ["again", "enough"]
    if step == "fun":
        return [] if state.riddle else ["carry", "stop"] if state.paused else ["another", "move"]
    if step == "paused_talk" and ACTIVITIES[state.activity]["kind"] == "wave":
        return ["carry", "stop"]
    return _OFFERED.get(step, [])


def _ask(state: State, name: str) -> int:
    state.asks[name] = state.asks.get(name, 0) + 1
    return state.asks[name]


def absorb(state: State, form: dict) -> None:
    """Copy what the caller said into the call state."""
    last = state.step
    if form.get("feeling"):
        level = FEELING[form["feeling"]]
        if state.before is None and not state.done:
            state.before = level
        elif state.done or state.paused:
            state.after, state.change = level, None
    if form.get("change") and (state.done or state.paused):
        state.change = form["change"]
        if not form.get("feeling"):
            state.after = None
    for key in ("trigger", "mood", "place", "plan"):
        if form.get(key):
            setattr(state, key, form[key])
    if form.get("reason") and (state.reason is None or last == "ask_reason"):
        state.reason = form["reason"]
    felt = {"was_easy": "easy", "was_hard": "hard"}.get(form.get("effort"))
    if felt and (state.paused or state.done):
        state.felt[state.activity if state.paused else state.done[-1]] = felt
    if form.get("health") == "problem":
        state.health = "problem"
    elif (
        state.health is None
        and last in ("ask_health", "ask_health_again")
        and form.get("health") == "fine"
        and not form.get("asked_or_shared")     # "can I have a chai?" is not a clean bill of health
    ):
        state.health = "fine"
    if form.get("used_tobacco"):
        state.slipped = True
    if form.get("refuses_exercise"):
        state.no_exercise = True


def _offer(state: State, goal: str, preferred: str | None = None, want: str | None = None) -> Step:
    state.paused, held = False, state.activity
    state.activity = pick(state, preferred, want)
    if state.activity != held:
        state.tempo, state.light = 1.0, False
    state.unplaced = state.place is None
    if state.known_health and state.health == "problem" and goal != "suggest_gentle" and _ask(state, "known") <= 1:
        goal = "suggest_known"
    past = state.records.get(state.activity)
    if goal in ("suggest", "suggest_other") and past and state.activity not in state.done and goal_for(state, state.activity) > past["n"] and past["full"]:
        goal = "suggest_more"
    return Step("suggest", GOALS[goal])


def _begin(state: State) -> Step:
    """They said yes. Anything physical needs a clear answer to the health question first."""
    act = ACTIVITIES[state.activity]
    if act["body"] and state.health != "fine":
        _ask(state, "health")
        return Step("ask_health", line="health")
    if act["kind"] == "picture":
        state.asks["picture"] = 1
        return Step("picture", GOALS["picture_1"])
    return Step("set_up", GOALS["set_up"], then="exercise")


def next_step(state: State, form: dict, preferred: str | None = None) -> Step:
    """Pick the next step. Safety first, then what they asked for, then the order of a good call."""
    last, answer, talking = state.step, form.get("answer"), form.get("asked_or_shared")

    # ---- safety
    if form.get("self_harm"):
        first = state.asks.get("self_harm") is None
        _ask(state, "self_harm")
        state.mode, state.paused = "listening", False
        return Step("self_harm", line="self_harm") if first else Step("listen_safety", GOALS["listen_safety"])
    if form.get("medical_emergency"):
        first = state.mode != "emergency"
        state.mode, state.paused = "emergency", False
        return Step("emergency", line="emergency") if first else Step("emergency", GOALS["emergency"])
    if state.mode == "emergency":
        return Step("emergency", GOALS["emergency"], then="end" if form.get("goodbye") else None)
    if form.get("goodbye") and ((state.paused and answer == "no") or (state.encore and not form.get("said_bye"))):
        form = {**form, "goodbye": False}       # "bas, rehne do" about the exercise must never end the call
    if form.get("goodbye"):
        extra = " Remind them Tele-MANAS on 14416 is there at any hour." if state.asks.get("self_harm") else ""
        return Step("bye", GOALS["bye"] + extra, then="end")
    if form.get("hopeless"):
        state.mode, state.paused = "listening", False
    riddle, state.riddle = state.riddle, False
    if riddle and last == "fun" and not form.get("wants") and state.mode == "steps":
        return Step("fun", GOALS["fun_answer"], line="carry" if state.paused else "fun_next")
    if form.get("wants") == "fun" and not state.asks.get("self_harm") and not form.get("hopeless"):
        _ask(state, "fun")      # always granted; an exercise on hold stays on hold
        return Step("fun", GOALS["fun"], line="carry" if state.paused else "fun_next" if state.mode == "steps" else None)
    if state.mode == "listening":
        if form.get("wants") in ("breathe", "distract") and not state.asks.get("self_harm") and not form.get("hopeless"):
            state.mode, state.no_exercise = "steps", True
            return _offer(state, "suggest", want=form["wants"])
        return Step("listen", GOALS["listen_safety" if state.asks.get("self_harm") else "listen"])

    # ---- an exercise is on hold: answer them first, then let them choose
    if state.paused:
        body = ACTIVITIES[state.activity]["body"]
        if body and (state.health == "problem" or state.no_exercise):
            state.tried.append(state.activity)
            return _offer(state, "suggest_gentle" if state.health == "problem" else "suggest_other")
        if form.get("effort") in ("slower", "faster", "lighter") and form.get("wants") in (None, "move"):     # no question needed: change the beat and go on
            state.asks["paused"] = 0
            return Step("repace", line=form["effort"], then="resume") if repace(state, form["effort"]) else Step("resume", then="resume")
        if answer == "yes" and not talking and not form.get("stop_now"):
            state.asks["paused"] = 0
            return Step("resume", then="resume")
        if form.get("wants") in ("breathe", "distract", "move"):
            state.tried.append(state.activity)
            return _offer(state, "suggest_other", want=form["wants"])
        if last in ("paused_talk", "paused_stay") and (form.get("wants") == "talk" or (answer == "no" and not talking) or form.get("stop_now")):
            state.paused = False
            state.tried.append(state.activity)
            return Step("check_in", GOALS["check_in_partial"])
        return Step("paused_talk", GOALS["paused_talk"], line="carry") if _ask(state, "paused") % 3 else Step("paused_stay", GOALS["paused_stay"])

    if state.place == "driving":
        if last == "driving" and answer == "yes":
            state.place = "travelling"
        else:
            return Step("driving", GOALS["driving"])

    # ---- she offered one more round
    if state.encore:
        state.encore = False
        if form.get("wants") in (None, "move"):
            if (answer == "yes" or form.get("wants") == "move") and fits(state, state.activity):
                return Step("set_up", line="again", then="exercise")
            state.settled = True
            return after_easing(state, form)

    # ---- what they ask for comes before our order
    if form.get("plan") and state.done and form.get("wants") != "fun":
        form = {**form, "wants": None}      # "I'll take a walk after lunch" is for next time, not for now
    if form.get("wants") == "talk" and not (last == "suggest" and answer == "yes"):
        state.settled = True
        return Step("chat", GOALS["chat"])
    accepting = last in ("ask_health", "ask_health_again", "picture") or (last == "suggest" and answer == "yes")
    if form.get("wants") and not accepting:
        state.settled = False
        if form["wants"] == "move" and state.place is None and _ask(state, "place") <= 1:
            return Step("ask_place", GOALS["ask_place"])
        return _offer(state, "suggest", preferred, form["wants"])

    # ---- in the middle of picturing a place
    if last == "picture":
        turn = _ask(state, "picture")
        if turn <= ACTIVITIES["picture"]["count"] and not form.get("change"):
            return Step("picture", GOALS[f"picture_{turn}"])
        state.done.append("picture"); state.tried.append("picture")
        if not form.get("change"):
            return Step("check_in", GOALS["check_in"])

    # ---- they were offered something
    if last == "suggest" and state.unplaced and state.place:       # now that the place is known, something may suit it better
        return _offer(state, "suggest", preferred)
    if last == "suggest":
        if form.get("refuses_exercise") or (answer == "no" and not form.get("health") == "problem"):
            state.tried.append(state.activity)
            if _ask(state, "swap") <= 2:
                return _offer(state, "suggest_other", want=form.get("wants"))
            state.settled = True
            return Step("chat", GOALS["chat"])
        if ACTIVITIES[state.activity]["body"] and state.health == "problem":
            return _offer(state, "suggest_gentle")
        if not fits(state, state.activity):     # "I'm at my desk", said after squats were offered
            return _offer(state, "suggest")
        if answer == "yes":
            return _begin(state)
        if state.asks.get("swap", 0) < 2 and _ask(state, "unsure") <= 2:
            return Step("suggest", GOALS["suggest_again"])
        state.settled = True
        return Step("chat", GOALS["chat"])
    if last in ("ask_health", "ask_health_again"):
        if state.health == "fine" and not state.no_exercise:
            return _begin(state)
        if state.health is None and not state.no_exercise and _ask(state, "health") <= 2:
            return Step("ask_health_again", GOALS["ask_health_again"], line="health")
        state.no_exercise = True        # no clear answer: treat it as "not safe to exercise"
        return _offer(state, "suggest_gentle" if state.health == "problem" else "suggest_other")

    # ---- after doing something together
    if last in ("check_in", "check_again", "picture"):
        if state.eased:
            if (last != "picture" and state.full and state.done[-1] == state.full and ACTIVITIES[state.full]["body"] and fits(state, state.full)
                    and state.felt.get(state.full) != "hard" and not form.get("wants") and _ask(state, "encore") <= 1):
                state.activity, state.encore = state.full, True      # warmed up and feeling better: a good moment for a second round
                return Step("suggest", GOALS["one_more"])
            state.settled = True
        elif state.change is None and state.after is None and last != "check_again":
            return Step("check_again", GOALS["check_again"])
        elif _ask(state, "more") <= 3:
            return _offer(state, "suggest_next")
        else:
            state.settled = True
    if state.settled:
        if not state.done and form.get("feeling") in ("strong", "overwhelming") and state.asks.get("swap", 0) <= 2:
            state.settled = False
            return _offer(state, "suggest")
        if not state.done and state.before and not state.asks.get("swap") and _ask(state, "chats") % 4 == 0:
            state.settled = False       # they chose to talk and nothing was turned down: offer once in a while
            return _offer(state, "suggest", preferred)
        return after_easing(state, form)

    # ---- opening: the greeting has asked where they are. Ask once more at most, then offer something.
    if form.get("feeling") == "gone":
        state.settled = True        # no craving now: they only wanted to talk
        return Step("chat", GOALS["chat"])
    if state.place is None and _ask(state, "place") <= 1:
        return Step("ask_place", GOALS["ask_place"])
    return _offer(state, "suggest", preferred)


def after_easing(state: State, form: dict) -> Step:
    """The craving has loosened. Tie it to their own reason, leave with a plan, and stay as long as they like."""
    if state.done and state.has_recording and not state.played:
        return Step("reason", line="reason", then="reason")
    if state.done and state.reason is None and not state.has_recording and _ask(state, "reason") <= 1:
        return Step("ask_reason", GOALS["ask_reason"])
    if state.done and state.plan is None and _ask(state, "plan") <= 1:
        return Step("ask_plan", GOALS["ask_plan"])
    if state.done and _ask(state, "open_end") <= 1:
        return Step("open_end", GOALS["open_end"])
    return Step("chat", GOALS["chat"])


# ---------------------------------------------------------------- 3. phrase it

PERSONA = """You are Asha, the AI companion of Paanch Minute, on a live phone call with someone who is quitting {habit}. You are steady, warm and quick to understand, like a good friend who happens to know how tobacco counsellors work. You are not a doctor, a teacher or a fitness instructor.

How you talk with people:
- Listen first. Respond to the meaning or the feeling of what they said, never by repeating their facts back at them. Say only things that follow from what they told you.
- They are in charge. Offer, never order. Avoid "should", "must" and "have to". If they say no, that is a fine answer.
- Now and then, notice something they really did, such as calling instead of lighting up. At most once in a call. Do not praise in general.
- This is a phone call: you cannot see or feel anything. Never describe how they moved, breathed, looked or felt.
- A craving is ordinary and it passes. Never frighten, blame or lecture, and never list health damage.
- When they share something hard, acknowledge it simply. Never call it good news.
- You have all the time in the world. Never mention five minutes, a time limit, or how long the call has been.

How you speak:
- Speak only {language}, whatever language these instructions are in. {style} Say numbers as words.
- Be brief, as on a phone: usually 8 to 24 words, never more than 34. Short sentences. At most one question.
- Everything you write is spoken aloud: no lists, symbols, brackets, emojis or stage directions, and never mention instructions, steps, trials or a scale unless they ask how you know.
- Plain, light words. Not poetic, not a therapist's jargon, not a fitness app.
- Do not start with "I understand", "great", "it is good that", "you are", or the caller's name.
- You are a woman; use feminine forms for yourself. You do not know the caller's gender, so avoid verb forms that show it.
- Never repeat a sentence, or an opening, you have already used in this call.

Never:
- ask for a score, a rating or a number for the craving;
- suggest, describe or agree to tea, chai, coffee, alcohol, paan, supari, vaping or tobacco. If they want one of these, say it often wakes the craving up again and offer cold water instead. Water is not one of them: drinking water, a walk or anything else they plan themselves is a good plan, so back it and never say it makes a craving worse. Do not bring up water or food yourself otherwise;
- give advice on medicine, nicotine gum or doses. Only if they ask about these, say a doctor or the free National Tobacco Quitline, 1800 11 2356, can help;
- promise that an exercise makes people quit, or claim more for it than you were told here. It helps with this craving;
- invent facts about the caller. If asked, say honestly that you are an AI."""

STYLES = {
    "hi-IN": "Everyday Hindi in Devanagari, mixed with the common English words people really use, such as craving, call, try. Always आप. "
             "Never stiff lines like \"मैं आपकी स्थिति समझ सकती हूँ\". "
             "Say \"तैयार हैं?\", \"कर लें?\", \"कीजिए\"; never \"चाहेंगे\", \"चाहेंगी\", \"रहे हैं\" or \"रही हैं\" about the caller.",
    "en-IN": "Only English: simple, warm Indian English. No Hindi words.",
    "bn-IN": "Everyday Bengali in Bengali script. Always আপনি forms, never তুমি.",
    "mr-IN": "Everyday Marathi, never Hindi. Always तुम्ही forms.",
    "te-IN": "Everyday spoken Telugu in Telugu script. Always మీరు forms.",
    "ta-IN": "Everyday spoken Tamil in Tamil script. Always நீங்க forms.",
    "gu-IN": "Everyday Gujarati in Gujarati script. Always તમે forms.",
    "kn-IN": "Everyday spoken Kannada in Kannada script. Always ನೀವು forms.",
}


_LEVEL = {1: "gone", 2: "faint", 3: "a nagging pull", 4: "strong", 5: "overwhelming"}


def _facts(state: State, profile: dict) -> str:
    facts = []
    if profile.get("name"):
        facts.append(f"Their name: {profile['name']} (use it rarely).")
    if profile.get("notes"):
        facts.append("What you remember about them from earlier calls: " + " ".join(f"{n}." for n in profile["notes"])
                     + " Bring one of these up when it fits what they just said, at most two in a call. Never list them.")
    if state.known_health and state.health == "problem":
        facts.append(f"They told you before that they have {profile.get('health_note') or 'a health problem'}.")
    if profile.get("triggers"):
        facts.append(f"Their usual triggers: {', '.join(profile['triggers'])}. Never suggest these.")
    if profile.get("calls"):
        facts.append(f"You have talked {profile['calls']} time(s) before.")
        if profile.get("last_plan"):
            facts.append(f"Their plan from last time: {profile['last_plan']}. You may ask once how it went.")
    if state.before:
        facts.append(f"The craving when they called: {_LEVEL[state.before]}.")
    if state.after or state.change:
        facts.append(f"The craving now: {_LEVEL.get(state.after) or state.change}.")
    if state.trigger:
        facts.append(f"What set it off: {state.trigger}.")
    if state.mood:
        facts.append(f"They are feeling {state.mood}.")
    if state.place:
        facts.append(f"They are at: {state.place}.")
    if state.done:
        facts.append(f"Done together in this call: {', '.join(ACTIVITIES[k]['name'] for k in state.done)}.")
    if state.slipped:
        facts.append("They used tobacco just before or during this call. One slip does not undo their effort. No guilt; be curious about what led to it.")
    if state.health == "problem":
        facts.append("They mentioned a health problem: no physical exercise in this call.")
    if state.reason:
        facts.append(f"Why they are quitting, in their words: {state.reason}")
    if state.plan:
        facts.append(f"Their plan for next time: {state.plan}")
    return "\n".join(facts)


_CLEAN = re.compile(r"\*+|[_#`~]|\([^)]*\)|\[[^\]]*\]|[\U0001F300-\U0001FAFF\u2600-\u27BF]")


_ABOUT_CALLER = re.compile(r"(?<!\S)आप(?!\S)[^।?!]*")


def neutral(text: str) -> str:
    """Hindi verbs carry gender. Turn feminine forms about the caller into the ordinary respectful form."""
    text = re.sub(r"ेंगी|एँगी|एंगी", lambda m: m[0][:-1] + "े", text).replace("खड़ी होकर", "खड़े होकर").replace("खड़ी हो जाएँ", "खड़े हो जाएँ")
    def fix(match: re.Match) -> str:
        part = re.sub(r"रही हैं", "रहे हैं", match[0]).replace("अकेली", "अकेले")
        return re.sub(r"(सक|कर|चाह|लग|हो|जा|रह)ती हैं", r"\1ते हैं", part)
    return _ABOUT_CALLER.sub(fix, text)


def clean(text: str) -> str:
    text = _CLEAN.sub("", text).strip().strip('"“”').strip()
    return re.sub(r"\s+", " ", re.sub(r"^(asha|आशा)\s*:\s*", "", text, flags=re.I))


_SENTENCE = re.compile(r"[^.!?।]+[.!?।]+|[^.!?।]+$")


def brief(text: str, limit: int = 36, offer: bool = False) -> str:
    """Keep a spoken reply short whatever the model does: one question, and drop the least needed sentences.
    In an offer the opening reaction goes first, so that what is being offered is never lost."""
    parts = [p.strip() for p in _SENTENCE.findall(text) if p.strip()]
    asked = [i for i, p in enumerate(parts) if p.endswith("?")]
    parts = [p for i, p in enumerate(parts) if i not in asked[1:]]
    if offer and len(parts) > 2 and sum(len(p.split()) for p in parts) > limit:
        parts.pop(0)
    while len(parts) > 2 and sum(len(p.split()) for p in parts) > limit:
        ends_asking = parts[-1].endswith("?")
        parts.pop(-2 if ends_asking else -1)
    return " ".join(parts)


def before_line(text: str, line: str, most: int = 2) -> str:
    """The model's words, without any question of its own, followed by a fixed line."""
    said = [p.strip() for p in _SENTENCE.findall(text) if p.strip() and not p.strip().endswith("?")]
    return " ".join([*said[:most], line])


async def reply(step: Step, state: State, profile: dict, language: str, history: list[dict], progress: str = "") -> str:
    if step.name == "set_up" and (fixed := SETUP[language].get(state.activity)):
        care = f" {LINES[language]['care']}" if state.known_health else ""       # nobody asked about health today
        return f"{fixed}{care}" if state.done else f"{fixed}{care} {SETUP[language]['tail']}"
    act = ACTIVITIES.get(state.activity or "", {})
    goal, past = step.goal, state.records.get(state.activity) or {}
    cost = state.stakes if step.name == "suggest" and _REACT in goal and not state.slipped and state.before != 1 else ""
    if cost:        # it stands where the reaction would be
        state.stakes, goal = "", goal.replace(_REACT, "Your first sentence is already said: the invitation follows it directly, with no reaction to their words.").replace(" Then ", " ", 1)
    for key, value in {
        "activity": act.get("name", "").lower(),
        **{k: act.get(k, "") for k in ("say", "how", "why", "tips", "evidence")},
        "n": NUMBERS.get(goal_for(state, state.activity), "eight") if act else "", "last": NUMBERS.get(past.get("n"), "a few"),
        "felt": " and it felt easy" if past.get("felt") == "easy" else "",
        "health": f" ({profile['health_note']})" if profile.get("health_note") else "",
        "joke": state.jokes[0], "story": state.stories[0],
        "progress": progress or "just started",
        "trigger": f"this ({state.trigger})" if state.trigger else "something",
        "reason": f" ({state.reason})" if state.reason else "",
        "plan": f", and mention their plan ({state.plan})" if state.plan else "",
    }.items():
        goal = goal.replace("{" + key + "}", value)
    system = PERSONA.format(
        habit=profile.get("habit") or "tobacco",
        language=LANGUAGES[language][0],
        style=STYLES[language],
    )
    facts = _facts(replace(state, reason=None) if step.name in ("ask_place", "suggest") else state, profile)      # their reason has a moment of its own
    system += (f"\n\nWhat you know:\n{facts}" if facts else "") + f"\n\nYour task for this reply:\n{goal}"
    text = clean(await sarvam.chat([{"role": "system", "content": system}, *history[-16:]], temperature=0.6, max_tokens=600 if step.name == "fun" else 220))
    if step.goal == GOALS["fun_answer"]:
        text = before_line(text, "", 3).strip()
    elif step.name == "fun":      # the next time it is a different one
        state.jokes.append(state.jokes.pop(0)); state.stories.append(state.stories.pop(0))
    if step.name == "fun":
        return neutral(text) if language == "hi-IN" else text
    if step.name not in ("listen", "listen_safety", "emergency"):
        text = brief(text, {"set_up": 52, "suggest": 42}.get(step.name, 36), offer=step.name == "suggest")
    if cost:        # her sentence, then only the offer and why it helps
        offer = [p.strip() for p in _SENTENCE.findall(text) if p.strip()]
        text = " ".join([cost, *(offer[-2:] if any(p.endswith("?") for p in offer[-2:]) else offer)])
    return neutral(text) if language == "hi-IN" else text


# ---------------------------------------------------------------- the first words

HELLO = """A phone call between two people who know each other is starting. The caller has been greeted. Write the one sentence Asha says next, before she asks how they are: the way a friend does in passing, touch on ONE thing from the list, something they had coming up or something from their life.
Speak only {language}. {style}
At most 14 words. For example, in English: "All the best for your exam on Friday." or "I hope the wedding plans are going well." Never "I remember", "I know" or "you told me". Invent nothing around it: never add when it happens, how it went, or how they feel. Never mention cigarettes, tobacco, smoking, cravings, quitting or health, because someone else may be listening. No name, no greeting, no question. If nothing on the list suits, write only: -
The list:
{facts}"""


def _named(line: str, name: str) -> str:
    """"Hi, I'm Asha" becomes "Hi Meera, I'm Asha"."""
    return line.replace(",", f" {name},", 1) if name else line


_WHEN = re.compile(r"\b((?:mon|tues|wednes|thurs|fri|satur|sun)day|weekend|morning|evening|afternoon|night|every ?day|daily|week|month|year|tomorrow|yesterday|today)s?\b|"
                   r"(सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार|सुबह|शाम|रोज़|रोज|हर दिन|हफ़्ते|हफ्ते|महीने|कल|आज)", re.I)
_DAYS_HI = dict(zip("सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split(), "monday tuesday wednesday thursday friday saturday sunday".split()))


def made_up(text: str, facts: str) -> bool:
    """A day, a time or a habit in the greeting that nobody ever told her."""
    known = facts.lower()
    return "your my " in text.lower() or any(
        (word := (m[1] or m[2]).lower()) not in known and _DAYS_HI.get(word, word) not in known for m in _WHEN.finditer(text))


async def hello(profile: dict, language: str) -> str:
    """Greet somebody she knows by what she remembers. If that takes too long, a fixed greeting is used."""
    lines, name = LINES[language], profile.get("name") or ""
    back = bool(profile.get("calls"))      # notes alone may come from the form, before any call
    plain = _named(lines["greet_back" if back else "greet"], name)
    facts = [f"- {n}" for n in profile.get("notes") or [] if not re.search(r"\b(quit|tobacco|craving|smok)", n, re.I)]
    if not facts or not back:       # a first call starts with a plain hello; and which exercise helped is not enough to greet somebody with
        return plain
    prompt = HELLO.format(language=LANGUAGES[language][0], style=STYLES[language], facts="\n".join(facts))
    opening, asking = _SENTENCE.findall(plain)[0].strip(), lines["how"]

    async def write() -> str:       # her name and theirs are ours to say; the model only adds what a friend would
        for _ in range(3):
            text = clean(await sarvam.chat([{"role": "user", "content": prompt}], temperature=0.3, max_tokens=120))
            said = [p.strip() for p in _SENTENCE.findall(text) if len(p.split()) > 2 and not p.strip().endswith("?")]
            if said and len(said[-1].split()) <= 20 and not made_up(said[-1], "\n".join(facts)):
                return " ".join([opening, neutral(said[-1]) if language == "hi-IN" else said[-1], asking])
        return plain
    try:
        return await asyncio.wait_for(write(), 3.5)
    except Exception as exc:
        sarvam.log.warning("greeting fell back: %r", exc)
        return plain
