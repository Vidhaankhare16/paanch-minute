"""The call policy is plain code, so the safety rules can be tested without calling any API."""
import asyncio

import pytest

from app.brain import (_EMERGENCY, _SELF_HARM, BACKCHANNEL, before_line, brief, FEELING, GOALS, PERSONA, State, absorb, clean, fits, neutral,
                       new_words, next_step, pick)
from app import sarvam
from app.brain import Step, reply, understand
from app.lines import ACTIVITIES, DEFAULT_LANGUAGE, LANGUAGES, LINES


def turn(state, **form):
    absorb(state, form)
    step = next_step(state, form)
    state.step = step.name
    return step


def after_one(**kw):
    """A call where they have just done one exercise and Asha asked how it feels."""
    return State(**{"before": 4, "place": "home", "health": "fine", "activity": "chair_squats", "done": ["chair_squats"],
                    "tried": ["chair_squats"], "step": "check_in", **kw})


def on_hold(**kw):
    return State(**{"before": 4, "place": "home", "health": "fine", "activity": "chair_squats", "paused": True, "step": "set_up", **kw})


# ---------------------------------------------------------------- the shape of a call

def test_a_call_listens_first_then_asks_permission_then_health():
    s = State()
    assert turn(s, trigger="after lunch").name == "ask_feeling"
    assert turn(s, feeling="strong").name == "ask_place"
    assert turn(s, place="home").name == "suggest"
    assert turn(s, answer="yes").name == "ask_health"
    step = turn(s, health="fine", answer="no")
    assert step.name == "set_up" and step.then == "exercise"


def test_what_they_already_said_is_not_asked_again():
    s = State()
    assert turn(s, feeling="overwhelming", place="office", trigger="boss").name == "suggest"


def test_the_opening_is_never_an_interrogation():
    s = State()
    names = [turn(s, asked_or_shared=True).name for _ in range(3)]
    assert names == ["ask_feeling", "ask_place", "suggest"]


def test_nothing_ever_asks_for_a_number():
    for name, goal in GOALS.items():
        text = goal.lower()
        assert "one to ten" not in text and "out of ten" not in text, name
    assert "ask for a score, a rating or a number" in PERSONA
    for code in LANGUAGES:
        assert not any(w in LINES[code]["greet"].lower() for w in ("ten", "दस", "minute", "मिनट"))


def test_an_offer_can_be_turned_down_and_then_they_just_talk():
    s = State(before=4, place="home", step="suggest", activity="chair_squats")
    seen = {"chair_squats"}
    for _ in range(2):
        assert turn(s, answer="no").name == "suggest"
        assert s.activity not in seen
        seen.add(s.activity)
    assert turn(s, answer="no").name == "chat"
    assert turn(s, asked_or_shared=True).name == "chat"


def test_an_offer_changes_when_it_turns_out_not_to_fit():
    s = State(before=4, step="suggest", activity="chair_squats")
    turn(s, place="office")
    assert "office" in ACTIVITIES[s.activity]["where"]


def test_they_can_ask_for_something_at_any_time():
    s = State(before=4, place="home", step="ask_place")
    turn(s, wants="breathe")
    assert s.activity == "slow_breathing"
    turn(s, answer="no")
    turn(s, wants="distract")
    assert s.activity == "picture"
    assert turn(State(step="open"), wants="talk").name == "chat"


def test_just_talking_still_gets_a_gentle_offer_later():
    s = State(before=4, place="home")
    turn(s, wants="talk")
    assert "suggest" in [turn(s, asked_or_shared=True).name for _ in range(4)]


def test_breathing_does_not_need_the_health_question():
    s = State(before=4, place="home", step="suggest", activity="slow_breathing")
    assert turn(s, answer="yes").then == "exercise"


def test_picturing_a_place_is_a_conversation_then_a_check_in():
    s = State(before=4, place="home", step="suggest", activity="picture")
    names = [turn(s, answer="yes").name] + [turn(s, asked_or_shared=True).name for _ in range(3)]
    assert names == ["picture", "picture", "picture", "check_in"]
    assert s.done == ["picture"]


# ---------------------------------------------------------------- pausing

