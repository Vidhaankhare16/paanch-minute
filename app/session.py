"""One live call: the caller's microphone in, Asha's voice out, and the coaching on a beat.

Browser protocol (one WebSocket)
  in : binary = 16 kHz mono PCM16 microphone audio
       {"type":"text","text":...}            typed instead of spoken
       {"type":"choice","id":...,"text":...} a tapped answer, one of brain.CHOICES
       {"type":"pause"|"resume"|"skip"}      the buttons under an exercise
       {"type":"pace","to":"slower"|"faster"} the same, for the beat
       {"type":"reason_done"}                the caller's own recording has finished playing
       {"type":"end"}
  out: binary = 4-byte little-endian line number + 24 kHz mono PCM16
       {"type":"live"|"line"|"clear"|"heard"|"partial"|"thinking"|"step"|"choices"|"exercise"|"beat"|"paused"|
               "exercise_done"|"play_reason"|"feeling"|"help"|"translation"|"ended", ...}

If the caller talks during an exercise, the exercise goes on hold, Asha answers, and it picks up
from the same repetition when they are ready.
"""
import asyncio
import copy
import json
import logging
import struct
import time
from array import array

from . import brain, sarvam
from .brain import BACKCHANNEL, PACE_WORDS, STOP_WORDS, State, Step, new_words
from .config import MAX_CALL_SECONDS
from .lines import ACTIVITIES, DEFAULT_LANGUAGE, LANGUAGES, LINES

log = logging.getLogger("call")
BYTES_PER_SECOND = sarvam.TTS_RATE * 2
_clips: dict[tuple[str, str], bytes] = {}
_clip_locks: dict[str, asyncio.Lock] = {}


