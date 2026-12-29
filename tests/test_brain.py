"""The call policy is plain code, so the safety rules can be tested without calling any API."""
import asyncio
import json
import re

import pytest

from app.brain import (hello, _EMERGENCY, _SELF_HARM, BACKCHANNEL, before_line, brief, FEELING, GOALS, PERSONA, State, absorb, clean, fits, neutral,
                       new_words, next_step, pick, PACE_WORDS, made_up)
from app import memory, sarvam
from app.fun import JOKES, STORIES
from app.brain import CHOICES, FORM, MOST_REPS, Step, choices, goal_for, reply, repace, stakes, understand
from app.main import tidy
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


# ---------------------------------------------------------------- coaching: pace, a second round, progress

def test_slower_changes_the_beat_and_goes_straight_on():
    s = on_hold()
    step = turn(s, effort="slower", asked_or_shared=True)
    assert (step.name, step.line, step.then) == ("repace", "slower", "resume") and s.tempo > 1
    s.paused = True
    assert turn(s, effort="faster").line == "faster" and s.tempo < 1.3


@pytest.mark.parametrize("asked, text, model, want", [
    ("(squats: they are doing it now)", "you're going too fast for me", {"effort": "faster"}, {"effort": "slower"}),
    ("(squats: they are doing it now)", "this is too slow", {"effort": "slower"}, {"effort": "faster"}),
    ("(on hold; shall we carry on?)", "A little slower, please.", {"answer": "yes"}, {"effort": "slower"}),
    ("(on hold; shall we carry on?)", "थोड़ा तेज़", {"answer": "yes"}, {"effort": "faster"}),
    ("How is the craving?", "It's much better", {"change": "easier"}, {"effort": None}),
    ("Shall we do one more round?", "Okay, one more", {"wants": "fun", "answer": "yes"}, {"wants": None, "answer": "yes"}),
    (LINES["en-IN"]["fun_next"], "Yes, one more", {"wants": "fun", "answer": "yes"}, {"wants": "fun"}),
    ("Shall we do one more round?", "Yes, and another joke", {"wants": "fun", "answer": "yes"}, {"wants": "fun"}),
])
def test_what_the_model_mixes_up_is_put_right(monkeypatch, asked, text, model, want):
    async def chat(*_, **__):
        return json.dumps(model)
    monkeypatch.setattr(sarvam, "chat", chat)
    got = asyncio.run(understand(text, asked))
    assert {k: got[k] for k in want} == want


@pytest.mark.parametrize("text", ["slower", "a bit faster please", "थोड़ा धीरे", "धीरे", "ज़रा तेज़ करो", "একটু আস্তে", "थोडं हळू", "కొంచెం నెమ్మదిగా", "கொஞ்சம் மெதுவா", "થોડું ધીમે", "ಸ್ವಲ್ಪ ನಿಧಾನವಾಗಿ"])
def test_a_short_wish_for_another_pace_is_heard(text):
    assert turn(on_hold(), effort="slower", wants="move", answer="yes").name == "repace"        # the model often adds these two
    assert PACE_WORDS.search(text)


def test_her_own_cues_never_sound_like_a_wish_for_another_pace():
    for code, lines in LINES.items():
        for key, line in lines.items():
            if key not in ("slower", "faster"):
                for part in [line] if isinstance(line, str) else line:
                    assert not PACE_WORDS.search(part), (code, key)


def test_enough_is_not_goodbye_but_bye_is():
    s = after_one(full="chair_squats"); turn(s, change="easier")
    assert turn(s, goodbye=True, said_bye=False).name == "ask_reason"
    s = after_one(full="chair_squats"); turn(s, change="easier")
    assert turn(s, answer="no", goodbye=True, said_bye=True).then == "end"


def test_she_does_not_greet_with_a_life_she_made_up(monkeypatch):
    async def chat(*_, **__):
        raise AssertionError("nothing to remember, so no model")
    monkeypatch.setattr(sarvam, "chat", chat)
    said = asyncio.run(hello({"name": "Arjun", "calls": 1, "best": "chair_squats"}, "en-IN"))
    assert "Arjun" in said and said.endswith(LINES["en-IN"]["how"])


