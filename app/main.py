import json
import logging
import time
from urllib.parse import urlparse

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketState

from . import phone, sarvam
from .config import MAX_DAILY_CALL_MINUTES, PHONE_READY, ROOT, SARVAM_API_KEY
from .lines import ACTIVITIES, DEFAULT_LANGUAGE, LANGUAGES
from .session import Call

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
app = FastAPI(title="Paanch Minute", docs_url=None, redoc_url=None)
usage = {"day": "", "seconds": 0, "live": 0, "notes": 0}
MAX_LIVE = 8


def today() -> dict:
    day = time.strftime("%Y-%m-%d")
    if usage["day"] != day:
        usage.update(day=day, seconds=0, notes=0)
    return usage


def tidy(profile) -> dict:
    """Keep only the fields a call needs, at sane lengths."""
    p = profile if isinstance(profile, dict) else {}
    text = lambda key, n: str(p.get(key) or "").replace("\n", " ").strip()[:n]
    triggers = p.get("triggers") if isinstance(p.get("triggers"), list) else []
    return {
        "name": text("name", 40),
        "habit": text("habit", 40),
        "reason": text("reason", 240),
        "triggers": [str(t)[:40] for t in triggers[:8]],
        "has_recording": p.get("has_recording") is True,
        "best": p.get("best") if p.get("best") in ACTIVITIES else None,
        "calls": p.get("calls") if isinstance(p.get("calls"), int) and 0 <= p["calls"] < 100000 else 0,
        "last_plan": text("last_plan", 160),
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
        await phone.ring(req.number, req.code, tidy(req.profile), req.language if req.language in LANGUAGES else DEFAULT_LANGUAGE)
    except phone.RingError as exc:
        return JSONResponse({"error": str(exc)}, exc.status)
    except Exception as exc:
        sarvam.log.warning("ring failed: %r", exc)
        return JSONResponse({"error": "Could not reach the phone line. Use the call in the browser."}, 502)
    return {"ok": True}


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