def trim(pcm: bytes, level: int = 350, keep_ms: int = 40) -> bytes:
    """Cut silence from both ends so a count lands on its beat."""
    samples = array("h", pcm[: len(pcm) // 2 * 2])
    loud = [i for i in range(0, len(samples), 48) if abs(samples[i]) > level]
    if not loud:
        return pcm
    pad = sarvam.TTS_RATE * keep_ms // 1000
    return samples[max(0, loud[0] - pad): loud[-1] + pad * 3].tobytes()


def cue_text(lang: str, key: str) -> str:
    """Cue keys: a line name, a digit for a count, or surf0..surf5."""
    lines = LINES[lang]
    if key.isdigit():
        return lines["counts"][int(key)] + "."
    return lines["surf"][int(key[4:])] if key.startswith("surf") else lines[key]


async def clip(lang: str, key: str) -> bytes:
    """A fixed cue, synthesised once per language and kept in memory."""
    lock = _clip_locks.setdefault(lang, asyncio.Lock())
    async with lock:
        if (lang, key) not in _clips:
            await _make_clips(lang, [key])
    return _clips.get((lang, key), b"")


async def _make_clips(lang: str, keys: list[str], shared: sarvam.Voice | None = None) -> None:
    voice = shared or sarvam.Voice(lang, LANGUAGES[lang][2])
    try:
        for key in keys:
            pcm = b"".join([c async for c in voice.speak(cue_text(lang, key))])
            if pcm:
                _clips[(lang, key)] = trim(pcm)
    finally:
        if not shared:
            await voice.close()


async def warm(lang: str) -> None:
    """Prepare the exercise cues while the caller is still answering the first questions."""
    keys = ["fun_lead", "go", *map(str, range(8)), "slower", "faster", "lighter", "again", "done", "resume", "hold", "release", "mid", "two_more", "emergency", "self_harm", "in", "out",
            "pace_go", "pace_mid", "pace_end", "hold_leg", *(f"surf{i}" for i in range(6)), *map(str, range(8, 12))]
    voice = sarvam.Voice(lang, LANGUAGES[lang][2])
    try:
        for key in keys:
            async with _clip_locks.setdefault(lang, asyncio.Lock()):    # per cue, so clip() never waits for the whole list
                if (lang, key) not in _clips:
                    await _make_clips(lang, [key], voice)
    finally:
        await voice.close()


class Call:
    def __init__(self, socket, lang: str, profile: dict):
        self.socket = socket
        self.lang = lang if lang in LANGUAGES else DEFAULT_LANGUAGE
        self.profile = profile
        self.lines = LINES[self.lang]
        self.state = State(has_recording=bool(profile.get("has_recording")), reason=profile.get("reason") or None,
                           health=profile.get("health"), known_health=bool(profile.get("health")), records=profile.get("records") or {})
        self.voice = sarvam.Voice(self.lang, LANGUAGES[self.lang][2])
        self.ears = sarvam.Ears(self.lang)
        self.history: list[dict] = []
        self.asked = ""
        self.line_no = 0
        self.play_until = 0.0
        self.speaking: tuple[int, str, float] | None = None   # history index, text, start time
        self.coaching: str | None = None                      # an activity, or "reason"
        self.progress = 0              # repetitions (or seconds, breaths, waves) finished in the current activity
        self.of = 0                    # how many the current activity has
        self.held_at: float | None = None       # when talking put an exercise on hold and nobody has answered yet
        self.repaced_at = 0.0          # when she last said "a little slower", which may come back as an echo
        self.turn: asyncio.Task | None = None
        self.unanswered = ""           # caller words that no reply has covered yet
        self.voiced = False
        self.last_activity = time.monotonic()
        self.nudges = 0
        self.captions_in = profile.get("captions_in")
        self.over = asyncio.Event()
        self.reason_done = asyncio.Event()
        self.tasks: set[asyncio.Task] = set()
        self.did: dict[str, int] = {}           # activity -> amount finished
        self.best: dict[str, dict] = {}         # activity -> its best round in this call
        self.why_ended = "caller"
        self.latencies: list[float] = []

    # ------------------------------------------------------------ plumbing

    async def prepare(self):
        self.state.stakes = await brain.stakes(self.state.reason, self.lang)

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception():
            log.error("call task failed", exc_info=task.exception())

    async def emit(self, event: str, /, **data):
        try:
            await self.socket.send_text(json.dumps({"type": event, **data}, ensure_ascii=False))
        except Exception:
            self.over.set()

    async def audio(self, pcm: bytes):
        try:
            await self.socket.send_bytes(struct.pack("<I", self.line_no) + pcm)
        except Exception:
            self.over.set()
        now = time.monotonic()
        self.play_until = max(now + 0.08, self.play_until) + len(pcm) / BYTES_PER_SECOND

    @property
    def talking(self) -> bool:
        return time.monotonic() < self.play_until

    @property
    def thinking(self) -> bool:
        return self.turn is not None and not self.turn.done()

    async def played(self):
        """Wait until the caller has heard everything sent so far."""
        while (left := self.play_until - time.monotonic()) > 0:
            await asyncio.sleep(left)
        self.last_activity = time.monotonic()

    # ------------------------------------------------------------ speaking

    async def say(self, text: str, key: str | None = None, heard_at: float | None = None):
        """Speak one line and leave it in the history. Returns once all audio is sent."""
        self.line_no += 1
        self.asked = text
        self.history.append({"role": "assistant", "content": text})
        await self.emit("line", id=self.line_no, text=text)
        if self.captions_in:
            self.spawn(self._translate(self.line_no, text))
        self.speaking = None
        first = True

        async def chunks():
            if key and (self.lang, key) in _clips:
                yield _clips[(self.lang, key)]
            else:
                async for chunk in self.voice.speak(text):
                    yield chunk

        async for chunk in chunks():
            if first:
                first = False
                self.voiced, self.unanswered = True, ""
                self.speaking = (len(self.history) - 1, text, max(time.monotonic(), self.play_until))
                if heard_at:
                    self.latencies.append(time.monotonic() - heard_at)
            await self.audio(chunk)

    async def _translate(self, line: int, text: str, who: str = "asha"):
        if self.lang == self.captions_in:
            return
        fixed = next((LINES[self.captions_in][k] for k, v in self.lines.items() if v == text), None)
        try:
            await self.emit("translation", id=line, who=who, text=fixed or await sarvam.translate(text, self.lang, self.captions_in))
        except Exception as exc:
            log.warning("caption translation failed: %r", exc)

    async def hush(self):
        """The caller spoke over Asha: stop the audio and remember only what they actually heard."""
        if self.turn and not self.turn.done():
            self.turn.cancel()
            await asyncio.gather(self.turn, return_exceptions=True)
        if self.talking and self.speaking:
            index, text, started = self.speaking
            total = self.play_until - started
            share = min(1.0, max(0.0, (time.monotonic() - started) / total)) if total > 0 else 1
            words = text.split()
            heard = " ".join(words[: max(1, round(len(words) * share))])
            if share < 0.9 and index < len(self.history):
                self.history[index]["content"] = heard + "..."
        self.speaking = None
        self.play_until = 0
        self.coaching = None
        self.line_no += 1
        await self.emit("clear", id=self.line_no)

    # ------------------------------------------------------------ listening

    async def listen(self):
        while not self.over.is_set():
            event = await self.ears.events.get()
            kind, text = event["event"], (event.get("text") or "").strip()
            if kind == "vad.speech_start":
                self.last_activity = time.monotonic()
            elif kind == "transcript.partial" and text:
                self.last_activity = time.monotonic()
                if self.coaching == "reason":
                    continue
                if self.coaching:
                    # Panting or counting along must not stop the exercise. Talking to Asha must.
                    fresh = new_words(text, self.lang)
                    pace = self.asks_pace(text)
                    if fresh >= 2 or pace or STOP_WORDS.search(text):
                        await self.pause()
                    if not fresh and not pace:
                        continue
                elif (self.talking or self.thinking) and not BACKCHANNEL.match(text):
                    await self.hush()
                await self.emit("partial", text=text)
            elif kind == "transcript.final" and text:
                await self.on_caller(text)

    def asks_pace(self, text: str) -> bool:
        return bool(PACE_WORDS.search(text)) and time.monotonic() - self.repaced_at > 4

    async def pause(self, by_voice: bool = True):
        """Put the exercise on hold, keeping count of what is already done."""
        if not self.coaching or self.coaching == "reason":
            return
        key = self.coaching
        await self.hush()
        self.state.paused = True
        self.held_at = time.monotonic() if by_voice else None
        self.last_activity = time.monotonic()
        self.asked = "(the exercise is on hold; shall we carry on?)"
        await self.emit("paused", id=key, done=self.progress, of=self.of)

    async def carry_on(self):
        """Pick the exercise up from where it stopped."""
        if self.state.paused:
            self.turn = self.spawn(self.guarded(self.take(Step("resume", then="resume"))))

    async def on_caller(self, text: str, typed: bool = False, form: dict | None = None):
        heard_at = time.monotonic()
        self.last_activity, self.nudges = heard_at, 0
        if self.coaching == "reason":
            self.spawn(self.during_recording(text, heard_at))
            return
        if self.coaching or self.held_at:
            if not typed and not new_words(text, self.lang) and not STOP_WORDS.search(text) and not self.asks_pace(text):
                if self.held_at:        # it only sounded like talking: carry straight on
                    self.held_at = None
                    await self.carry_on()
                return
            await self.pause()
        self.held_at = None
        await self.emit("heard", text=text)
        if self.captions_in:
            self.spawn(self._translate(self.line_no, text, who="caller"))
        if not typed and self.talking and self.play_until - heard_at > 0.7 and BACKCHANNEL.match(text):
            return      # "haan", "hmm" while Asha is mid-sentence is agreement, not a turn
        if self.thinking:
            await self.hush()
        form = None if self.unanswered else form
        text = f"{self.unanswered} {text}".strip()      # they kept talking before Asha answered: answer it all together
        self.unanswered = text
        self.turn = self.spawn(self.respond(text, heard_at, form))

    async def during_recording(self, text: str, heard_at: float):
        """Their own recording is playing. Only something serious may cut it short."""
        form = await brain.understand(text, "(they are listening to their own recording)")
        if any(form[k] for k in ("medical_emergency", "self_harm", "stop_now", "goodbye")):
            if self.coaching:
                await self.hush()
                self.state.played = True
            self.turn = self.spawn(self.guarded(self.act(form, text, heard_at)))
        else:
            self.history.append({"role": "user", "content": text})

    # ------------------------------------------------------------ one turn

    async def respond(self, text: str, heard_at: float, form: dict | None = None):
        await self.emit("thinking")
        await self.guarded(self.act(form, text, heard_at) if form else self._understand_and_act(text, heard_at))

    async def _understand_and_act(self, text: str, heard_at: float):
        await self.act(await brain.understand(text, self.asked), text, heard_at)

    async def guarded(self, work):
        """Whatever breaks, the caller must never be left in silence."""
        try:
            await work
        except Exception:
            log.exception("turn failed")
            self.coaching = None
            await self.say(self.lines["emergency" if self.state.mode == "emergency" else "sorry"])

    async def act(self, form: dict, text: str, heard_at: float):
        before, spoken = copy.deepcopy(self.state), len(self.history)
        self.voiced = False
        try:
            await self._act(form, text, heard_at)
        except asyncio.CancelledError:
            if not self.voiced:     # Asha never got to speak, so nothing was asked and nothing changed
                self.state = before
                del self.history[spoken:]
            raise

    async def _act(self, form: dict, text: str, heard_at: float):
        self.history.append({"role": "user", "content": text})
        state = self.state
        known = (state.before, state.after, state.change)
        brain.absorb(state, form)
        if (state.before, state.after, state.change) != known:
            await self.emit("feeling", before=state.before, after=state.after, change=state.change)
        on_hold = state.activity if state.paused else None
        step = brain.next_step(state, form, self.profile.get("best"))
        if on_hold and not state.paused:        # they chose to leave it there: what they did still counts
            await self.finish(on_hold, partly=True)
        if state.mode != "steps":
            await self.emit("help", kind="emergency" if state.mode == "emergency" else "support" if state.asks.get("self_harm") else "listening")
        await self.ears.patience(1100 if state.mode == "listening" or step.name in ("ask_reason", "ask_plan", "after_recording", "chat", "picture", "paused_stay", "fun") else 700)
        await self.take(step, heard_at)

    async def take(self, step: Step, heard_at: float | None = None):
        """Carry out a step: speak, then run whatever follows it."""
        self.state.step = step.name
        await self.emit("step", name=step.name, activity=self.state.activity)
        if step.name != "fun":      # after a joke they are offered once it has been told
            await self.emit("choices", ids=brain.choices(self.state, step.name))
        if step.line and not step.goal:
            await self.say(self.lines[step.line], step.line, heard_at)
        elif step.goal:
            writing = brain.reply(step, self.state, self.profile, self.lang, self.history, self.how_far())
            if step.goal == brain.GOALS["fun"]:      # a story takes a moment to write, so she says "sure" while it is being written
                writing = asyncio.create_task(writing)
                self.tasks.add(writing)
                writing.add_done_callback(self.tasks.discard)
                await self.say(self.lines["fun_lead"], "fun_lead", heard_at)
                heard_at = None
            try:
                text = await writing
            except Exception as exc:
                log.warning("reply failed: %r", exc)
                text = ""
            if step.name == "fun":
                self.state.riddle = text.endswith("?")      # then their answer comes first, not our next question
                text = f"{text or self.lines['sorry']} {self.lines[step.line] if step.line and text and not self.state.riddle else ''}".strip()
            elif step.line:     # a reaction in the model's words, then the question in ours
                text = brain.before_line(text, self.lines[step.line], 1 if step.line == "health" else 2)
            await self.say(text or self.lines["sorry"], None, heard_at)
            if step.name == "fun":
                await self.emit("choices", ids=brain.choices(self.state, "fun"))
        if step.then:
            self.voiced = True      # from here on something really happens, so an interruption must not undo it
        if step.then == "exercise":
            await self.exercise()
        elif step.then == "resume":
            await self.exercise(resuming=True, lead=step.name != "repace")
        elif step.then == "reason":
            await self.played()
            await self.play_reason()
        elif step.then == "end":
            await self.played()
            await asyncio.sleep(0.4)
            self.why_ended = "asha"
            self.over.set()

    # ------------------------------------------------------------ coaching on a beat

    async def cue(self, key: str) -> float:
        pcm = await clip(self.lang, key)
        await self.audio(pcm)
        return len(pcm) / BYTES_PER_SECOND

    async def until(self, moment: float):
        await asyncio.sleep(max(0, moment - time.monotonic()))

    def how_far(self) -> str:
        act = ACTIVITIES.get(self.state.activity or "")
        if not act or not self.state.paused:
            return ""
        return f"{self.progress} of {self.of} {'seconds' if act['kind'] == 'pace' else 'done'}"

    async def beat(self, phase: str, n: int, seconds: float, **extra):
        await self.emit("beat", phase=phase, n=n, of=self.of, seconds=round(seconds, 2), **extra)

    async def exercise(self, resuming: bool = False, lead: bool = True):
        """Guide one activity. The clock keeps the beat here, not the model."""
        state = self.state
        key, act = state.activity, ACTIVITIES[state.activity]
        if not resuming:
            self.progress, self.of = 0, brain.goal_for(state, key)
        # Show the position first, let the explanation finish, and leave a moment to get into place.
        await self.emit("exercise", id=key, kind=act["kind"], of=self.of, done=self.progress, resuming=resuming)
        if not resuming:
            state.paused = True         # if they speak while getting ready, it is simply on hold at zero
            await self.played()
            await asyncio.sleep(2.2 if act["body"] else 0.8)
        elif not lead:                  # "sure, a little slower" has just been said, and leads straight in
            await self.played()
            self.repaced_at = time.monotonic()
            await asyncio.sleep(0.5)
        state.paused, self.held_at = False, None
        self.coaching = key
        self.line_no += 1
        self.asked = f"({act['name']}: they are doing it now, along with Asha)"
        opening = ("resume" if self.progress else act.get("cue")) if lead else None
        if opening:
            await self.emit("line", id=self.line_no, text=self.lines[opening])
            await self.until(time.monotonic() + max(1.2, await self.cue(opening) + 0.5))
        await getattr(self, f"_{act['kind']}")(act)
        await self.emit("line", id=self.line_no, text=self.lines["pace_end" if act["kind"] == "pace" else "done"])
        await self.cue("pace_end" if act["kind"] == "pace" else "done")
        self.history.append({"role": "assistant", "content": self.lines["done"]})
        await self.played()
        self.coaching = None
        again = state.full == key
        state.done.append(key)
        state.tried.append(key)
        state.full = key
        await self.finish(key)
        await self.take(Step("check_in", brain.GOALS["check_in_again" if again else "check_in"]))

    async def finish(self, key: str, partly: bool = False):
        if self.progress:
            self.did[key] = self.did.get(key, 0) + self.progress
            self.note_best(key, not partly)
            if partly:
                self.state.done.append(key)
        self.progress = 0
        await self.emit("exercise_done", id=key, partly=partly)

    def note_best(self, key: str, full: bool):
        """What she builds on next time. A finished round counts for more than a longer unfinished one."""
        kept = self.best.get(key)
        if not kept or (full, self.progress) > (kept["full"], kept["n"]):
            self.best[key] = {"n": self.progress, "full": full}

    async def _reps(self, act: dict):
        start, first, beat = time.monotonic(), self.progress, act["beat"] * self.state.tempo
        for rep in range(first, self.of):
            at = start + (rep - first) * beat
            await self.until(at)
            await self.beat("rep", rep + 1, beat)
            used = await self.cue(str(rep))
            extra = {3: "mid", self.of - 3: "two_more"}.get(rep)
            if extra and used + len(await clip(self.lang, extra)) / BYTES_PER_SECOND + 0.6 < beat:
                await self.until(at + used + 0.4)
                await self.cue(extra)
            await self.until(at + beat - 0.05)
            self.progress = rep + 1

    async def _hold(self, act: dict):
        on, off = act["on"] * (0.7 if self.state.light else 1), act["off"] * self.state.tempo      # slower means more rest, not a longer strain
        for n in range(self.progress, self.of):
            for phase, seconds, key in (("on", on, act.get("hold", "hold")), ("off", off, "release")):
                moment = time.monotonic()
                await self.beat(phase, n + 1, seconds)
                await self.cue(key)
                if phase == "off":
                    self.progress = n + 1
                    if n + 1 == self.of:
                        seconds = 2.5
                await self.until(moment + seconds)

    async def _pace(self, act: dict):
        start, first = time.monotonic(), self.progress
        await self.beat("pace", first, self.of - first, bpm=min(124, round(act["bpm"] / self.state.tempo)))
        for second in range(first, self.of):
            if second and second % 25 == 0 and self.of - second > 8:
                await self.cue("pace_mid")
            await self.until(start + second - first + 1)
            self.progress = second + 1

    async def _breath(self, act: dict):
        for n in range(self.progress, self.of):
            for phase in ("in", "out"):
                spoken = len(await clip(self.lang, phase)) / BYTES_PER_SECOND
                moment, seconds = time.monotonic(), max(act[phase] * self.state.tempo, spoken + 0.6)
                await self.beat(phase, n + 1, seconds)
                if n < 3 or n == self.of - 1:      # once it has settled, the screen and the quiet are enough
                    await self.cue(phase)
                await self.until(moment + seconds)
            self.progress = n + 1

    async def _wave(self, act: dict):
        for n in range(self.progress, self.of):
            spoken = len(await clip(self.lang, f"surf{n}")) / BYTES_PER_SECOND
            moment, seconds = time.monotonic(), max(act["each"] * self.state.tempo, spoken + 3.5)
            await self.beat("wave", n + 1, seconds)
            await self.emit("line", id=self.line_no, text=self.lines["surf"][n])
            if self.captions_in:
                self.spawn(self._translate(self.line_no, self.lines["surf"][n]))
            await self.cue(f"surf{n}")
            await self.until(moment + seconds)
            self.progress = n + 1

    async def play_reason(self):
        """The heart of the call: their own voice, or their child's, played from their own phone."""
        self.coaching = "reason"
        self.reason_done.clear()
        await self.emit("play_reason")
        try:
            await asyncio.wait_for(self.reason_done.wait(), 35)
        except TimeoutError:
            pass
        self.state.played = True
        self.coaching = None
        self.last_activity = time.monotonic()
        await asyncio.sleep(0.8)
        await self.take(Step("after_recording", brain.GOALS["after_recording"]))

    # ------------------------------------------------------------ the whole call

    async def watch_silence(self):
        while not self.over.is_set():
            await asyncio.sleep(1)
            if self.held_at and not self.thinking and time.monotonic() - self.last_activity > 4:
                self.held_at = None         # it went on hold for a noise that never became words
                await self.carry_on()
                continue
            busy = self.coaching or self.talking or self.thinking
            if busy:
                self.last_activity = time.monotonic()
                continue
            quiet = time.monotonic() - self.last_activity
            limit = (25 if self.state.mode != "steps" else 14) + 10 * self.nudges
            if quiet > limit:
                self.nudges += 1
                self.last_activity = time.monotonic()
                asked = self.asked
                if self.nudges <= 2:
                    await self.say(self.lines["nudge" if self.nudges == 1 else "nudge2"])
                    self.asked = asked      # the question still stands
                elif self.state.mode == "steps":
                    await self.take(Step(self.state.step, line="leave", then="end"))
                else:
                    self.nudges = 1         # never hang up on someone in distress

    async def read_socket(self):
        try:
            while not self.over.is_set():
                message = await self.socket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if data := message.get("bytes"):
                    if len(data) <= 16000:
                        await self.ears.send(data)
                    continue
                event = json.loads(message.get("text") or "{}")
                if event.get("type") == "text" and (text := str(event.get("text", "")).strip()[:400]):
                    if self.talking and not self.coaching:
                        await self.hush()
                    await self.on_caller(text, typed=True)
                elif event.get("type") == "choice" and event.get("id") in brain.CHOICES:
                    if self.talking and not self.coaching:
                        await self.hush()
                    await self.on_caller(str(event.get("text") or event["id"]).strip()[:80], typed=True, form=dict(brain.CHOICES[event["id"]]))
                elif event.get("type") == "pace" and event.get("to") in ("slower", "faster") and self.coaching not in (None, "reason"):
                    await self.pause(by_voice=False)
                    changed = brain.repace(self.state, event["to"])
                    self.turn = self.spawn(self.guarded(self.take(Step("repace", line=event["to"], then="resume") if changed else Step("resume", then="resume"))))
                elif event.get("type") == "pause":
                    await self.pause(by_voice=False)
                elif event.get("type") == "resume":
                    await self.hush()
                    await self.carry_on()
                elif event.get("type") == "skip" and (self.state.paused or self.coaching not in (None, "reason")):
                    await self.pause(by_voice=False)
                    await self.hush()
                    self.state.paused = False
                    self.state.tried.append(self.state.activity)
                    await self.finish(self.state.activity, partly=True)
                    self.turn = self.spawn(self.guarded(self.take(Step("check_in", brain.GOALS["check_in_partial"]))))
                elif event.get("type") == "reason_done":
                    self.reason_done.set()
                elif event.get("type") == "end":
                    break
        finally:
            self.over.set()

    async def run(self):
        started = time.monotonic()
        try:
            _, _, greeting = await asyncio.gather(self.voice.open(), self.ears.open(), brain.hello(self.profile, self.lang))
            await self.emit("live", language=self.lang)
            self.spawn(self.read_socket())
            self.spawn(self.listen())
            self.spawn(sarvam.wake())
            self.spawn(warm(self.lang))
            if self.state.reason:
                self.spawn(self.prepare())
            self.turn = self.spawn(self.say(greeting))
            await self.emit("choices", ids=brain.choices(self.state, "greet"))
            self.spawn(self.watch_silence())
            try:
                await asyncio.wait_for(self.over.wait(), MAX_CALL_SECONDS)
            except TimeoutError:
                await self.hush()
                self.why_ended = "time"
                await self.say(self.lines["time_up"])
                await self.played()
        finally:
            seconds = round(time.monotonic() - started)
            for task in list(self.tasks):
                task.cancel()
            state = self.state
            if self.progress and state.activity:        # hung up in the middle: what they did still counts
                self.did[state.activity] = self.did.get(state.activity, 0) + self.progress
                self.note_best(state.activity, False)
            await self.emit("ended", why=self.why_ended, seconds=seconds, before=state.before, after=state.after, change=state.change,
                            did=self.did, records={k: {**v, "felt": state.felt.get(k)} for k, v in self.best.items()}, trigger=state.trigger, place=state.place, reason=state.reason, plan=state.plan,
                            slipped=state.slipped, mode=state.mode)
            await asyncio.gather(self.voice.close(), self.ears.close(), return_exceptions=True)
            if self.latencies:
                mid = sorted(self.latencies)[len(self.latencies) // 2]
                log.info("call over: %ss, %d replies, median reply %.2fs", seconds, len(self.latencies), mid)
        return seconds