@pytest.mark.parametrize("text, facts, wrong", [
    ("You told me you play guitar on Tuesdays.", "- Plays guitar", True), ("You told me you play guitar.", "- Plays guitar", False),
    ("I remember you do chair squats every morning.", "- Chair squats", True), ("I remember your exam is on Friday.", "- Exam is on Friday", False),
    ("मुझे याद है शुक्रवार को आपका exam है।", "- Exam is on Friday", False), ("मुझे याद है आप रोज़ squats करते हैं।", "- Chair squats", True),
    ("I remember your my little sister.", "- my little sister", True)])
def test_invented_days_and_habits_are_caught(text, facts, wrong):
    assert made_up(text, facts) is wrong


def test_the_pace_has_limits():
    s = on_hold()
    while repace(s, "faster"):
        pass
    assert s.tempo == 0.75
    assert turn(s, effort="faster").name == "resume"        # she does not claim a change that did not happen
    while repace(s, "slower"):
        pass
    assert s.tempo == 1.7


@pytest.mark.parametrize("alarm", [{"health": "problem"}, {"medical_emergency": True}, {"self_harm": True}])
def test_an_alarm_outranks_slower(alarm):
    step = turn(on_hold(), effort="slower", **alarm)
    assert step.name != "repace" and step.then is None


def test_a_new_exercise_starts_at_the_normal_pace():
    s = on_hold(tempo=1.3, light=True)
    turn(s, wants="breathe")
    assert s.activity != "chair_squats" and s.tempo == 1 and not s.light


def test_one_more_round_is_offered_once_after_a_full_set():
    s = after_one(full="chair_squats")
    assert turn(s, change="easier").goal == GOALS["one_more"] and s.activity == "chair_squats"
    step = turn(s, answer="yes")
    assert (step.name, step.line, step.then) == ("set_up", "again", "exercise")
    s.done.append("chair_squats"); s.step = "check_in"
    assert turn(s, change="easier").name == "ask_reason"


def test_no_to_another_round_moves_on_without_another_offer():
    s = after_one(full="chair_squats")
    turn(s, change="easier")
    assert turn(s, answer="no").name == "ask_reason" and not s.encore


@pytest.mark.parametrize("kw", [{}, {"full": "chair_squats", "felt": {"chair_squats": "hard"}}, {"full": "chair_squats", "health": "problem"},
                                {"full": "chair_squats", "no_exercise": True}])
def test_no_second_round_when_it_was_cut_short_hard_or_unsafe(kw):
    assert turn(after_one(**kw), change="easier").goal != GOALS["one_more"]


def test_pain_instead_of_a_second_round():
    s = after_one(full="chair_squats")
    turn(s, change="easier")
    assert turn(s, answer="yes", health="problem").then is None


@pytest.mark.parametrize("past, goal", [(None, 8), ((8, True, None), 10), ((8, True, "easy"), 10), ((10, True, "hard"), 8), ((6, True, "hard"), 6),
                                        ((12, True, "easy"), 12), ((3, False, None), 8)])
def test_the_goal_grows_slowly_and_shrinks_when_it_was_hard(past, goal):
    s = State(records={"chair_squats": dict(zip(("n", "full", "felt"), past))} if past else {})
    assert goal_for(s, "chair_squats") == goal
    assert goal_for(s, "march") == ACTIVITIES["march"]["count"]


def test_she_mentions_last_time_only_when_there_is_more_to_try():
    grown = {"chair_squats": {"n": 8, "full": True, "felt": "easy"}}
    s = State(step="ask_place", records=grown)
    assert turn(s, place="home").goal == GOALS["suggest_more"]
    s = State(step="ask_place", records={"chair_squats": {"n": 12, "full": True, "felt": None}})
    assert turn(s, place="home").goal == GOALS["suggest"]


