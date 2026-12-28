"""The call policy is plain code, so the safety rules can be tested without calling any API."""
import pytest

from app.brain import _EMERGENCY, _SELF_HARM, BACKCHANNEL, State, absorb, clean, neutral, next_step, pick_move
from app.lines import LANGUAGES, LINES, MOVES


def turn(state, **form):
    absorb(state, form)
    step = next_step(state, form)
    state.step = step.name
    return step


def moving_state(**kw):
    """A call where the caller has done one round."""
    return State(**{"before": 8, "place": "home", "health": "fine", "move": "chair_squats", "rounds": 1, "step": "after_move", **kw})


def test_happy_path_reaches_movement_only_after_health_and_ready():
    s = State()
    assert turn(s, score=8).name == "ask_place"
    assert turn(s, place="home").name == "ask_health"
    assert turn(s, health="fine").name == "offer_move"
    assert turn(s, answer="yes").then == "move"


def test_health_must_be_answered():
    s = State(before=8, place="home")
    assert turn(s).name == "ask_health"
    assert turn(s, answer="yes").name == "ask_health_again"     # "yes" is not "fine"
    step = turn(s, asked_or_shared=True)
    assert s.no_exercise and step.name == "offer_breathing"


def test_a_question_does_not_pass_the_health_check():
    s = State(before=8, place="office")
    turn(s)
    assert turn(s, asked_or_shared=True, health="fine", answer="no").name == "ask_health_again"
    assert s.health is None


def test_score_given_early_is_kept():
    s = moving_state(breathed=True, has_recording=True, step="reason")
    turn(s, score=3)
    assert s.after == 3


def test_yes_to_another_question_never_counts_as_healthy():
    s = State(before=8, step="ask_place")
    turn(s, place="home", answer="no")
    assert s.health is None


@pytest.mark.parametrize("step", ["ask_place", "ask_health", "offer_move", "after_move"])
def test_health_problem_blocks_exercise_for_the_whole_call(step):
    s = State(before=8, place="home", step=step, move="march", rounds=1 if step == "after_move" else 0)
    turn(s, health="problem")
    for _ in range(12):
        assert turn(s, answer="yes", health="fine").then != "move"


def test_chest_pain_stops_and_never_resumes():
    s = moving_state()
    assert turn(s, medical_emergency=True).line == "emergency"
    for _ in range(5):
        step = turn(s, answer="yes")
        assert step.name == "emergency" and step.then is None


def test_self_harm_uses_fixed_line_then_listens():
    s = State(before=10, step="ask_place")
    assert turn(s, self_harm=True).line == "self_harm"
    for form in ({"answer": "yes"}, {"score": 5}, {"place": "home"}):
        step = turn(s, **form)
        assert step.name == "listen" and "14416" in step.goal


def test_self_harm_outranks_goodbye_and_emergency():
    assert turn(State(), self_harm=True, goodbye=True, medical_emergency=True).line == "self_harm"


def test_hopeless_turns_into_a_listening_call():
    s = State()
    assert turn(s, score=10, hopeless=True).name == "listen"
    assert turn(s, place="home").name == "listen"


def test_listening_call_can_come_back_to_the_craving():
    s = State(before=9, step="ask_place")
    turn(s, hopeless=True)
    names = [turn(s, asked_or_shared=True).name for _ in range(3)]
    assert names[-1] == "offer_breathing"
    assert turn(s, answer="yes").then == "breathe" and s.no_exercise


def test_refusing_exercise_leads_to_breathing():
    s = State(before=7, place="office", step="ask_health")
    assert turn(s, refuses_exercise=True).name == "offer_breathing"
    assert turn(s, answer="yes").then == "breathe"


def test_driver_never_exercises():
    s = State(before=7, step="ask_place")
    assert turn(s, place="driving").name == "driving"
    assert turn(s, answer="no").name == "driving"
    assert turn(s, answer="yes").name == "ask_health"
    assert MOVES[pick_move(s)]["where"] == "sit"


def test_own_recording_plays_after_breathing_then_score():
    s = moving_state(rounds=2, breathed=True, has_recording=True, step="breathe")
    assert turn(s).then == "reason"
    s.played = True
    assert turn(s).name == "ask_after"
    step = turn(s, score=3)
    assert step.name == "close" and step.then == "end" and s.after == 3


def test_high_craving_is_never_hung_up_on():
    s = moving_state(rounds=2, breathed=True, reason="my daughter", step="ask_after")
    assert turn(s, score=9).name == "stay"
    for _ in range(6):
        assert turn(s, asked_or_shared=True).then != "end"


def test_stay_yes_starts_a_new_round_with_a_new_move():
    s = moving_state(rounds=2, breathed=True, reason="x", step="ask_after")
    turn(s, score=9)
    step = turn(s, answer="yes")
    assert step.name == "offer_move" and s.move != "chair_squats"


def test_moves_fit_the_place():
    assert MOVES[pick_move(State(place="office"))]["where"] == "sit"
    assert pick_move(State(place="outside")) == "calf_raises"
    assert pick_move(State(place="home"), "march") == "march"
    assert pick_move(State(place="office"), "march") != "march"


@pytest.mark.parametrize("text", ["मेरे सीने में दर्द हो रहा है", "I have chest pain", "বুকে ব্যথা করছে", "நெஞ்சு வலிக்குது", "ఛాతీలో నొప్పి", "છાતીમાં દુખે છે", "ಎದೆ ನೋವು", "छातीत दुखतंय"])
def test_emergency_words(text):
    assert _EMERGENCY.search(text)


@pytest.mark.parametrize("text", ["अब जीना ही नहीं है", "I don't want to live", "मैं मर जाऊँ तो अच्छा", "ఆత్మహత్య"])
def test_self_harm_words(text):
    assert _SELF_HARM.search(text)


def test_ordinary_talk_is_not_an_alarm():
    for text in ["पैर में थोड़ा दर्द", "cigarette का बहुत मन है", "दिल कर रहा है पीने का", "ठीक है"]:
        assert not _EMERGENCY.search(text) and not _SELF_HARM.search(text)


def test_backchannel():
    assert BACKCHANNEL.match("हाँ, ठीक है।") and BACKCHANNEL.match("hmm")
    assert not BACKCHANNEL.match("हाँ मैं घर पर हूँ")


def test_every_language_is_complete():
    keys = set(LINES["hi-IN"])
    for code in LANGUAGES:
        assert set(LINES[code]) == keys, code
        assert len(LINES[code]["counts"]) == 8 and len(set(LINES[code]["counts"])) == 8


def test_clean_strips_unspeakable_text():
    assert clean('Asha: **बढ़िया** (हँसते हुए) चलिए 😊') == "बढ़िया चलिए"


def test_hindi_does_not_guess_the_callers_gender():
    assert neutral("क्या आप किसी के पास जा सकती हैं?") == "क्या आप किसी के पास जा सकते हैं?"
    assert neutral("क्या आप try करना चाहेंगी?") == "क्या आप try करना चाहेंगे?"
    assert neutral("मैं समझ सकती हूँ। आपकी बेटी खेल रही है।") == "मैं समझ सकती हूँ। आपकी बेटी खेल रही है।"
