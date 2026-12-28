"""Thin async clients for the Sarvam APIs used in a call.

Connections are opened with a short timeout and retried: a healthy connect takes well under
half a second, so waiting longer for a stuck one only makes the caller wait.
"""
import asyncio
import base64
import json
import logging
from collections import deque
from urllib.parse import urlencode

import httpx
import websockets

from .config import SARVAM_API_KEY

log = logging.getLogger("sarvam")
BASE = "https://api.sarvam.ai"
WS = "wss://api.sarvam.ai"
CHAT_MODEL = "sarvam-105b-conversations"
STT_MODEL = "saaras:v4"
TTS_MODEL = "bulbul:v4-flash"
TTS_RATE = 24000
_HEADERS = {"api-subscription-key": SARVAM_API_KEY}
_client: httpx.AsyncClient | None = None


def http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            base_url=BASE,
            headers=_HEADERS,
            timeout=httpx.Timeout(12, connect=1.0),
            transport=httpx.AsyncHTTPTransport(
                retries=3, limits=httpx.Limits(max_keepalive_connections=20, keepalive_expiry=120)
            ),
        )
    return _client


async def wake() -> None:
    """Open the HTTPS connection before the first question is answered, so nobody waits for it."""
    try:
        await http().get("/")
    except httpx.HTTPError:
        pass


async def ws_connect(path: str, params: dict):
    url = f"{WS}{path}?{urlencode(params)}"
    last: Exception | None = None
    for timeout in (1.5, 1.5, 3, 5):
        try:
            return await websockets.connect(
                url, additional_headers=_HEADERS, open_timeout=timeout, max_size=None
            )
        except (TimeoutError, OSError) as exc:
            last = exc
            log.warning("retrying %s after %s", path, type(exc).__name__)
    raise ConnectionError(f"could not reach Sarvam {path}") from last


async def chat(messages: list[dict], *, schema: dict | None = None, temperature=0.5, max_tokens=220) -> str:
    body = {
        "model": CHAT_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if schema:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "result", "strict": True, "schema": schema},
        }
    for attempt in range(3):
        try:
            res = await http().post("/v2/chat/completions", json=body)
        except httpx.TransportError:        # a kept-alive connection the server has since closed
            if attempt == 2:
                raise
            continue
        if res.status_code in (429, 502, 503) and attempt < 2:
            await asyncio.sleep(0.4 * (attempt + 1))
            continue
        res.raise_for_status()
        return (res.json()["choices"][0]["message"]["content"] or "").strip()
    raise RuntimeError("unreachable")


async def translate(text: str, source: str, target: str) -> str:
    res = await http().post(
        "/translate",
        json={
            "input": text[:1900],
            "source_language_code": source,
            "target_language_code": target,
            "model": "sarvam-translate:v1",
        },
    )
    res.raise_for_status()
    return res.json()["translated_text"]


async def transcribe(wav: bytes, language: str) -> str:
    res = await http().post(
        "/speech-to-text",
        files={"file": ("reason.wav", wav, "audio/wav")},
        data={"model": STT_MODEL, "language_code": language},
    )
    res.raise_for_status()
    return res.json().get("transcript", "").strip()


