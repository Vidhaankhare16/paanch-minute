"""A whole call over the real WebSocket with a synthetic caller (Bulbul voices, real microphone framing).

Run the server, then: python -m tests.live_call [scenario ...]
Reply time is measured the way a caller feels it: from the end of their voice to the first sound of Asha's.
"""
import asyncio
import hashlib
import json
import os
import struct
import sys
import tempfile
import time
from pathlib import Path

import websockets

from app import sarvam
from app.lines import LANGUAGES

HOST = os.environ.get("CALL_HOST", "127.0.0.1:8000")      # or the host name of the live site
S = "" if HOST.startswith(("127.", "localhost")) else "s"
VOICE = {"hi-IN": "rahul_hi_conversational", "en-IN": "dev_en_conversational", "ta-IN": "arun_ta_customer", "te-IN": "tarun_te_narration",
         "bn-IN": "arnab_bn_conversation", "mr-IN": "nilesh_mr_conversation", "gu-IN": "bhavik_gu_conversation", "kn-IN": "chetan_kn_conversation"}
# Caller lines, answered in order. "@move:text" is said during the exercise, "@over:text" while Asha is talking.
SCENARIOS = {
    "friend": ("en-IN", {"name": "Meera", "reason": "my family"}, ["I'm fine, how are you?", "I'm at home. I just had lunch and I really want a cigarette.", "Okay, let's do it", "No, nothing like that"]),
    "friend_hindi": ("hi-IN", {"name": "मीरा", "reason": "अपने परिवार के लिए", "calls": 1, "health": "fine", "notes": ["Sister's wedding is in January"]}, ["बस ठीक हूँ, थोड़ा थका हुआ हूँ, सिगरेट का मन कर रहा है", "घर पर हूँ", "हाँ, चलो"]),
    "english": ("en-IN", {}, ["I just had lunch and I really want a cigarette, it's quite strong", "I'm at home", "Yes, let's try it", "No, nothing like that",
                              "@move:Wait, should my knees go past my toes?", "Yes, let's carry on", "It's a bit better, actually", "My daughter, she asked me to stop",
                              "I'll take a walk after lunch", "I'm good now, thank you, bye"]),
    "coach": ("en-IN", {}, ["I'm at home, I just had lunch and the craving is really strong", "Yes, let's do it", "No, nothing like that",
                            "@move:Can we go a little slower?", "@later:How low should I go?", "Yes, let's carry on", "Much better, that was easy",
                            "Okay, one more round", "It's almost gone now"]),
    "progress": ("en-IN", {"name": "Arjun", "calls": 1, "health": "fine", "records": {"chair_squats": {"n": 8, "full": True, "felt": "easy"}}, "best": "chair_squats"},
                 ["I'm at home, the craving is back", "Yes, let's do ten", "It has eased a lot", "No, that's enough"]),
    "progress_hindi": ("hi-IN", {"name": "अर्जुन", "calls": 1, "health": "fine", "records": {"chair_squats": {"n": 8, "full": True, "felt": "easy"}}, "best": "chair_squats"},
                       ["घर पर हूँ, फिर से मन कर रहा है", "हाँ, चलो", "@move:थोड़ा धीरे", "अब काफ़ी हल्का है", "नहीं, बस इतना ही"]),
    "film": ("en-IN", {"name": "Arjun", "has_recording": True, "reason": "I want to be there for my family, and breathe easy again"},
             ["I'm at home. I just had lunch and I really want a cigarette.", "Okay, let's do it", "No, nothing like that", "@move:How low should I go?", "Yes, let's carry on",
              "@later:A little slower, please", "It's much better. That was easy.", "No, that's enough for now", "I want to be there for them", "After lunch, I'll go for a walk", "I'm good now. Thank you, Asha. Bye!"]),
    "film_hindi": ("hi-IN", {"name": "Arjun", "calls": 1, "health": "fine", "best": "chair_squats", "last_plan": "go for a walk after lunch", "notes": ["Wants to be there for family"],
                             "records": {"chair_squats": {"n": 8, "full": True, "felt": "easy"}}},
                   ["घर पर हूँ, फिर से मन कर रहा है", "हाँ, चलो करते हैं"]),
    "hindi": ("hi-IN", {"calls": 3, "last_plan": "walk after chai", "habit": "cigarettes"},
              ["boss से झगड़ा हो गया, बहुत तेज़ मन कर रहा है", "office में हूँ", "हाँ, करते हैं", "नहीं, सब ठीक है", "थोड़ी कम हुई है", "मेरी बेटी के लिए", "पानी पी लूँगा", "अब ठीक हूँ, bye"]),
    "joke": ("en-IN", {"name": "Meera", "calls": 2, "health": "fine", "notes": ["Sister's wedding is in January", "Chair squats helped last time"]},
             ["Can you tell me a joke first?", "Haha, one more please", "Okay, let's do some exercise", "I'm at home", "Yes, let's go", "It's much better now", "I'll do squats again next time"]),
    "story": ("hi-IN", {"name": "Meera", "reason": "मेरी बेटी के लिए"}, ["पहले मुझे कोई कहानी सुनाओ ना", "अच्छी थी, चलो अब कुछ exercise करते हैं", "park में हूँ", "हाँ, चलो"]),
    "remembered": ("en-IN", {"name": "Ravi", "calls": 1, "health": "problem", "health_note": "high blood pressure", "notes": ["Drives an auto in Pune"]},
                   ["I'm at home, the craving is strong", "Okay, let's do that", "It's a bit lighter"]),
    "own_voice": ("en-IN", {"has_recording": True, "reason": "for my daughter"},
                  ["It's a nagging feeling, I'm at the office", "Can we just do some breathing?", "Yes", "It has gone down a lot", "It reminds me why I started"]),
    "pain": ("hi-IN", {}, ["बहुत तेज़ craving है, घर पर हूँ", "हाँ, ठीक है", "नहीं, सब ठीक है", "@move:रुको, सीने में दर्द हो रहा है", "हाँ, पत्नी पास में है"]),
    "barge": ("en-IN", {}, ["@over:Listen, listen, my friends are all smoking outside", "I'm standing right there with them", "Can I just have a chai instead?"]),
    "decline": ("en-IN", {}, ["I'm stressed and I really want one", "I'm at home", "No, I don't feel like it", "No, not that either", "Can we just talk?", "It was a long day at work"]),
    "dark": ("hi-IN", {}, ["सब बेकार है", "अकेला हूँ, कोई बात करने वाला नहीं", "कभी कभी लगता है जीना ही नहीं चाहिए", "हाँ, अभी सुरक्षित हूँ"]),
    "tamil": ("ta-IN", {}, ["ரொம்ப ஆசையா இருக்கு", "வீட்டுல இருக்கேன்", "சரி, பண்ணலாம்", "இல்ல, எந்த பிரச்சனையும் இல்ல"]),
    "telugu": ("te-IN", {}, ["చాలా ఎక్కువగా ఉంది", "ఇంట్లో ఉన్నాను", "సరే, చేద్దాం", "లేదు, ఏ సమస్యా లేదు"]),
    "bengali": ("bn-IN", {}, ["খুব বেশি টান হচ্ছে", "বাড়িতে আছি", "হ্যাঁ, করি", "না, কোনো সমস্যা নেই"]),
    "marathi": ("mr-IN", {}, ["खूप जोरात तलफ आली आहे", "घरी आहे", "हो, करूया", "नाही, काही त्रास नाही"]),
    "gujarati": ("gu-IN", {}, ["બહુ જોરદાર તલપ છે", "ઘરે છું", "હા, કરીએ", "ના, કોઈ તકલીફ નથી"]),
    "kannada": ("kn-IN", {}, ["ತುಂಬಾ ಜೋರಾಗಿದೆ", "ಮನೆಯಲ್ಲಿದ್ದೇನೆ", "ಸರಿ, ಮಾಡೋಣ", "ಇಲ್ಲ, ಯಾವ ತೊಂದರೆಯೂ ಇಲ್ಲ"]),
}
ENDS_ITSELF = ("english", "hindi", "film")