def test_records_from_the_browser_are_checked():
    bad = {"chair_squats": {"n": 5000, "full": True}, "march": {"n": 60, "full": True}, "x": 1, "wall_pushups": {"n": 8, "full": "yes", "felt": "<b>"}}
    assert tidy({"records": bad})["records"] == {"wall_pushups": {"n": 8, "full": False, "felt": None}}
    assert tidy({"records": [1]})["records"] == {}


# ---------------------------------------------------------------- answers that are tapped

def test_every_tapped_answer_is_a_valid_form():
    fields = FORM["properties"]
    for form in CHOICES.values():
        for key, value in form.items():
            assert key in fields and ("enum" not in fields[key] or value in fields[key]["enum"])


def test_a_whole_call_can_be_tapped():
    s = State(step="greet")
    def tap(key):
        assert key in choices(s, s.step), (key, s.step)
        return turn(s, **CHOICES[key])
    assert tap("craving").name == "ask_place"
    assert tap("home").name == "suggest"
    assert tap("yes").name == "ask_health"
    assert tap("healthy").then == "exercise"
    s.done, s.tried, s.full, s.step = ["chair_squats"], ["chair_squats"], "chair_squats", "check_in"
    assert tap("easier").goal == GOALS["one_more"]
    assert tap("enough").name == "ask_reason"
    assert tap("family").name == "ask_plan"
    assert tap("walk").name == "open_end" and s.plan
    assert tap("bye").then == "end"


def test_tapping_unwell_blocks_exercise():
    s = State(step="ask_health", place="home", activity="chair_squats")
    turn(s, **CHOICES["unwell"])
    assert s.health == "problem" and not ACTIVITIES[s.activity]["body"]


def test_nothing_to_tap_in_a_hard_moment():
    assert choices(State(mode="emergency"), "suggest") == [] == choices(State(mode="listening"), "ask_place")
    assert choices(State(asks={"self_harm": 1}), "suggest") == []


# ---------------------------------------------------------------- the shape of a call

def test_a_call_gets_to_an_offer_quickly_and_asks_permission_then_health():
    s = State()
    assert turn(s, trigger="after lunch").name == "ask_place"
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
    assert names == ["ask_place", "suggest", "suggest"]


def test_the_greeting_asks_how_they_are_and_saying_where_leads_straight_to_an_offer():
    for code in LANGUAGES:
        assert LINES[code]["greet"].endswith(LINES[code]["how"]) and LINES[code]["greet_back"].endswith(LINES[code]["how"])
    s = State()
    assert turn(s, place="home", feeling="strong").name == "suggest" and ACTIVITIES[s.activity]["body"]


def test_someone_without_a_craving_is_not_pushed():
    assert turn(State(), feeling="gone").name == "chat"


# ---------------------------------------------------------------- jokes and stories

def test_a_joke_is_always_granted_and_then_leads_back_to_moving():
    s = State()
    for _ in range(4):
        step = turn(s, wants="fun")
        assert step.name == "fun" and step.line == "fun_next"
    assert turn(s, wants="move").name == "ask_place"
    assert turn(s, place="home").name == "suggest"


def test_a_joke_in_the_middle_keeps_the_exercise_on_hold():
    s = on_hold()
    assert turn(s, wants="fun").line == "carry" and s.paused
    assert turn(s, answer="yes").then == "resume"


def test_a_riddle_is_answered_before_anything_else():
    s = State(step="fun", riddle=True)
    step = turn(s, asked_or_shared=True)
    assert step.goal == GOALS["fun_answer"] and step.line == "fun_next" and not s.riddle
    assert turn(s, wants="move").name == "ask_place"


def test_no_to_another_joke_means_let_us_move():
    s = State(step="fun", place="home")
    assert turn(s, answer="no").name == "suggest"


def test_an_offer_made_blind_is_changed_once_the_place_is_known():
    s = State(asks={"place": 1})
    turn(s, wants="move")
    assert s.activity == "palm_press"
    turn(s, place="home")
    assert s.activity == "chair_squats"


def test_no_joke_replaces_the_safety_steps():
    assert turn(State(), wants="fun", medical_emergency=True).name == "emergency"
    s = State()
    turn(s, self_harm=True)
    assert turn(s, wants="fun").name == "listen"