class Voice:
    """Bulbul over one socket. Sarvam has no cancel message, so an abandoned line is simply not
    read: its audio is dropped here while the next line queues up behind it."""

    def __init__(self, language: str, speaker: str, pace: float = 1.0):
        self.config = {
            "language_code": language,
            "speaker": speaker,
            "pace": pace,
            "speech_sample_rate": str(TTS_RATE),
            "output_audio_codec": "linear16",
        }
        self.ws = None
        self._pending: deque[asyncio.Queue] = deque()
        self._lock = asyncio.Lock()
        self._tasks: list[asyncio.Task] = []

    async def open(self):
        for task in self._tasks:
            task.cancel()
        self._drop()
        self.ws = await ws_connect("/text-to-speech/ws", {"model": TTS_MODEL, "send_completion_event": "true"})
        await self.ws.send(json.dumps({"type": "config", "data": self.config}))
        self._tasks = [asyncio.create_task(self._read(self.ws)), asyncio.create_task(self._ping(self.ws))]

    def _drop(self):
        """Lines asked of an old socket will never come. Left in the queue, they would swallow the audio of the next ones."""
        while self._pending:
            self._pending.popleft().put_nowait(None)

    async def _ping(self, ws):
        try:
            while True:
                await asyncio.sleep(25)
                await ws.send('{"type":"ping"}')
        except websockets.ConnectionClosed:
            pass

    async def _read(self, ws):
        try:
            async for raw in ws:
                msg = json.loads(raw)
                if msg["type"] == "audio" and self._pending:
                    self._pending[0].put_nowait(base64.b64decode(msg["data"]["audio"]))
                elif msg["type"] == "event" and self._pending:
                    self._pending.popleft().put_nowait(None)
                elif msg["type"] == "error":
                    log.warning("voice error: %s", msg["data"])
                    break
        except websockets.ConnectionClosed:
            pass
        finally:
            if self.ws is ws:
                self.ws = None
                self._drop()
            await ws.close()

    async def speak(self, text: str):
        """Yield PCM16 chunks for one line. A socket that has gone, or gone quiet, is replaced."""
        for patience in (2.5, 4, 6):     # the first sound normally takes well under a second
            queue: asyncio.Queue = asyncio.Queue()
            async with self._lock:
                try:
                    if self.ws is None:
                        await self.open()
                    self._pending.append(queue)
                    await self.ws.send(json.dumps({"type": "text", "data": {"text": text}}))
                    await self.ws.send('{"type":"flush"}')
                    ws = self.ws
                except (websockets.ConnectionClosed, AttributeError):
                    self.ws = None
                    continue
            got = False
            while True:
                try:
                    chunk = await asyncio.wait_for(queue.get(), 6 if got else patience)
                except TimeoutError:
                    log.warning("voice went quiet, reconnecting")
                    if self.ws is ws:
                        self.ws = None
                    break
                if chunk is None:
                    break
                got = True
                yield chunk
            if got:
                return

    async def close(self):
        for task in self._tasks:
            task.cancel()
        if self.ws:
            await self.ws.close()


class Ears:
    """Saaras realtime. Feed it 16 kHz mono PCM16, read events from `events`."""

    def __init__(self, language: str, silence_ms: int = 600):
        self.params = {
            "language_code": language,
            "model": STT_MODEL,
            "stream_type": "fast",
            "mode": "transcribe",
            "silence_duration_ms": silence_ms,
            "min_speech_duration_ms": 200,
        }
        self.events: asyncio.Queue = asyncio.Queue()
        self.ws = None
        self._reader: asyncio.Task | None = None
        self._opening = asyncio.Lock()
        self.closed = False

    async def open(self):
        async with self._opening:
            if self.ws is None and not self.closed:
                self.ws = await ws_connect("/speech-to-text-realtime/ws", self.params)
                self._reader = asyncio.create_task(self._read(self.ws))

    async def _read(self, ws):
        try:
            async for raw in ws:
                msg = json.loads(raw)
                if msg["event"] == "error":
                    log.warning("ears error: %s", msg.get("message"))
                self.events.put_nowait(msg)
        except websockets.ConnectionClosed:
            pass
        if self.ws is ws:
            self.ws = None

    async def send(self, pcm: bytes):
        if self.ws is None:
            await self.open()
        try:
            await self.ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(pcm).decode()}))
        except (websockets.ConnectionClosed, AttributeError):
            self.ws = None

    async def patience(self, silence_ms: int):
        """Wait longer before deciding the caller has finished, e.g. when they are opening up."""
        if self.ws and self.params["silence_duration_ms"] != silence_ms:
            self.params["silence_duration_ms"] = silence_ms
            try:
                await self.ws.send(json.dumps({"event": "config.update", "silence_duration_ms": silence_ms}))
            except websockets.ConnectionClosed:
                self.ws = None

    async def close(self):
        self.closed = True
        if self._reader:
            self._reader.cancel()
        if self.ws:
            await self.ws.close()
