# Paanch Minute (पाँच मिनट)

**When a tobacco craving hits, call Asha, or have her ring your phone. She finds out where you are, gets you through a short exercise that suits the place, live on the call, and remembers you the next time.**

**Try it now: https://paanch-minute-822987556610.asia-south1.run.app** (no sign-up; if you can't speak, you can type)

Built for the Sarvam Year-End Hackathon, "Hit the Gym" track. [![tests](https://github.com/Vidhaankhare16/paanch-minute/actions/workflows/tests.yml/badge.svg)](https://github.com/Vidhaankhare16/paanch-minute/actions/workflows/tests.yml)

## In two minutes

| Question | Answer | Where to check |
|---|---|---|
| **Does it work?** | It is live. Tap Call Asha, choose your phone or the browser, say "I'm at home and I want a cigarette", and you are doing squats within a minute. No microphone? Every question has answers you can tap. | [Live site](https://paanch-minute-822987556610.asia-south1.run.app), [`tests/`](tests) |
| **How deep does it use Sarvam?** | Saaras listens in real time, Sarvam 105B understands and replies, Bulbul speaks and counts, Translate writes the captions, Voice Agents rings a phone. The product cannot exist without them. | [Table below](#sarvam-at-the-centre) |
| **Is it useful?** | In India's last national survey, 38.5% of smokers had tried to quit in the past 12 months ([GATS 2, 2016-17](https://cdn.who.int/media/docs/default-source/searo/india/health-topic-pdf/tobacco/gats-india-2016-17-factsheet.pdf)). Asha is for the few minutes when a craving hits and nobody is there. | [The evidence](#why-these-exercises) |
| **What is new here?** | A coach you can talk to in the middle of a set. Ask a question and she stops, answers and picks up at the same count. Say "slower" and the beat changes. | [`app/session.py`](app/session.py) |
| **Is it finished?** | Eight languages, memory you can see and delete, safety rules in plain code, tests on every push. | [Safety](#safety), [`tests/test_brain.py`](tests/test_brain.py) |

```mermaid
flowchart LR
  you([You speak or tap]) --> saaras[Saaras v4<br/>hears you live]
  saaras --> read[Sarvam 105B<br/>fills in a small form]
  read --> rules{{Plain Python<br/>picks the next step}}
  rules -->|words to say| write[Sarvam 105B<br/>phrases that one step]
  rules -->|exercise| beat[Server clock<br/>keeps the count]
  write --> bulbul[Bulbul v4]
  beat --> bulbul
  bulbul --> ear([You hear Asha and move])
```

![Home page, the introduction, a call that opens with something Asha remembers, chair squats, an exercise on hold, slow breathing, and the summary after a call](docs/screens.png)

India has about 267 million tobacco users. A craving usually fades within minutes, but it arrives when you are alone, stressed, or standing outside the shop with friends. Most quitting apps give you a tracker to fill in. Asha is a voice: one tap, she picks up, and you move through it together. A 13-second introduction on the first visit shows how.

## What a call is like

> **You:** I just had lunch and I really want a cigarette, it's quite strong.
> **Asha:** That post-lunch urge can feel really intense. Where are you right now?
> **You:** I'm at home.
> **Asha:** A short burst of movement tends to take the edge off a craving. Want to try eight slow squats with a chair behind you, with me?
>
> *Three squats in:*
> **You:** How low should I go?
> **Asha** *(the exercise pauses)*: Go only as low as feels comfortable. Shall we carry on from there?
> *She picks up at the fourth squat.*

That is from a real test call on the live site, slightly shortened.

- **She never asks for a score.** You say how it feels, in your own words.
- **She offers, with the reason, and you choose.** Say no, and she suggests something else or simply talks.
- **Speak in the middle of an exercise and she stops**, answers you, and continues from the same count. Panting or counting along does not interrupt it.
- **She keeps to your pace.** "Slower", "faster" or "this is too hard" changes the beat for the voice, the figure and the count together.
- **She builds you up.** If the craving eases after a full set, she may offer one more round. Finish eight squats today and she suggests ten next time, up to twelve. If a set felt hard, she brings it down.
- **She plays your own voice back to you.** On a good day, you or your child record why you are quitting. When the craving loosens, you hear it.
- **You leave with one small plan** for the next time that trigger comes.
- **She remembers.** "Hi Meera, it's Asha. All the best for your exam on Friday. How are you doing today?" Your reason, what helped, your plan and your health answer carry over between calls, in the browser and on the phone, so she never starts from scratch. You can see every note and remove it.
- **Ask for a joke or a story and you get one.** Then she asks whether you feel like moving.

## Why these exercises

Each exercise has its reason on screen, with a link to the study behind it.

| What you do | Why it is here |
|---|---|
| Chair squats, wall push-ups, brisk march, brisk walk | Short bouts of activity reduced cravings while people moved and for a while after ([review, 2013](https://pubmed.ncbi.nlm.nih.gov/22861822/); [19 trials pooled, 2014](https://researchportal.plymouth.ac.uk/en/publications/the-acute-effects-of-physical-activity-on-cigarette-cravings-expl-2/)) |
| Palm press, seated leg hold | Five minutes of tensing muscles in a chair eased the desire to smoke ([60 smokers, 2006](https://www.stir.ac.uk/research/hub/publication/498611)). Nobody at the next desk notices. A smaller pilot found no clear difference |
| Slow breathing | Yogic breathing reduced cravings right after the exercise, though not a day later ([96 smokers, 2013](https://link.springer.com/doi/10.1007/s00213-012-2876-9)) |
| Riding the wave | Watching an urge without fighting it did not make it weaker, but students smoked less over the next week ([2009](https://pubmed.ncbi.nlm.nih.gov/20025372/)) |
| Picturing a place | Loading the mind's eye weakens a craving. The study used three minutes of Tetris ([31 people, 2015](https://researchportal.plymouth.ac.uk/en/publications/playing-tetris-decreases-drug-and-other-cravings-in-real-world-se-2/)); we use a remembered place |
| "Next time, I will..." | If-then plans helped more people quit in a review of trials ([2019](https://pubmed.ncbi.nlm.nih.gov/31414843/)) |

Asha's manner follows motivational interviewing, the way many tobacco counsellors work: listen first, ask before suggesting, and leave the decision with the person.

**What we do not claim.** These studies are mostly small and mostly about the craving in front of you. A [2023 meta-analysis](https://pmc.ncbi.nlm.nih.gov/articles/PMC10442508/) found that exercise did not significantly improve long-term quit rates. Asha helps with this craving. She is not treatment.

## Code runs the call, the model does the talking

| Step | Who | What |
|---|---|---|
| Understand | Sarvam 105B Conversations with a JSON schema | Reads the caller's words into a small form: how the craving feels, place, health, distress and so on |
| Decide | Plain Python, [`app/brain.py`](app/brain.py) | Picks the next step. It cannot be talked out of the safety rules |
| Speak | Sarvam 105B Conversations, then Bulbul | Phrases that one step warmly, in the caller's language |

**Memory without a database.** After a call, the model turns the transcript into at most ten short notes ([`app/memory.py`](app/memory.py)). They go back to the caller's browser and return with the next call. After a phone call, the app collects the transcript from Sarvam's analytics API and updates the same notes. Dark moments are never written down, and health goes into its own field, which the exercise rules read.

**The beat is real.** Repetitions are timed by the server, not by a language model guessing at pauses, and the figure on screen moves with the count. "Slower" stretches that clock, so the voice, the figure and the metronome change together.

**A tap needs no model.** Each answer you can tap maps straight to the form the rules read ([`CHOICES`](app/brain.py)), so a whole call works in a noisy street or without a microphone.

**It is quick.** In eight test calls to the live site, the median time from the end of the caller's voice to the first sound of Asha's was about **1.35 seconds** (40 replies, slowest 2.4).

## Sarvam at the centre

| Product | What it does here | Code |
|---|---|---|
| **Saaras v4**, realtime | Hears the caller live, detects when they start and stop, and allows interruptions | [`Ears` in `app/sarvam.py`](app/sarvam.py) |
| **Saaras v4**, REST | Turns the "why I am quitting" recording into words Asha can remember | [`/api/transcribe`](app/main.py) |
| **Sarvam 105B Conversations** | Understands each turn, and phrases each reply | [`app/brain.py`](app/brain.py) |
| **Bulbul v4 Flash**, streaming | Asha's voice in eight languages, plus the counting and breathing cues | [`Voice` in `app/sarvam.py`](app/sarvam.py) |
| **Voice Agents** (Indus), Instant Outbound | Rings the caller's phone. Asha opens with a greeting written for that person, and the result comes back into the app | [`app/phone.py`](app/phone.py), [`agent/`](agent) |
| **Sarvam Translate** | Live English captions, so family (or a judge) can follow a Tamil call | [`_translate` in `app/session.py`](app/session.py) |


**Languages:** English (default), Hindi, Bengali, Marathi, Telugu, Tamil, Gujarati, Kannada. The page itself is in English and Hindi.

## Safety

- Exercise starts only after a clear "nothing is wrong" to the health question, in this call, an earlier one or the form. A dodge, a joke or "can I have a chai?" does not count. When she relies on an earlier answer, she says to stop if anything hurts.
- Any heart or blood pressure problem, surgery, pregnancy or pain means no exercise for the rest of the call, only breathing and talking.
- Chest pain, an accident or an injury stops everything. Asha says a fixed line, the screen shows a 112 button, and exercise never resumes in that call.
- How to get into position with a chair or a wall is fixed wording in every language, because a mistranslated "behind" is dangerous.
- If someone sounds hopeless, the exercise is dropped and Asha listens. If they mention not wanting to live, she gives Tele-MANAS (14416) and does not hang up on silence.
- No advice on medicine or nicotine doses; she points to a doctor or the National Tobacco Quitline (1800 11 2356).
- The app shows no cigarettes, smoke or flames, because seeing them can start a craving.

These rules live in code and have tests that run without any API: [`tests/test_brain.py`](tests/test_brain.py).

## Privacy

There are no accounts and no database. Your settings, recording, call summaries and what Asha remembers stay in your browser, and "Delete everything" clears them. During a call, audio goes through this server to Sarvam and is not saved here. After it, the transcript is sent once more to be turned into notes. A recording is sent once to be turned into words. If you ask for a call on your phone, Sarvam also gets your number and those notes, and keeps its own record of that call.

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

Open http://localhost:8000 and tap **Call Asha**.

**Phone calls** are optional. Create an agent in Sarvam Voice Agents from [`agent/instructions.md`](agent/instructions.md) and [`agent/greeting.txt`](agent/greeting.txt), add the text variable `about_caller`, commit a version, and fill in the `VA_` settings in `.env`. Calls need an access code, so that strangers cannot dial people with your credits.

**Put it online.** The live site runs on Google Cloud Run in Mumbai, with the key in Secret Manager:

```bash
printf %s "$SARVAM_API_KEY" | gcloud secrets create sarvam-key --data-file=-
gcloud run deploy paanch-minute --source . --region asia-south1 --allow-unauthenticated \
  --timeout 3600 --max-instances 1 --set-secrets SARVAM_API_KEY=sarvam-key:latest
```

The service account that runs it needs the Secret Manager Secret Accessor role on that secret. Keep it at one instance, because the daily usage limit is counted in memory. Any host with Docker and WebSockets also works; [`render.yaml`](render.yaml) is there for Render.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest                    # rules, voice recovery and phone limits, no API needed
python -m tests.live_understand     # 73 sample caller lines through the model
python -m tests.live_call           # whole calls: a synthetic caller speaks, interrupts, panics (server must be running)
```

`live_call` is how we tuned the app: Bulbul plays the caller, the audio goes in at microphone speed, and the script prints the transcript, the beat and each reply time. Set `CALL_HOST` to test a deployed copy.

## Known limits

- It has been tested with synthetic callers and one real phone call, not yet with a group of people who are quitting.
- The fixed lines in languages other than Hindi and English still need a native speaker's review. We checked the exercise instructions by translating them back.
- Changing the pace, one more round, and building up from call to call work in the browser call. The phone agent coaches the same exercises without them.
- Use a phone or laptop with echo cancellation, or earphones, so Asha does not hear herself.

MIT licence. The turn-taking ideas (ignoring "hmm", never cutting a caller short) come from lessons learned on our earlier project, Kisan Setu; the code here is new.
