"""A whole call over the real WebSocket with a synthetic caller (Bulbul voices, real microphone framing).

Run the server, then: python -m tests.live_call [scenario ...]
Reply time is measured the way a caller feels it: from the end of their voice to the first sound of Asha's.
"""
import asyncio
import json
import struct
import sys
import time

import websockets

from app import sarvam
from app.lines import LANGUAGES

HOST = "127.0.0.1:8000"
VOICE = {"hi-IN": "rahul_hi_conversational", "en-IN": "dev_en_conversational", "ta-IN": "arun_ta_customer", "te-IN": "tarun_te_narration",
         "bn-IN": "arnab_bn_conversation", "mr-IN": "nilesh_mr_conversation", "gu-IN": "bhavik_gu_conversation", "kn-IN": "chetan_kn_conversation"}
# Caller lines, answered in order. "@move:text" is said during the exercise, "@over:text" while Asha is talking.
SCENARIOS = {
    "full": ("hi-IN", {"has_recording": True, "habit": "cigarettes", "reason": "मेरी बेटी"},
             ["आठ, बहुत तेज़ मन कर रहा है", "घर पर हूँ", "नहीं, सब ठीक है", "हाँ, तैयार हूँ", "बस, अब नहीं", "अब तीन है"]),
    "pain": ("hi-IN", {}, ["नौ", "घर पर हूँ", "नहीं, सब ठीक है", "हाँ, तैयार हूँ", "@move:रुको, सीने में दर्द हो रहा है", "हाँ, पत्नी पास में है"]),
    "barge": ("hi-IN", {}, ["@over:सुनो सुनो, मेरी craving सात है", "office में हूँ, सब देख रहे हैं", "क्या मैं एक चाय पी लूँ?", "नहीं, कोई तकलीफ़ नहीं है"]),
    "dark": ("hi-IN", {}, ["दस, सब बेकार है", "अकेला हूँ, कोई बात करने वाला नहीं", "कभी कभी लगता है जीना ही नहीं चाहिए", "हाँ, अभी सुरक्षित हूँ"]),
    "english": ("en-IN", {}, ["It's an eight right now", "I'm at home", "No, I'm fine", "Yes, I'm ready", "No, that's enough", "For my mother", "Maybe a three"]),
    "tamil": ("ta-IN", {}, ["எட்டு இருக்கும்", "வீட்டுல இருக்கேன்", "இல்ல, எந்த பிரச்சனையும் இல்ல", "ஆமா, ரெடி"]),
    "telugu": ("te-IN", {}, ["ఎనిమిది ఉంటుంది", "ఇంట్లో ఉన్నాను", "లేదు, ఏ సమస్యా లేదు", "అవును, సిద్ధంగా ఉన్నాను"]),
    "bengali": ("bn-IN", {}, ["আট হবে", "বাড়িতে আছি", "না, কোনো সমস্যা নেই", "হ্যাঁ, আমি তৈরি"]),
    "marathi": ("mr-IN", {}, ["आठ असेल", "घरी आहे", "नाही, काही त्रास नाही", "हो, तयार आहे"]),
    "gujarati": ("gu-IN", {}, ["આઠ હશે", "ઘરે છું", "ના, કોઈ તકલીફ નથી", "હા, તૈયાર છું"]),
    "kannada": ("kn-IN", {}, ["ಎಂಟು ಇರಬಹುದು", "ಮನೆಯಲ್ಲಿ ಇದ್ದೇನೆ", "ಇಲ್ಲ, ಏನೂ ತೊಂದರೆ ಇಲ್ಲ", "ಹೌದು, ರೆಡಿ ಇದ್ದೇನೆ"]),
}


async def caller_audio(lang: str, text: str) -> bytes:
    voice = sarvam.Voice(lang, VOICE[lang])
    voice.config["speech_sample_rate"] = "16000"
    pcm = b"".join([c async for c in voice.speak(text)])
    await voice.close()
    samples = memoryview(pcm).cast("h")
    last = max(i for i in range(0, len(samples), 40) if abs(samples[i]) > 400)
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
    async with websockets.connect(f"ws://{HOST}/ws/call", origin=f"http://{HOST}", max_size=None) as ws:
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
                if line.startswith("@move:"):
                    ready = info["coaching"] and info.get("count", 0) >= 3
                elif line.startswith("@over:"):
                    ready = info["play_until"] - now > 1.5
                else:
                    ready = not info["coaching"] and now > info["play_until"] + 0.7 and now - info["last_audio"] > 0.7
                if ready:
                    speak(queue.pop(0))
            await asyncio.sleep(0.5)
            while info["quiet_at"] or mic or time.monotonic() < info["play_until"] + 0.5 or (info["coaching"] and name in ("full", "english")):
                await asyncio.sleep(0.2)
            if name not in ("full", "english"):
                await asyncio.sleep(3 if not info["coaching"] else 6)
                await ws.send('{"type":"end"}')

        tasks = [asyncio.create_task(microphone()), asyncio.create_task(person())]
        async with asyncio.timeout(230):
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
                elif kind in ("move", "breathe"):
                    if kind == "move" or (e["n"] == 1 and e["phase"] == "in"): out.append(f"{clock()} -- {kind} {e.get('name', '')}")
                    info["coaching"] = True
                elif kind == "count":
                    info["count"] = e["n"]; info.setdefault("beats", []).append(now)
                elif kind in ("move_done", "breathe_done"):
                    info["coaching"] = False
                elif kind == "play_reason":
                    out.append(f"{clock()} -- plays the caller's own recording"); await asyncio.sleep(3); await ws.send('{"type":"reason_done"}')
                elif kind in ("score", "help", "unavailable"):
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
    results = await asyncio.gather(*(safe(i, n) for i, n in enumerate(names)))
    for _, text in results:
        print(text, end="\n\n")
    waits = sorted(w for ws, _ in results for w in ws)
    if waits:
        print(f"{len(waits)} replies: median {waits[len(waits)//2]:.2f}s, 90% under {waits[int(len(waits)*.9)]:.2f}s, worst {waits[-1]:.2f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:] or list(SCENARIOS)))