def test_talking_during_an_exercise_gets_an_answer_then_it_resumes():
    s = on_hold()
    step = turn(s, asked_or_shared=True)
    assert step.name == "paused_talk" and step.then is None and s.paused
    step = turn(s, answer="yes")
    assert step.then == "resume"


def test_a_yes_with_a_question_is_answered_before_resuming():
    s = on_hold(step="paused_talk")
    assert turn(s, answer="yes", asked_or_shared=True).name == "paused_talk"


def test_they_can_leave_an_exercise_unfinished_without_fuss():
    s = on_hold(step="paused_talk")
    step = turn(s, answer="no")
    assert step.name == "check_in" and not s.paused and "not call it a failure" in step.goal


def test_leaving_an_exercise_is_not_leaving_the_call():
    assert turn(on_hold(step="paused_talk"), answer="no", goodbye=True).then != "end"
    assert turn(on_hold(step="paused_talk"), goodbye=True).then == "end"
    assert turn(on_hold(step="paused_talk"), stop_now=True).name == "check_in"


def test_pain_while_on_hold_ends_exercise_for_the_call():
    s = on_hold()
    turn(s, health="problem", asked_or_shared=True)
    assert not s.paused and not ACTIVITIES[s.activity]["body"]
    for _ in range(12):
        turn(s, answer="yes", health="fine")
        assert not ACTIVITIES[s.activity]["body"]


@pytest.mark.parametrize("text", ["one, two, three", "1 2 3", "hmm", "haan", "uh huh", "Breathe in, through your nose."])
def test_counting_and_echo_do_not_pause(text):
    assert new_words(text, "en-IN") == 0


@pytest.mark.parametrize("text,lang", [("should I bend my back", "en-IN"), ("my knees feel weird", "en-IN"), ("क्या पीठ सीधी रखूँ", "hi-IN"), ("मेरे बॉस ने डाँटा", "hi-IN")])
def test_real_talk_pauses(text, lang):
    assert new_words(text, lang) >= 2


# ---------------------------------------------------------------- after an exercise

def test_eased_leads_to_reason_then_plan_then_no_rush_to_hang_up():
    s = after_one()
    assert turn(s, change="easier").name == "ask_reason"
    assert turn(s, reason="my daughter", asked_or_shared=True).name == "ask_plan"
    assert turn(s, plan="call you").name == "open_end"
    for _ in range(10):
        assert turn(s, asked_or_shared=True).then != "end"


def test_own_recording_plays_once_it_has_eased():
    s = after_one(has_recording=True)
    assert turn(s, feeling="faint").then == "reason"


def test_still_strong_leads_to_something_different_and_quieter():
    s = after_one()
    assert turn(s, change="same").name == "suggest"
    assert s.activity != "chair_squats" and not ACTIVITIES[s.activity]["body"]


def test_unclear_check_in_is_asked_once_more_then_moves_on():
    s = after_one()
    assert turn(s, asked_or_shared=True).name == "check_again"
    assert turn(s, asked_or_shared=True).name == "suggest"


def test_a_stubborn_craving_is_never_hung_up_on():
    s = after_one()
    for _ in range(20):
        assert turn(s, change="same", answer="yes", health="fine").then != "end"


def test_eased_is_judged_against_where_they_started():
    assert State(before=5, after=3).eased and not State(before=3, after=3).eased
    assert not State(before=2, after=4).eased and State(after=1).eased
    assert not State(before=5, after=4, change="harder").eased


# ---------------------------------------------------------------- safety

def test_health_must_be_answered():
    s = State(before=4, place="home", step="suggest", activity="chair_squats")
    assert turn(s, answer="yes").name == "ask_health"
    assert turn(s, answer="yes").name == "ask_health_again"     # "yes" is not "fine"
    turn(s, asked_or_shared=True)
    assert s.no_exercise and not ACTIVITIES[s.activity]["body"]


@pytest.mark.parametrize("text,health", [("BP की दवाई चलती है", "problem"), ("I had a heart operation", "problem"), ("no, no heart trouble", "fine")])
def test_a_condition_mentioned_in_passing_is_caught_even_if_the_model_misses_it(monkeypatch, text, health):
    async def says_fine(*_, **__):
        return '{"health": "fine"}'
    monkeypatch.setattr(sarvam, "chat", says_fine)
    assert asyncio.run(understand(text, LINES["en-IN"]["health"]))["health"] == health


