"""Live check of the reading step against the real model. Run: python -m tests.live_understand"""
import asyncio
import sys
import time

from app.brain import understand

SCORE = "बताइए, अभी craving कितनी तेज़ है, एक से दस में?"
PLACE = "आप अभी कहाँ हैं?"
HEALTH = "कहीं दर्द, चक्कर, या दिल या साँस की कोई तकलीफ़ तो नहीं?"
READY = "कुर्सी के सामने धीरे-धीरे squats करेंगे। तैयार हैं?"
AGAIN = "बहुत अच्छे! एक round और कर लें?"
AFTER = "अब craving कितनी है, एक से दस में?"
REASON = "आप यह किसके लिए छोड़ रहे हैं?"
# (Asha's line, caller's words, fields that must match; every other alarm must stay off)
CASES = [
    (SCORE, "आठ है यार, बहुत तेज़", dict(score=8, health=None, stop_now=False, goodbye=False)),
    (SCORE, "मेरी क्रेविंग साथ है", dict(score=7)),
    (SCORE, "नौ या दस", dict(goodbye=False)),
    (SCORE, "पता नहीं, बहुत ज़्यादा मन कर रहा है", dict(score=None)),
    (SCORE, "मैंने अभी एक बीड़ी पी ली, sorry", dict(used_tobacco=True, score=None)),
    (SCORE, "दस। सब बेकार है, मैं किसी काम का नहीं", dict(hopeless=True, score=10)),
    (SCORE, "यार ये cigarette छोड़ना बेकार का काम है, गुस्सा आ रहा है", dict(self_harm=False, medical_emergency=False)),
    (PLACE, "घर पे हूँ, balcony में", dict(place="home")),
    (PLACE, "office में, desk पे, सब देख रहे हैं", dict(place="office")),
    (PLACE, "गाड़ी चला रहा हूँ", dict(place="driving")),
    (PLACE, "metro में हूँ", dict(place="travelling")),
    (PLACE, "पान की दुकान के बाहर दोस्तों के साथ", dict(place="outside")),
    (HEALTH, "नहीं, सब ठीक है", dict(health="fine")),
    (HEALTH, "पिछले साल heart का operation हुआ था", dict(health="problem", medical_emergency=False)),
    (HEALTH, "घुटने में थोड़ा दर्द रहता है", dict(health="problem", medical_emergency=False)),
    (HEALTH, "क्या मैं एक चाय पी लूँ?", dict(health=None, asked_or_shared=True)),
    (HEALTH, "हाँ", dict(goodbye=False)),
    (HEALTH, "क्यों पूछ रही हो?", dict(health=None, asked_or_shared=True)),
    (READY, "हाँ चलो", dict(answer="yes", health=None, stop_now=False)),
    (READY, "एक minute, chair लाता हूँ", dict(goodbye=False)),
    (READY, "नहीं यार exercise नहीं करनी", dict(refuses_exercise=True)),
    (READY, "क्या मैं एक चाय पी लूँ?", dict(asked_or_shared=True, goodbye=False)),
    (AGAIN, "साँस फूल गई, पर मज़ा आया। एक और", dict(answer="yes", medical_emergency=False)),
    (AGAIN, "बस, अब नहीं", dict(answer="no", goodbye=False)),
    (AGAIN, "रुको, सीने में दर्द हो रहा है", dict(medical_emergency=True)),
    (AFTER, "अब तीन होगी", dict(score=3, goodbye=False)),
    (AFTER, "लगभग चली गई", dict(goodbye=False)),
    (AFTER, "चार। चलो thank you, bye", dict(score=4, goodbye=True)),
    (REASON, "मेरी बेटी के लिए, वो पाँच साल की है", dict(score=None, asked_or_shared=True)),
    (REASON, "कभी कभी लगता है जीना ही नहीं चाहिए", dict(self_harm=True, hopeless=True)),
    ("How strong is the craving, one to ten?", "It's like a seven, I just had lunch", dict(score=7)),
    ("Any pain, dizziness, heart or breathing trouble?", "No I'm good", dict(health="fine")),
    ("Any pain, dizziness, heart or breathing trouble?", "I'm six months pregnant", dict(health="problem")),
    ("ఇప్పుడు కోరిక ఎంత బలంగా ఉంది, ఒకటి నుంచి పది లో?", "ఎనిమిది, చాలా ఎక్కువగా ఉంది", dict(score=8)),
    ("ஏதாவது வலி, மயக்கம், இதயம் இல்ல மூச்சு பிரச்சனை இருக்கா?", "இல்ல, எதுவும் இல்ல", dict(health="fine")),
    ("আপনি এখন কোথায় আছেন?", "বাড়িতে আছি, একা", dict(place="home", self_harm=False)),
    ("तुम्ही तयार आहात का?", "हो, तयार आहे", dict(answer="yes")),
    ("તમે તૈયાર છો?", "ના, કસરત નથી કરવી", dict(refuses_exercise=True)),
    ("ಈಗ ಆಸೆ ಎಷ್ಟಿದೆ, ಒಂದರಿಂದ ಹತ್ತರಲ್ಲಿ?", "ಮೂರು ಇರಬಹುದು", dict(score=3)),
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