def test_asking_for_a_chai_is_not_asking_for_a_joke(monkeypatch):
    async def model(*_, **__):
        return json.dumps({"wants": "fun"})
    monkeypatch.setattr(sarvam, "chat", model)
    assert asyncio.run(understand("Can I just have a chai instead?", "Want to walk?"))["wants"] is None
    assert asyncio.run(understand("चाय पी लूँ क्या?", "Want to walk?"))["wants"] is None
    assert asyncio.run(understand("Tell me a joke about chai", "Want to walk?"))["wants"] == "fun"
    assert asyncio.run(understand("Sing me something", "Want to walk?"))["wants"] == "fun"


def test_a_plan_for_next_time_is_not_a_wish_to_move_now():
    s = State(step="ask_plan", place="home", health="fine", done=["chair_squats"], tried=["chair_squats"], change="easier", settled=True, asks={"reason": 1, "plan": 1})
    assert turn(s, plan="walk after lunch", wants="move", asked_or_shared=True).name == "open_end"


def test_a_joke_is_not_cut_short_and_the_next_one_is_different(monkeypatch):
    asked = []
    async def model(messages, **_):
        asked.append(messages[0]["content"])
        return "One? Two? " + "And then he walked on. " * 12
    monkeypatch.setattr(sarvam, "chat", model)
    s = State()
    first = asyncio.run(reply(Step("fun", GOALS["fun"]), s, {}, "en-IN", []))
    asyncio.run(reply(Step("fun", GOALS["fun"]), s, {}, "en-IN", []))
    assert first.count("?") == 2 and len(first.split()) > 50
    used = [next(j for j in JOKES if j in a) for a in asked]
    assert used[0] != used[1]


def test_jokes_and_stories_carry_no_triggers():
    for text in JOKES + STORIES:
        assert not re.search(r"\b(tea|chai|coffee|beer|whisky|wine|alcohol|smok\w*|cigar\w*|bidi|paan|tobacco)\b", text, re.I), text


# ---------------------------------------------------------------- memory

def test_a_health_answer_from_before_is_not_asked_again():
    s = State(health="fine", known_health=True)
    assert turn(s, place="home").name == "suggest"
    assert turn(s, answer="yes").name == "set_up"
    said = asyncio.run(reply(Step("set_up", GOALS["set_up"]), s, {}, "en-IN", []))
    assert LINES["en-IN"]["care"] in said


def test_a_remembered_problem_means_nothing_physical_and_she_says_she_remembers():
    s = State(health="problem", known_health=True)
    step = turn(s, place="home")
    assert step.goal == GOALS["suggest_known"] and not ACTIVITIES[s.activity]["body"]
    for _ in range(8):
        turn(s, answer="no", wants="move", health="fine")
        assert not ACTIVITIES[s.activity]["body"]


def test_the_greeting_uses_what_she_remembers_and_ends_with_the_question(monkeypatch):
    async def model(messages, **_):
        assert "Daughter Anu has exams" in messages[0]["content"]
        return "Hi Meera, it's Asha. I hope Anu's exams went well. How are you?"
    monkeypatch.setattr(sarvam, "chat", model)
    said = asyncio.run(hello({"name": "Meera", "calls": 2, "notes": ["Daughter Anu has exams"]}, "en-IN"))
    assert said == "Hi Meera, it's Asha. I hope Anu's exams went well. How are you doing today?"


def test_a_first_greeting_is_a_plain_hello_without_their_reason(monkeypatch):
    async def model(*_, **__):
        raise AssertionError("no model needed")
    monkeypatch.setattr(sarvam, "chat", model)
    said = asyncio.run(hello({"name": "Meera", "reason": "my family", "notes": ["Works nights"]}, "en-IN"))
    assert said == "Hi Meera, I'm Asha, your AI companion. How are you doing today?"
    assert "family" not in asyncio.run(hello({"name": "Meera", "reason": "my family", "calls": 2}, "en-IN"))