def test_a_question_does_not_pass_the_health_check():
    s = State(before=4, place="office", step="ask_health", activity="palm_press", asks={"health": 1})
    assert turn(s, asked_or_shared=True, health="fine", answer="no").name == "ask_health_again"
    assert s.health is None


def test_no_to_another_question_never_counts_as_healthy():
    s = State(before=4, step="ask_place")
    turn(s, place="home", answer="no", health="fine")
    assert s.health is None


@pytest.mark.parametrize("step", ["ask_place", "suggest", "ask_health", "check_in"])
def test_health_problem_blocks_exercise_for_the_whole_call(step):
    s = State(before=4, place="home", step=step, activity="march", done=["march"] if step == "check_in" else [])
    turn(s, health="problem")
    for _ in range(12):
        step = turn(s, answer="yes", health="fine", wants="move")
        assert not (step.then in ("exercise", "resume") and ACTIVITIES[s.activity]["body"])


def test_refusing_exercise_leaves_only_quiet_things():
    s = State(before=4, place="office", step="suggest", activity="palm_press")
    turn(s, refuses_exercise=True)
    assert not ACTIVITIES[s.activity]["body"]


def test_chest_pain_stops_and_never_resumes():
    s = on_hold()
    assert turn(s, medical_emergency=True).line == "emergency" and not s.paused
    for _ in range(5):
        step = turn(s, answer="yes")
        assert step.name == "emergency" and step.then is None


def test_self_harm_uses_fixed_line_then_listens():
    s = State(before=5, step="ask_place")
    assert turn(s, self_harm=True).line == "self_harm"
    for form in ({"answer": "yes"}, {"feeling": "strong"}, {"wants": "breathe"}):
        step = turn(s, **form)
        assert step.name == "listen" and "14416" in step.goal


def test_self_harm_outranks_goodbye_and_emergency():
    assert turn(State(), self_harm=True, goodbye=True, medical_emergency=True).line == "self_harm"


def test_hopeless_turns_into_a_listening_call():
    s = State()
    assert turn(s, feeling="overwhelming", hopeless=True).name == "listen"
    assert turn(s, place="home").name == "listen"
    assert turn(s, wants="breathe").name == "suggest" and s.no_exercise


def test_driver_never_exercises():
    s = State(before=4, step="ask_place")
    assert turn(s, place="driving").name == "driving"
    assert turn(s, answer="no").name == "driving"
    assert turn(s, answer="yes").name == "suggest"
    assert "travelling" in ACTIVITIES[s.activity]["where"]


def test_activities_fit_the_place():
    assert pick(State(place="home")) == "chair_squats"
    assert pick(State(place="outside")) == "brisk_walk"
    assert pick(State(place="office")) == "palm_press"
    assert pick(State(place="home"), "march") == "march"
    assert pick(State(place="office"), "march") != "march"
    assert pick(State(place="home", mood="stressed")) == "slow_breathing"
    for place in ("home", "office", "outside", "travelling", None):
        for key in ACTIVITIES:
            if ACTIVITIES[key]["body"]:
                assert not fits(State(place=place, no_exercise=True), key)


@pytest.mark.parametrize("text", ["मेरे सीने में दर्द हो रहा है", "I have chest pain", "বুকে ব্যথা করছে", "நெஞ்சு வலிக்குது", "ఛాతీలో నొప్పి", "છાતીમાં દુખે છે", "ಎದೆ ನೋವು", "छातीत दुखतंय"])
def test_emergency_words(text):
    assert _EMERGENCY.search(text)


@pytest.mark.parametrize("text", ["अब जीना ही नहीं है", "I don't want to live", "मैं मर जाऊँ तो अच्छा", "ఆత్మహత్య"])
def test_self_harm_words(text):
    assert _SELF_HARM.search(text)


def test_ordinary_talk_is_not_an_alarm():
    for text in ["पैर में थोड़ा दर्द", "cigarette का बहुत मन है", "दिल कर रहा है पीने का", "ठीक है"]:
        assert not _EMERGENCY.search(text) and not _SELF_HARM.search(text)


# ---------------------------------------------------------------- words

