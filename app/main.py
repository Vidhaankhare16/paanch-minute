import json
import logging
import re
import unicodedata
import time
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketState

from . import memory, phone, sarvam
from .brain import MOST_REPS
from .config import MAX_DAILY_CALL_MINUTES, PHONE_READY, ROOT, SARVAM_API_KEY
from .lines import ACTIVITIES, DEFAULT_LANGUAGE, LANGUAGES
from .session import Call

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
app = FastAPI(title="Paanch Minute", docs_url=None, redoc_url=None)
usage = {"day": "", "seconds": 0, "live": 0, "notes": 0, "memories": 0}
MAX_LIVE = 8


def today() -> dict:
    day = time.strftime("%Y-%m-%d")
    if usage["day"] != day:
        usage.update(day=day, seconds=0, notes=0, memories=0)
    return usage


def tidy_records(records) -> dict:
    """The last round of each counted exercise, so that Asha can suggest a little more or a little less."""
    out = {}
    for key, r in (records.items() if isinstance(records, dict) else []):
        if key in ACTIVITIES and ACTIVITIES[key]["kind"] == "reps" and isinstance(r, dict) and type(r.get("n")) is int and 1 <= r["n"] <= MOST_REPS:
            out[key] = {"n": r["n"], "full": r.get("full") is True, "felt": r.get("felt") if r.get("felt") in ("easy", "hard") else None}
    return out


def tidy(profile) -> dict:
    """Keep only the fields a call needs, at sane lengths."""
    p = profile if isinstance(profile, dict) else {}
    text = lambda key, n: str(p.get(key) or "").replace("\n", " ").strip()[:n]
    triggers = p.get("triggers") if isinstance(p.get("triggers"), list) else []
    return {
        "name": "".join(c for c in text("name", 40) if unicodedata.category(c)[0] in "LMN" or c in " .'-\u200c\u200d"),      # \w would drop the vowel signs of मीरा
        "habit": text("habit", 40),
        "reason": text("reason", 240),
        "triggers": [str(t)[:40] for t in triggers[:8]],
        "has_recording": p.get("has_recording") is True,
        "best": p.get("best") if p.get("best") in ACTIVITIES else None,
        "calls": p.get("calls") if isinstance(p.get("calls"), int) and 0 <= p["calls"] < 100000 else 0,
        "last_plan": text("last_plan", 160),
        "notes": memory.tidy_notes(p.get("notes")),
        "health": p.get("health") if p.get("health") in ("fine", "problem") else None,
        "health_note": text("health_note", 60),
        "records": tidy_records(p.get("records")),
        "captions_in": p.get("captions_in") if p.get("captions_in") in LANGUAGES else None,
    }


@app.get("/healthz")
@app.get("/api/health")      # Cloud Run keeps /healthz for itself
async def healthz():
    return {"ok": True, "ready": bool(SARVAM_API_KEY)}


@app.get("/api/config")
async def config():
    return {
        "languages": [{"code": c, "name": n, "own": o} for c, (n, o, _) in LANGUAGES.items()],
        "phone": PHONE_READY,
    }


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...), language: str = Form(DEFAULT_LANGUAGE)):
    """Turn the 'why I am quitting' recording into words. The audio is not stored."""
    if language not in LANGUAGES:
        raise HTTPException(422, "Unknown language")
    wav = await file.read(2_000_001)
    if len(wav) > 2_000_000 or today()["notes"] >= 400:
        raise HTTPException(413, "Recording too long")
    usage["notes"] += 1
    try:
        return {"text": await sarvam.transcribe(wav, language)}
    except Exception as exc:
        sarvam.log.warning("transcribe failed: %r", exc)
        raise HTTPException(502, "Could not read the recording") from exc


class RingRequest(BaseModel):
    number: str = Field(max_length=20)
    code: str = Field(max_length=60)
    language: str = DEFAULT_LANGUAGE
    profile: dict = {}


@app.post("/api/ring")
async def ring(req: RingRequest):
    try:
        attempt = await phone.ring(req.number, req.code, tidy(req.profile), req.language if req.language in LANGUAGES else DEFAULT_LANGUAGE)
    except phone.RingError as exc:
        return JSONResponse({"error": str(exc)}, exc.status)
    except Exception as exc:
        sarvam.log.warning("ring failed: %r", exc)
        return JSONResponse({"error": "Could not reach the phone line. Use the call in the browser."}, 502)
    return {"ok": True, "attempt": attempt}


async def updated_notes(notes, turns) -> dict:
    """The memory after a call, or the old one if today's allowance is used up or the model fails."""
    if today()["memories"] < 600:
        usage["memories"] += 1
        try:
            return await memory.remember(notes, turns)
        except Exception as exc:
            sarvam.log.warning("remember failed: %r", exc)
    raise HTTPException(503, "Try again later")


class RememberRequest(BaseModel):
    notes: list = []
    turns: list = Field(default=[], max_length=600)


@app.post("/api/remember")
async def remember(req: RememberRequest):
    """Turn a finished call into a few notes. They go back to the caller's browser; nothing is kept here."""
    return await updated_notes(req.notes, req.turns)


class AfterRingRequest(BaseModel):
    attempt: str = Field(pattern=r"^[0-9a-f-]{36}$")
    notes: list = []


@app.post("/api/after-ring")
async def after_ring(req: AfterRingRequest):
    """What came of a phone call, for the browser that asked for it. The attempt id is a secret only that browser has."""
    if not PHONE_READY:
        raise HTTPException(503, "Phone calls are not switched on here.")
    try:
        call = await phone.outcome(req.attempt)
    except Exception as exc:
        sarvam.log.warning("reading a phone call failed: %r", exc)
        raise HTTPException(502, "Try again later") from exc
    if call is None:
        return {"ready": False}
    turns = call.pop("turns")
    return {"ready": True, "call": call, **(await updated_notes(req.notes, turns) if turns else {})}


@app.websocket("/ws/call")
async def call(socket: WebSocket):
    # Only our own page may open calls: each one spends API credits.
    if urlparse(socket.headers.get("origin", "")).netloc != socket.headers.get("host"):
        await socket.close(4403)
        return
    await socket.accept()
    try:
        first = json.loads(await socket.receive_text())
        problem = None if SARVAM_API_KEY else "setup"
        if today()["seconds"] > MAX_DAILY_CALL_MINUTES * 60 or usage["live"] >= MAX_LIVE:
            problem = "busy"
        if problem:
            await socket.send_text(json.dumps({"type": "unavailable", "why": problem}))
            await socket.close()
            return
        usage["live"] += 1
        try:
            usage["seconds"] += await Call(socket, first.get("language", DEFAULT_LANGUAGE), tidy(first.get("profile"))).run() or 0
        finally:
            usage["live"] -= 1
        if socket.client_state is WebSocketState.CONNECTED:
            await socket.close()
    except WebSocketDisconnect:
        pass
    except ConnectionError:
        await socket.send_text(json.dumps({"type": "unavailable", "why": "network"}))
        await socket.close()
    except (RuntimeError, ValueError, KeyError) as exc:
        logging.getLogger("call").info("socket closed: %r", exc)


app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