def test_saying_i_am_fine_to_the_greeting_does_not_pass_the_health_check():
    s = State()
    assert turn(s, health="fine", answer="yes").name == "ask_place" and s.health is None
    assert turn(s, place="home").name == "suggest" and turn(s, answer="yes").name == "ask_health"


def test_what_the_craving_would_cost_is_said_once_and_not_after_a_slip(monkeypatch):
    async def model(*_, **__):
        return "Shall we do eight slow squats?"
    monkeypatch.setattr(sarvam, "chat", model)
    offer = Step("suggest", GOALS["suggest"])
    said = lambda s: asyncio.run(reply(offer, s, {}, "en-IN", []))
    s = State(reason="my family", stakes="It sets back your goal.", place="home", activity="chair_squats")
    assert said(s) == "It sets back your goal. Shall we do eight slow squats?" and said(s) == "Shall we do eight slow squats?"
    assert "sets back" not in said(State(stakes="It sets back your goal.", slipped=True, activity="chair_squats"))


def test_a_poor_line_about_their_goal_is_not_said(monkeypatch):
    for text, kept in (("Giving in now sets back your goal of quitting for your family.", True), ("I remember you are doing this for your family.", False), ("Why give in now, when your family needs you?", False), ("-", False)):
        async def model(*_, **__):
            return text
        monkeypatch.setattr(sarvam, "chat", model)
        assert bool(asyncio.run(stakes("my family", "en-IN"))) is kept


def test_names_keep_their_vowel_signs():
    assert tidy({"name": "मीरा"})["name"] == "मीरा" and tidy({"name": "A<b>rjun;"})["name"] == "Abrjun"


def test_the_greeting_never_waits_for_a_slow_model(monkeypatch):
    async def broken(*_, **__):
        raise RuntimeError
    monkeypatch.setattr(sarvam, "chat", broken)
    for code in LANGUAGES:
        assert asyncio.run(hello({"calls": 2, "notes": ["x"]}, code)) == LINES[code]["greet_back"]
        assert asyncio.run(hello({}, code)) == LINES[code]["greet"]
    assert asyncio.run(hello({"name": "Meera"}, "en-IN")).startswith("Hi Meera, I'm Asha, your AI companion.")


def test_notes_are_kept_short_and_never_hold_the_darkest_moments():
    notes = memory.tidy_notes(["Works at a bank", "works at a bank", "Said they want to die", "x" * 500, 7, None] + [f"n{i}" for i in range(20)])
    assert notes[0] == "Works at a bank" and len(notes) == memory.MOST and all(len(n) <= 140 for n in notes)
    assert not any("die" in n for n in notes)


def test_a_failed_or_empty_call_never_loses_the_old_notes(monkeypatch):
    async def forgets(*_, **__):
        return '{"notes": [], "health": null, "health_note": null}'
    monkeypatch.setattr(sarvam, "chat", forgets)
    said = [{"who": "caller", "text": "hello"}]
    assert asyncio.run(memory.remember(["Works at a bank"], said))["notes"] == ["Works at a bank"]
    assert asyncio.run(memory.remember(["Works at a bank"], []))["notes"] == ["Works at a bank"]


def test_the_phone_agents_words_become_the_apps_activities():
    assert memory.activities_in("chair squats and slow breathing") == ["chair_squats", "slow_breathing"]
    assert memory.activities_in("wall push-ups") == ["wall_pushups"] and memory.activities_in("") == []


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
    assert pick(State(place="home", mood="stressed")) == "chair_squats" and pick(State(place="home", mood="tired")) == "slow_breathing"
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
        assert len(LINES[code]["counts"]) == MOST_REPS and len(set(LINES[code]["counts"])) == MOST_REPS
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


@pytest.mark.parametrize("note", ["Expressed a lack of desire to live at times", "Talked about wanting to die", "Said life is pointless", "Feels hopeless lately", "Thought of ending it all"])
def test_dark_moments_are_never_kept(note):
    assert memory.tidy_notes([note, "Lives in Pune", "Loves living by the sea"]) == ["Lives in Pune", "Loves living by the sea"]