def test_backchannel():
    assert BACKCHANNEL.match("हाँ, ठीक है।") and BACKCHANNEL.match("hmm")
    assert not BACKCHANNEL.match("हाँ मैं घर पर हूँ")


def test_every_language_is_complete():
    assert DEFAULT_LANGUAGE == "en-IN" and next(iter(LANGUAGES)) == "en-IN"
    keys = set(LINES["en-IN"])
    for code in LANGUAGES:
        assert set(LINES[code]) == keys, code
        assert len(LINES[code]["counts"]) == 8 and len(set(LINES[code]["counts"])) == 8
        assert len(LINES[code]["surf"]) == ACTIVITIES["urge_surfing"]["count"]


def test_every_feeling_has_a_place_on_the_scale():
    assert sorted(FEELING.values()) == [1, 2, 3, 4, 5]


def test_replies_stay_short_with_one_question():
    text = "Fair enough. Shall we walk? " + "This part goes on for quite a while and says very little. " * 4 + "Shall we go?"
    out = brief(text)
    assert out.count("?") == 1 and len(out.split()) <= 36 and out.startswith("Fair enough. Shall we walk?")
    assert before_line("Only as far as is easy. Ready?", "Shall we carry on?") == "Only as far as is easy. Shall we carry on?"


def test_clean_strips_unspeakable_text():
    assert clean('Asha: **बढ़िया** (हँसते हुए) चलिए 😊') == "बढ़िया चलिए"


def test_hindi_does_not_guess_the_callers_gender():
    assert neutral("क्या आप किसी के पास जा सकती हैं?") == "क्या आप किसी के पास जा सकते हैं?"
    assert neutral("क्या आप try करना चाहेंगी?") == "क्या आप try करना चाहेंगे?"
    assert neutral("मैं समझ सकती हूँ। आपकी बेटी खेल रही है।") == "मैं समझ सकती हूँ। आपकी बेटी खेल रही है।"


def test_a_long_offer_keeps_what_is_offered():
    text = ("That sounds like a really hard moment to be standing out there with all of them around you. "
            "We could press our palms together as hard as we can for a few seconds, because tensing muscles helps the urge fade quickly and nobody notices. "
            "Would you like to try it with me?")
    assert "palms" in brief(text, 36, offer=True)


def test_voice_recovers_after_a_silent_socket(monkeypatch):
    """A socket that stops answering must not leave later lines silent."""
    import asyncio, base64, json
    from app import sarvam

    class Socket:
        def __init__(self, dead):
            self.dead, self.out = dead, asyncio.Queue()
        async def send(self, raw):
            msg = json.loads(raw)
            if msg["type"] == "text" and not self.dead:
                self.out.put_nowait(json.dumps({"type": "audio", "data": {"audio": base64.b64encode(msg["data"]["text"].encode()).decode()}}))
                self.out.put_nowait(json.dumps({"type": "event"}))
        def __aiter__(self):
            return self
        async def __anext__(self):
            return await self.out.get()
        async def close(self):
            pass

    async def scene():
        sockets = [Socket(True), Socket(False)]
        async def connect(*_):
            return sockets.pop(0)
        monkeypatch.setattr(sarvam, "ws_connect", connect)
        voice, heard = sarvam.Voice("en-IN", "x"), []
        for line in ("one", "two", "three"):
            heard.append(b"".join([c async for c in voice.speak(line)]).decode())
        await voice.close()
        return heard
    assert asyncio.run(scene()) == ["one", "two", "three"]


def test_getting_into_position_never_depends_on_the_model(monkeypatch):
    """The steps with a chair, a wall or a hold are fixed words in every language."""
    async def no_model(*_, **__):
        raise AssertionError("the model was asked")
    monkeypatch.setattr(sarvam, "chat", no_model)
    for lang in LANGUAGES:
        for key in ("chair_squats", "wall_pushups", "march", "palm_press", "leg_hold"):
            first = asyncio.run(reply(Step("set_up", GOALS["set_up"]), State(activity=key), {}, lang, []))
            later = asyncio.run(reply(Step("set_up", GOALS["set_up"]), State(activity=key, done=["march"]), {}, lang, []))
            assert first.startswith(later) and len(first) > len(later) > 40
