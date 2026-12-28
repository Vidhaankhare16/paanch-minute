"""One live call: the caller's microphone in, Asha's voice out, and the coaching on a beat.

Browser protocol (one WebSocket)
  in : binary = 16 kHz mono PCM16 microphone audio
       {"type":"text","text":...}   typed instead of spoken
       {"type":"reason_done"}       the caller's own recording has finished playing
       {"type":"end"}
  out: binary = 4-byte little-endian line number + 24 kHz mono PCM16
       {"type":"live"|"line"|"clear"|"heard"|"partial"|"thinking"|"step"|"move"|"count"|
               "breathe"|"play_reason"|"score"|"help"|"translation"|"ended", ...}
"""
import asyncio
import copy
import json
import logging
import re
import struct
import time
from array import array

from . import brain, sarvam
from .brain import BACKCHANNEL, STOP_WORDS, State, Step
from .config import MAX_CALL_SECONDS
from .lines import LANGUAGES, LINES, MOVES

log = logging.getLogger("call")
BYTES_PER_SECOND = sarvam.TTS_RATE * 2
BREATHS = 4
REPS = 8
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
    lines = LINES[lang]
    return lines["counts"][int(key)] + "!" if key.isdigit() else lines[key]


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
    """Prepare the exercise and breathing cues while the caller is still answering the first questions."""
    keys = ["go", *map(str, range(REPS)), "mid", "two_more", "done", "in", "out", "stopped", "emergency", "self_harm"]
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
        self.lang = lang if lang in LANGUAGES else "hi-IN"
        self.profile = profile
        self.lines = LINES[self.lang]
        self.state = State(has_recording=bool(profile.get("has_recording")), reason=profile.get("reason") or None)
        self.voice = sarvam.Voice(self.lang, LANGUAGES[self.lang][2])
        self.ears = sarvam.Ears(self.lang)
        self.history: list[dict] = []
        self.asked = ""
        self.line_no = 0
        self.play_until = 0.0
        self.speaking: tuple[int, str, float] | None = None   # history index, text, start time
        self.coaching: str | None = None                      # move | breathe | reason
        self.turn: asyncio.Task | None = None
        self.unanswered = ""           # caller words that no reply has covered yet
        self.voiced = False
        self.last_activity = time.monotonic()
        self.nudges = 0
        self.captions_in = profile.get("captions_in")
        self.over = asyncio.Event()
        self.reason_done = asyncio.Event()
        self.tasks: set[asyncio.Task] = set()
        self.moved_seconds = 0.0
        self.reps = 0
        self.why_ended = "caller"
        self.latencies: list[float] = []

    # ------------------------------------------------------------ plumbing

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
                await self.emit("partial", text=text)
                if self.coaching:
                    # Panting, or counting along, must not stop the exercise. "Stop" and "pain" must.
                    if STOP_WORDS.search(text):
                        await self.stop_coaching()
                elif (self.talking or self.thinking) and not BACKCHANNEL.match(text):
                    await self.hush()
            elif kind == "transcript.final" and text:
                await self.on_caller(text)

    async def stop_coaching(self):
        await self.hush()
        self.line_no += 1
        self.play_until = 0
        if pcm := _clips.get((self.lang, "stopped")):
            await self.emit("line", id=self.line_no, text=self.lines["stopped"])
            await self.audio(pcm)

    async def on_caller(self, text: str):
        heard_at = time.monotonic()
        self.last_activity, self.nudges = heard_at, 0
        await self.emit("heard", text=text)
        if self.captions_in:
            self.spawn(self._translate(self.line_no, text, who="caller"))
        if self.coaching:
            self.spawn(self.during_coaching(text, heard_at))
            return
        if self.talking and self.play_until - heard_at > 0.7 and BACKCHANNEL.match(text):
            return      # "haan", "hmm" while Asha is mid-sentence is agreement, not a turn
        if self.thinking:
            await self.hush()
        text = f"{self.unanswered} {text}".strip()      # they kept talking before Asha answered: answer it all together
        self.unanswered = text
        self.turn = self.spawn(self.respond(text, heard_at))

    async def during_coaching(self, text: str, heard_at: float):
        form = await brain.understand(text, "(they are exercising or breathing along with Asha)")
        if any(form[k] for k in ("medical_emergency", "self_harm", "stop_now", "goodbye", "refuses_exercise")) or form["health"] == "problem":
            if self.coaching:
                await self.hush()
            if form["stop_now"] or form["refuses_exercise"]:
                self.state.no_exercise = True
                self.state.step = "after_move"
            self.turn = self.spawn(self.guarded(self.act(form, text, heard_at)))
        else:
            brain.absorb(self.state, form)      # a score called out mid-breath still counts
            self.history.append({"role": "user", "content": text})
            await self.emit("score", before=self.state.before, after=self.state.after)

    # ------------------------------------------------------------ one turn

    async def respond(self, text: str, heard_at: float):
        await self.emit("thinking")
        await self.guarded(self._understand_and_act(text, heard_at))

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
        known = (state.before, state.after)
        brain.absorb(state, form)
        if (state.before, state.after) != known:
            await self.emit("score", before=state.before, after=state.after)
        step = brain.next_step(state, form, self.profile.get("best_move"))
        if state.mode != "steps":
            await self.emit("help", kind="emergency" if state.mode == "emergency" else "support" if state.asks.get("self_harm") else "listening")
        await self.ears.patience(1100 if state.mode == "listening" or step.name in ("ask_reason", "chat") else 600)
        await self.take(step, heard_at)

    async def take(self, step: Step, heard_at: float | None = None):
        """Carry out a step: speak, then run whatever follows it."""
        self.state.step = step.name
        await self.emit("step", name=step.name, move=self.state.move)
        if step.line and not step.goal:
            await self.say(self.lines[step.line], step.line, heard_at)
        elif step.goal:
            try:
                text = await brain.reply(step, self.state, self.profile, self.lang, self.history)
            except Exception as exc:
                log.warning("reply failed: %r", exc)
                text = ""
            if step.line:       # a reaction in the model's words, then the question in ours
                text = " ".join(re.findall(r"[^.!?।]+[.!।]", text)[:1] + [self.lines[step.line]]).strip()
            await self.say(text or self.lines["sorry"], None, heard_at)
        if step.then:
            self.voiced = True      # from here on something really happens, so an interruption must not undo it
        if step.then == "move":
            await self.move()
        elif step.then == "breathe":
            await self.played()
            await self.breathe()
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

    async def move(self):
        """Eight repetitions. The clock keeps the beat here, not the model."""
        state, move = self.state, MOVES[self.state.move]
        beat = move["beat"]
        self.coaching = "move"
        self.line_no += 1
        await self.emit("move", id=state.move, name=move["name"], reps=REPS, beat=beat, round=state.rounds + 1)
        self.asked = self.lines["go"]
        await self.emit("line", id=self.line_no, text=self.lines["go"])
        await clip(self.lang, "go")
        started = time.monotonic()
        length = await self.cue("go")
        start = time.monotonic() + max(1.6, length + 0.5)
        for rep in range(REPS):
            await self.until(start + rep * beat)
            await self.emit("count", n=rep + 1, of=REPS, word=self.lines["counts"][rep])
            used = await self.cue(str(rep))
            self.reps += 1
            extra = {3: "mid", 5: "two_more"}.get(rep)
            if extra and used + len(await clip(self.lang, extra)) / BYTES_PER_SECOND + 0.5 < beat:
                await self.until(start + rep * beat + used + 0.35)
                await self.cue(extra)
        await self.until(start + REPS * beat - 0.4)
        await self.cue("done")
        self.moved_seconds += time.monotonic() - started
        state.rounds += 1
        self.history.append({"role": "assistant", "content": f"{self.lines['go']} {'... '.join(self.lines['counts'])}! {self.lines['done']}"})
        await self.played()
        self.coaching = None
        await self.emit("move_done", rounds=state.rounds, reps=self.reps)
        await self.take(Step("after_move", brain.GOALS["after_move"]))

    async def breathe(self):
        self.coaching = "breathe"
        self.line_no += 1
        lengths = [len(await clip(self.lang, k)) / BYTES_PER_SECOND for k in ("in", "out")]
        inhale, exhale = max(4.0, lengths[0] + 0.8), max(6.0, lengths[1] + 1.2)
        for n in range(BREATHS):
            for phase, seconds in (("in", inhale), ("out", exhale)):
                moment = time.monotonic()
                await self.emit("breathe", phase=phase, seconds=seconds, n=n + 1, of=BREATHS)
                if n < 2:           # after two guided breaths the circle on screen and the quiet are enough
                    await self.cue(phase)
                await self.until(moment + seconds)
        self.state.breathed = True
        self.coaching = None
        await self.emit("breathe_done")
        await self.take(brain.after_breathing(self.state, {}))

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
        self.state.asks["after"] = 1
        state = self.state
        if state.before and state.after and state.after < state.before and state.after <= 6:
            await self.take(Step("close", brain.GOALS["after_recording_close"], then="end"))
        else:
            state.after = None
            await self.take(Step("after_recording", brain.GOALS["after_recording"]))

    # ------------------------------------------------------------ the whole call

    async def watch_silence(self):
        while not self.over.is_set():
            await asyncio.sleep(1)
            busy = self.coaching or self.talking or self.thinking
            if busy:
                self.last_activity = time.monotonic()
                continue
            quiet = time.monotonic() - self.last_activity
            limit = (25 if self.state.mode != "steps" else 12) + 8 * self.nudges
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
                    await self.on_caller(text)
                elif event.get("type") == "reason_done":
                    self.reason_done.set()
                elif event.get("type") == "end":
                    break
        finally:
            self.over.set()

    async def run(self):
        started = time.monotonic()
        try:
            await asyncio.gather(self.voice.open(), self.ears.open())
            await self.emit("live", language=self.lang)
            self.spawn(self.read_socket())
            self.spawn(self.listen())
            self.spawn(sarvam.wake())
            self.spawn(warm(self.lang))
            self.turn = self.spawn(self.say(self.lines["greet"]))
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
            await self.emit("ended", why=self.why_ended, seconds=seconds, before=self.state.before, after=self.state.after,
                            reps=self.reps, moved_seconds=round(self.moved_seconds), move=self.state.move if self.state.rounds or self.reps else None,
                            rounds=self.state.rounds, slipped=self.state.slipped, mode=self.state.mode, reason=self.state.reason)
            await asyncio.gather(self.voice.close(), self.ears.close(), return_exceptions=True)
            if self.latencies:
                mid = sorted(self.latencies)[len(self.latencies) // 2]
                log.info("call over: %ss, %d replies, median reply %.2fs", seconds, len(self.latencies), mid)
        return seconds
