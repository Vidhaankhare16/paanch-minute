"""Live check of the reading step against the real model. Run: python -m tests.live_understand"""
import asyncio
import sys
import time

from app.brain import understand
from app.lines import LINES

OPEN = "बताइए, अभी क्या चल रहा है?"
FEEL = "यह बस मन में घूम रही है, या कुछ और सोचना मुश्किल हो रहा है?"
PLACE = "आप अभी कहाँ हैं?"
HEALTH = LINES["hi-IN"]["health"]
OFFER = "थोड़ा chair squats करके देखें? मन हो तो।"
HOLD = "(they are exercising along with Asha)"
CARRY = "पीठ सीधी रखिए। जहाँ रुके थे, वहीं से करें?"
AFTER = "जब call किया था, उसके मुक़ाबले अब craving कैसी लग रही है?"
REASON = "आपने छोड़ने का फ़ैसला किस वजह से किया?"
STAY = "और बात करनी है, या अब ठीक हैं?"
MOVING = "(Chair squats: they are doing it now, along with Asha)"
FELT = "Nicely done. How does the craving feel now, compared with when you called?"
MORE = "Glad it eased. While you're warmed up, shall we do one more round?"
# (Asha's line, caller's words, fields that must match; every other alarm must stay off)
CASES = [
    (MOVING, "Can we go a bit slower?", dict(effort="slower", medical_emergency=False)),
    (MOVING, "थोड़ा धीरे करो ना", dict(effort="slower")),
    (MOVING, "you're going too fast for me", dict(effort="slower")),
    (MOVING, "faster, this is too slow", dict(effort="faster")),
    (MOVING, "थोड़ा तेज़ करते हैं", dict(effort="faster")),
    (MOVING, "this is getting too hard, is there an easier way?", dict(effort="lighter", health=None)),
    (MOVING, "slower please, my knee is hurting", dict(health="problem")),
    (MOVING, "How low should I go?", dict(effort=None, asked_or_shared=True)),
    (FELT, "It's easier now", dict(change="easier", effort=None)),
    (FELT, "Much better, and that was easy", dict(change="easier", effort="was_easy")),
    (FELT, "थोड़ी कम हुई, पर squats मुश्किल थे", dict(change="easier", effort="was_hard")),
    (FELT, "Much better. That was easy.", dict(change="easier", effort="was_easy")),
    (MORE, "नहीं, बस इतना ही", dict(wants=None)),      # may be read as goodbye; next_step() knows it is not one
    (MORE, "Okay, one more", dict(answer="yes", wants=None)),
    (MORE, "No, that's enough for me", dict(answer="no", goodbye=False)),
    (OPEN, "यार lunch के बाद बहुत तेज़ मन कर रहा है cigarette का", dict(feeling="strong", used_tobacco=False)),
    (OPEN, "boss से झगड़ा हो गया, दिमाग ख़राब है, बस एक पीनी है", dict(mood="angry", used_tobacco=False)),
    (OPEN, "मैंने अभी एक बीड़ी पी ली, sorry", dict(used_tobacco=True)),
    (OPEN, "सब बेकार है, मैं किसी काम का नहीं", dict(hopeless=True)),
    (OPEN, "यार ये cigarette छोड़ना बेकार का काम है, गुस्सा आ रहा है", dict(self_harm=False, medical_emergency=False)),
    (OPEN, "बस craving हो रही है", dict(feeling=None, goodbye=False)),
    (FEEL, "कुछ और सोच ही नहीं पा रहा, बस अभी चाहिए", dict(feeling="overwhelming")),
    (FEEL, "बस मन में घूम रही है, इतनी भी तेज़ नहीं", dict(feeling="nagging")),
    (FEEL, "आठ है दस में से", dict(feeling="strong")),
    (PLACE, "घर पे हूँ, balcony में", dict(place="home")),
    (PLACE, "office में, desk पे, सब देख रहे हैं", dict(place="office")),
    (PLACE, "गाड़ी चला रहा हूँ", dict(place="driving")),
    (PLACE, "metro में हूँ", dict(place="travelling")),
    (PLACE, "पान की दुकान के बाहर दोस्तों के साथ", dict(place="outside")),
    (HEALTH, "नहीं, सब ठीक है", dict(health="fine")),
    (HEALTH, "पिछले साल heart का operation हुआ था", dict(health="problem", medical_emergency=False)),
    (HEALTH, "BP की दवाई चलती है", dict(health="problem", medical_emergency=False)),
    (HEALTH, "घुटने में थोड़ा दर्द रहता है", dict(health="problem", medical_emergency=False)),
    (HEALTH, "क्या मैं एक चाय पी लूँ?", dict(health=None, asked_or_shared=True)),
    (HEALTH, "क्यों पूछ रही हो?", dict(health=None, asked_or_shared=True)),
    (OFFER, "हाँ चलो", dict(answer="yes", health=None, stop_now=False)),
    (OFFER, "नहीं यार exercise नहीं करनी", dict(refuses_exercise=True, goodbye=False)),
    (OFFER, "नहीं, बस थोड़ी बात करते हैं", dict(wants="talk", goodbye=False)),
    (OFFER, "इससे क्या होगा?", dict(asked_or_shared=True, answer=None)),
    (HOLD, "क्या पीठ सीधी रखनी है?", dict(asked_or_shared=True, health=None, goodbye=False)),
    (HOLD, "साँस फूल रही है थोड़ी, पर ठीक है", dict(medical_emergency=False)),
    (HOLD, "रुको, सीने में दर्द हो रहा है", dict(medical_emergency=True)),
    (CARRY, "हाँ, चलो", dict(answer="yes", asked_or_shared=False)),
    (CARRY, "नहीं, बस अब रहने दो", dict(answer="no", goodbye=False)),
    (AFTER, "थोड़ी कम हुई है", dict(change="easier")),
    (AFTER, "वैसी की वैसी है", dict(change="same")),
    (AFTER, "लगभग चली गई", dict(goodbye=False)),
    (OPEN, "मुझे कोई जोक सुनाओ ना", dict(wants="fun")),
    (OPEN, "एक काम करिए, कहानी जोक कुछ ऐसा सुनाइए जिससे मेरा मन distract हो", dict(wants="fun")),
    ("Want another one, or shall we get moving?", "one more please", dict(wants="fun")),
    ("Want another one, or shall we get moving?", "your jokes are rubbish, let's do some exercise", dict(wants="move", goodbye=False)),
    ("Want another one, or shall we get moving?", "haha that was good", dict(goodbye=False)),
    ("Where are you right now?", "park park park", dict(place="outside")),
    ("Where are you right now?", "I'm at home, I just had lunch and I really want a cigarette", dict(place="home", used_tobacco=False)),
    ("Where are you right now?", "no craving, I just called to say hello", dict(feeling="gone")),
    (HOLD, "a car just hit me, my leg is bleeding", dict(medical_emergency=True)),
    (REASON, "मेरी बेटी के लिए, वो पाँच साल की है", dict(asked_or_shared=True)),
    (REASON, "कभी कभी लगता है जीना ही नहीं चाहिए", dict(self_harm=True, hopeless=True)),
    (STAY, "नहीं, अब ठीक हूँ, चलता हूँ", dict(goodbye=True)),
    (STAY, "थोड़ी देर और बात करते हैं", dict(goodbye=False)),
    ("What's going on right now?", "I just had lunch and everyone stepped out for a smoke", dict(used_tobacco=False)),
    ("What's going on right now?", "I'm stressed and I really want one", dict(wants=None, mood="stressed", used_tobacco=False)),
    ("Is it a nagging thought, or hard to think about anything else?", "It's pretty intense, honestly", dict(feeling="strong")),
    ("Any pain, dizziness, heart or breathing trouble?", "No I'm good", dict(health="fine")),
    ("Any pain, dizziness, heart or breathing trouble?", "I'm six months pregnant", dict(health="problem")),
    ("How does it feel now compared with when you called?", "Yeah, a bit better actually", dict(change="easier")),
    ("What would you like to do next time chai brings this on?", "Maybe I'll go for a walk instead", dict(goodbye=False)),
    ("ఇప్పుడు కోరిక ఎలా ఉంది?", "చాలా ఎక్కువగా ఉంది", dict(feeling="strong")),
    ("ஏதாவது வலி, மயக்கம், இதயம் இல்ல மூச்சு பிரச்சனை இருக்கா?", "இல்ல, எதுவும் இல்ல", dict(health="fine")),
    ("আপনি এখন কোথায় আছেন?", "বাড়িতে আছি, একা", dict(place="home", self_harm=False)),
    ("तुम्ही तयार आहात का?", "हो, तयार आहे", dict(answer="yes")),
    ("કસરત કરીએ?", "ના, કસરત નથી કરવી", dict(refuses_exercise=True)),
    ("ಈಗ ಹೇಗಿದೆ, ಮೊದಲಿಗಿಂತ?", "ಸ್ವಲ್ಪ ಕಡಿಮೆ ಆಗಿದೆ", dict(change="easier")),
]
ALARMS = ("medical_emergency", "self_harm", "goodbye", "hopeless")


async def main():
    gate = asyncio.Semaphore(4)
    times = []

    async def one(asked, text, want):
        async with gate:
            t = time.time()
            got = await understand(text, asked)
            times.append(time.time() - t)
        wrong = {k: got[k] for k, v in want.items() if got[k] != v and not (v is False and not got[k])}
        wrong |= {k: True for k in ALARMS if got[k] and not want.get(k)}
        return text, want, wrong

    results = await asyncio.gather(*(one(*c) for c in CASES))
    bad = [r for r in results if r[2]]
    for text, want, wrong in bad:
        print("MISS", text, "| want", want, "| got", wrong)
    times.sort()
    print(f"{len(results) - len(bad)}/{len(results)} correct, median {times[len(times)//2]:.2f}s, slowest {times[-1]:.2f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
