"""Cloud dictation engines — PCM chunks from the speech page -> provider -> text.

The speech page records 16 kHz mono PCM and sends ~2.5-8 s chunks (cut at
pauses) over the same localhost WebSocket as the Web Speech results.  This
module wraps each chunk in a WAV container and posts it to the selected
provider from one serial worker thread, so transcripts always arrive in the
order they were spoken.

Providers:
  openai — POST /v1/audio/transcriptions (multipart, gpt-4o-transcribe)
  gemini — POST models/gemini-2.5-flash:generateContent (inline audio/wav)

No third-party HTTP library: urllib keeps the packaged exe small.
"""

from __future__ import annotations

import base64
import json
import logging
import queue
import struct
import threading
import urllib.error
import urllib.request
import uuid

log = logging.getLogger("dictate.cloud")

OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"
OPENAI_MODEL = "gpt-4o-transcribe"
OPENAI_FALLBACK_MODEL = "whisper-1"

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.5-flash:generateContent"
)
GEMINI_PROMPT = (
    "Transcribe the speech in this audio exactly as spoken, in the original "
    "language. Write Hindi in Devanagari and English in English. Do not "
    "translate, summarize or add anything. Output only the transcript."
)

SAMPLE_RATE = 16000
TIMEOUT = 40


class CloudError(Exception):
    """Provider failure with a short, human-readable reason."""


# ---------------------------------------------------------------------- wav
def wav_bytes(pcm: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """Canonical 44-byte WAV header + 16-bit mono PCM payload."""
    n = len(pcm)
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + n)
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
        + b"data"
        + struct.pack("<I", n)
    )
    return header + pcm


# ------------------------------------------------------------------ helpers
def _http_error_text(e: urllib.error.HTTPError) -> str:
    detail = ""
    try:
        body = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(body)
            detail = (
                (parsed.get("error") or {}).get("message")
                or (parsed.get("error") or {}).get("status")
                or ""
            )
            if not detail and isinstance(parsed.get("error"), str):
                detail = parsed["error"]
        except Exception:
            detail = body
    except Exception:
        pass
    detail = " ".join(str(detail).split())[:160]
    if e.code in (401, 403):
        return "API key rejected"
    if e.code == 429:
        return "rate limit / quota"
    return f"http {e.code}" + (f" — {detail}" if detail else "")


def _open(req: urllib.request.Request, timeout: float = TIMEOUT) -> dict:
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
        return json.loads(body)
    except urllib.error.HTTPError as e:
        raise CloudError(_http_error_text(e)) from None
    except Exception as e:
        raise CloudError(f"network: {e}") from None


# ------------------------------------------------------------------ openai
def _openai_request(wav: bytes, key: str, model: str) -> urllib.request.Request:
    boundary = "----dictate" + uuid.uuid4().hex
    chunks: list[bytes] = []

    def field(name: str, value: str) -> None:
        chunks.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )

    field("model", model)
    field("response_format", "json")
    chunks.append(
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        + wav
        + b"\r\n"
    )
    chunks.append(f"--{boundary}--\r\n".encode())
    return urllib.request.Request(
        OPENAI_URL,
        data=b"".join(chunks),
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )


def transcribe_openai(wav: bytes, key: str, timeout: float = TIMEOUT) -> str:
    try:
        data = _open(_openai_request(wav, key, OPENAI_MODEL), timeout)
    except CloudError as e:
        # gpt-4o-transcribe is not available on every key/project; whisper-1
        # is the long-standing model and accepts the same multipart shape.
        if "model" not in str(e).lower():
            raise
        data = _open(_openai_request(wav, key, OPENAI_FALLBACK_MODEL), timeout)
    text = str(data.get("text") or "").strip()
    if not text:
        raise CloudError("empty transcript")
    return text


# ------------------------------------------------------------------ gemini
def gemini_request(wav: bytes, key: str) -> urllib.request.Request:
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": GEMINI_PROMPT},
                    {
                        "inline_data": {
                            "mime_type": "audio/wav",
                            "data": base64.b64encode(wav).decode("ascii"),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {"temperature": 0.0},
    }
    return urllib.request.Request(
        GEMINI_URL,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )


def transcribe_gemini(wav: bytes, key: str, timeout: float = TIMEOUT) -> str:
    data = _open(gemini_request(wav, key), timeout)
    text = ""
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(str(p.get("text") or "") for p in parts).strip()
    except Exception:
        raise CloudError("unexpected Gemini response") from None
    if not text:
        raise CloudError("empty transcript")
    return text


TRANSCRIBERS = {
    "openai": transcribe_openai,
    "gemini": transcribe_gemini,
}


# -------------------------------------------------------------- transcriber
class CloudTranscriber:
    """Serial worker: audio chunks in, provider text out, strictly in order.

    A generation token scopes a listening session; results from an older
    session (after stop/restart) are dropped instead of being typed late.
    """

    def __init__(self, on_text, on_error):
        self.on_text = on_text          # (gen, text)
        self.on_error = on_error        # (gen, message)
        self._q: queue.Queue = queue.Queue()
        self._gen = 0
        self._inflight = 0
        self._lock = threading.Lock()
        self._engine = "openai"
        self._key = ""
        self._thread = threading.Thread(
            target=self._worker, daemon=True, name="cloud-transcriber"
        )
        self._thread.start()

    # ------------------------------------------------------------------ api
    def configure(self, engine: str, key: str) -> None:
        with self._lock:
            self._engine = engine
            self._key = key or ""

    def new_session(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def feed(self, gen: int, pcm: bytes) -> None:
        if not pcm:
            return
        with self._lock:
            engine, key = self._engine, self._key
            self._inflight += 1
        self._q.put((gen, engine, key, pcm))

    def pending(self) -> int:
        with self._lock:
            return self._inflight

    # --------------------------------------------------------------- worker
    def _worker(self) -> None:
        while True:
            gen, engine, key, pcm = self._q.get()
            try:
                with self._lock:
                    stale = gen != self._gen
                if stale:
                    continue
                fn = TRANSCRIBERS.get(engine)
                if fn is None:
                    raise CloudError(f"unknown engine {engine}")
                text = fn(wav_bytes(pcm), key)
                with self._lock:
                    stale = gen != self._gen
                if not stale and text:
                    try:
                        self.on_text(gen, text)
                    except Exception:
                        log.exception("cloud on_text failed")
            except CloudError as e:
                log.warning("cloud error: %s", e)
                with self._lock:
                    stale = gen != self._gen
                if not stale:
                    try:
                        self.on_error(gen, str(e))
                    except Exception:
                        pass
            except Exception:
                log.exception("cloud transcriber crashed on a chunk")
            finally:
                with self._lock:
                    self._inflight -= 1