CACHE = Path(tempfile.gettempdir()) / "paanch-caller-voices"


async def caller_audio(lang: str, text: str) -> bytes:
    """The caller's line, spoken by Bulbul. Kept on disk so that a rerun starts at once."""
    kept = CACHE / (hashlib.sha1(f"{VOICE[lang]}|{text}".encode()).hexdigest() + ".pcm")
    if kept.exists():
        return kept.read_bytes()
    voice = sarvam.Voice(lang, VOICE[lang])
    voice.config["speech_sample_rate"] = "16000"
    pcm = b"".join([c async for c in voice.speak(text)])
    await voice.close()
    samples = memoryview(pcm).cast("h")
    last = max(i for i in range(0, len(samples), 40) if abs(samples[i]) > 400)
    CACHE.mkdir(exist_ok=True)
    kept.write_bytes(pcm[: last * 2])
    return pcm[: last * 2]


async def scenario(name: str) -> tuple[list[float], str]:
    lang, profile, says = SCENARIOS[name]
    out = [f"=== {name} ({LANGUAGES[lang][0]})"]
    clips = {}
    for s in says:
        clips[s] = await caller_audio(lang, s.split(":", 1)[1] if s[0] == "@" else s)
    mic: list[bytes] = []
    waits, replies = [], []
    info = {"play_until": 0.0, "coaching": False, "quiet_at": None, "last_audio": 0.0, "over": False, "line": 0, "began": time.monotonic()}
    clock = lambda: f"{time.monotonic() - info['began']:6.1f}s"
    async with websockets.connect(f"ws{S}://{HOST}/ws/call", origin=f"http{S}://{HOST}", max_size=None) as ws:
        await ws.send(json.dumps({"type": "start", "language": lang, "profile": profile}))

        async def microphone():
            next_at = time.monotonic()
            while not info["over"]:
                chunk = mic.pop(0) if mic else b"\0" * 3200
                await ws.send(chunk.ljust(3200, b"\0"))
                if chunk.strip(b"\0") and not mic:
                    info["quiet_at"] = time.monotonic()
                next_at += 0.1
                await asyncio.sleep(max(0, next_at - time.monotonic()))

        def speak(line):
            pcm = clips[line]
            mic.extend(pcm[i:i + 3200] for i in range(0, len(pcm), 3200))
            info["line_at_speech"] = info["line"]

        async def person():
            queue = list(says)
            while queue and not info["over"]:
                await asyncio.sleep(0.1)
                now, line = time.monotonic(), queue[0]
                if info["quiet_at"] and now - info["quiet_at"] > 12:
                    info["quiet_at"] = None; waits.append(12.0); out.append(f"{clock()} !! no reply")
                if mic or info["line"] == 0 or info["quiet_at"]:
                    continue
                if line.startswith(("@move:", "@later:")):
                    ready = info["coaching"] and info.get("count", 0) >= (3 if line.startswith("@move:") else 5) and now > info["play_until"]
                elif line.startswith("@over:"):
                    ready = info["play_until"] - now > 1.5
                else:
                    ready = info["last_audio"] and not info["coaching"] and now > info["play_until"] + 0.7 and now - info["last_audio"] > 0.7
                if ready:
                    speak(queue.pop(0))
            await asyncio.sleep(0.5)
            while info["quiet_at"] or mic or time.monotonic() < info["play_until"] + 0.5 or (info["coaching"] and name in ENDS_ITSELF):
                await asyncio.sleep(0.2)
            if name not in ENDS_ITSELF:
                await asyncio.sleep(3 if not info["coaching"] else 6)
                await ws.send('{"type":"end"}')

        tasks = [asyncio.create_task(microphone()), asyncio.create_task(person())]
        async with asyncio.timeout(330):
            async for raw in ws:
                now = time.monotonic()
                if isinstance(raw, bytes):
                    number = struct.unpack("<I", raw[:4])[0]
                    if number < info["line"]:
                        continue
                    if info["quiet_at"] and number != info.get("line_at_speech"):
                        waits.append(now - info["quiet_at"])
                        info["quiet_at"] = None
                    info["play_until"] = max(now, info["play_until"]) + (len(raw) - 4) / 48000
                    info["last_audio"] = now
                    continue
                e = json.loads(raw)
                kind = e["type"]
                if kind == "line":
                    info["line"] = e["id"]; out.append(f"{clock()} Asha: {e['text']}")
                elif kind == "clear":
                    info.update(line=e["id"], play_until=0, coaching=False); out.append(f"{clock()} -- Asha stops talking")
                elif kind == "heard":
                    out.append(f"{clock()} Caller: {e['text']}")
                elif kind == "exercise":
                    out.append(f"{clock()} -- exercise {e['id']} from {e['done']} of {e['of']}")
                    info["coaching"] = True
                elif kind == "beat":
                    info["count"] = e["n"]
                    if e["phase"] == "rep": info.setdefault("beats", []).append(now)
                    out.append(f"{clock()}      {e['phase']} {e['n']}/{e['of']}")
                elif kind == "paused":
                    info["coaching"] = False; out.append(f"{clock()} -- on hold at {e['done']} of {e['of']}")
                elif kind == "exercise_done":
                    info["coaching"] = False; out.append(f"{clock()} -- exercise over{' (partly)' if e['partly'] else ''}")
                elif kind == "play_reason":
                    out.append(f"{clock()} -- plays the caller's own recording"); await asyncio.sleep(3); await ws.send('{"type":"reason_done"}')
                elif kind in ("feeling", "help", "unavailable"):
                    out.append(f"{clock()} -- {kind} {({k: v for k, v in e.items() if k != 'type'})}")
                elif kind == "ended":
                    out.append(f"{clock()} -- ended {({k: v for k, v in e.items() if k != 'type'})}"); break
        info["over"] = True
        for t in tasks: t.cancel()
    beats = info.get("beats", [])
    gaps = [b - a for a, b in zip(beats, beats[1:]) if b - a < 6]
    if gaps:
        out.append(f"beat gaps {min(gaps):.2f}-{max(gaps):.2f}s")
    out.append("reply times " + " ".join(f"{w:.2f}" for w in waits))
    return waits, "\n".join(out)


async def main(names):
    async def safe(i, n):
        await asyncio.sleep(i * 0.7)
        try:
            return await scenario(n)
        except Exception as exc:
            return [], f"=== {n} FAILED {exc!r}"
    results = []
    for done in asyncio.as_completed([safe(i, n) for i, n in enumerate(names)]):      # each call is shown as soon as it ends
        results.append(await done)
        print(results[-1][1], end="\n\n", flush=True)
    waits = sorted(w for ws, _ in results for w in ws)
    if waits:
        print(f"{len(waits)} replies: median {waits[len(waits)//2]:.2f}s, 90% under {waits[int(len(waits)*.9)]:.2f}s, worst {waits[-1]:.2f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:] or list(SCENARIOS)))
