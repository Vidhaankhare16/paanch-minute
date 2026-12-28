# Paanch Minute (पाँच मिनट)

**When a tobacco craving hits, call Asha. She gets you moving, counts every rep with you, and stays on the line until it passes, in your language.**

Built for the Sarvam Year-End Hackathon, "Hit the Gym" track.

![The five screens of a call: home, talking, squats, breathing, and the call slip](docs/screens.png)

India has about 267 million tobacco users. A craving is short, often only minutes, but it arrives when you are alone, busy, or standing outside the shop with friends. Apps ask you to open a tracker. Asha is a phone call: one tap, she picks up, and the workout is the distraction.

## What a call is like

1. **"How strong is it, one to ten?"** Then where you are, and a quick health check.
2. **A move that fits the place.** Squats at home, a palm press at your office desk that nobody notices, calf raises outside. Asha counts eight reps with you on a steady beat, and a figure on screen moves with the count.
3. **Slow breathing** together.
4. **Your own voice.** On a good day you record why you are quitting, or your child does. In the middle of the craving, Asha plays it back to you.
5. **"And now?"** You get a printed call slip: craving 8 → 3, 8 reps, tobacco: none. If it is still high, she offers to stay.

You can interrupt her, change the subject, refuse to exercise, or just talk.

## Why it is more than a prompt around a voice bot

**Code runs the call; the model does the talking.** Every turn goes through three steps:

| Step | Who | What |
|---|---|---|
| Understand | Sarvam 105B Conversations with a JSON schema | Reads the caller's words into a small form: score, place, health, distress and so on (about 0.25 s) |
| Decide | Plain Python, [`app/brain.py`](app/brain.py) | Picks the next step. It cannot be talked out of the safety rules |
| Speak | Sarvam 105B Conversations, then Bulbul | Phrases that one step warmly, in the caller's language |

**The beat is real.** Reps are timed by the server, not by a language model guessing at pauses. In our test calls the gap between counts stayed within 0.03 s of its target. Panting or counting along does not stop the exercise. "Ruko" or "dard" does.

**It is quick.** Across our simulated voice calls, the median time from the end of the caller's voice to the first sound of Asha's was about **1.3 seconds**.

## Sarvam at the centre

| Product | What it does here | Code |
|---|---|---|
| **Saaras v4**, realtime | Hears the caller live, detects when they start and stop, and allows interruptions | [`Ears` in `app/sarvam.py`](app/sarvam.py) |
| **Saaras v4**, REST | Turns the "why I am quitting" recording into words Asha can remember | [`/api/transcribe`](app/main.py) |
| **Sarvam 105B Conversations** | Understands each turn, and phrases each reply | [`app/brain.py`](app/brain.py) |
| **Bulbul v4 Flash**, streaming | Asha's voice in eight languages, plus the counting and breathing cues | [`Voice` in `app/sarvam.py`](app/sarvam.py) |
| **Sarvam Translate** | Live English captions, so family (or a judge) can follow a Tamil call | [`_translate` in `app/session.py`](app/session.py) |
| **Voice Agents**, Instant Outbound | "Ring my phone": the same companion over an ordinary phone call | [`app/phone.py`](app/phone.py), [`agent/`](agent) |

**Languages:** Hindi, English, Bengali, Marathi, Telugu, Tamil, Gujarati, Kannada.

## Safety

- Exercise starts only after a clear "nothing is wrong" to the health question. A dodge, a joke or "can I have a chai?" does not count.
- Any heart problem, surgery, pregnancy or pain means no exercise for the rest of the call, only breathing and talking.
- Chest pain stops everything. Asha says a fixed line, the screen shows a 112 button, and exercise never resumes in that call.
- If someone sounds hopeless, the workout is dropped and Asha listens. If they mention not wanting to live, she gives Tele-MANAS (14416) and does not hang up on silence.
- No advice on medicine or nicotine doses; she points to a doctor or the National Tobacco Quitline (1800 11 2356).
- The app shows no cigarettes, smoke or flames, because seeing them can start a craving.

These rules live in code and have tests that run without any API: [`tests/test_brain.py`](tests/test_brain.py).

**What we do not claim.** Research finds that a short bout of exercise eases a craving in the moment ([2007 review](https://pubmed.ncbi.nlm.nih.gov/17286639/)), but a [2023 meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC10442508/) found no significant improvement in long-term quit rates. Asha helps with this craving. She is not treatment.

## Privacy

There are no accounts and no database. Your settings, recording and call slips stay in your browser, and "Delete everything" clears them. During a call, audio goes through this server to Sarvam and is not saved here. A recording is sent once to be turned into words.

## Run it

You need Python 3.11 or newer and a [Sarvam API key](https://dashboard.sarvam.ai).

```bash
git clone https://github.com/Vidhaankhare16/paanch-minute
cd paanch-minute
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\Scripts\pip
cp .env.example .env                             # then add SARVAM_API_KEY
.venv/bin/python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000 and tap the red button. No microphone? Use "Type" during the call.

To put it online, any host that runs Docker and WebSockets works. For Render: [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Vidhaankhare16/paanch-minute)

"Ring my phone" is optional and stays hidden until the Voice Agents settings in `.env.example` are filled in. It needs an access code and accepts only Indian mobile numbers, with a daily limit for each one, so it cannot be used to pester people.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest                    # rules and phone limits, no API needed
python -m tests.live_understand     # 39 real caller lines through the model
python -m tests.live_call           # whole calls: a synthetic caller speaks, interrupts, panics (server must be running)
```

`live_call` is how we tuned the app: Bulbul plays the caller, the audio goes in at microphone speed, and the script prints the transcript, the beat and each reply time.

## Known limits

- It has been tested with synthetic callers, not yet with a group of people who are quitting.
- "Ring my phone" is written and unit-tested, but has not placed a real call yet.
- The fixed lines in languages other than Hindi and English still need a native speaker's review.
- Use a phone or laptop with echo cancellation, or earphones, so Asha does not hear herself.

MIT licence. The turn-taking ideas (ignoring "hmm", never cutting a caller short) come from lessons learned on our earlier project, Kisan Setu; the code here is new.
