"""ElevenLabs Scribe (POST /v1/speech-to-text). The API key is never logged or put in messages."""
from __future__ import annotations

import threading
from pathlib import Path

import httpx

from ..jobs import Cancelled, UserError
from ..models import Transcript, Word
from .base import ProgressFn

URL = "https://api.elevenlabs.io/v1/speech-to-text"


class ElevenLabsTranscriber:
    name = "elevenlabs"
    wants_upload_audio = True

    def __init__(self, api_key: str | None, model_id: str = "scribe_v3", client: httpx.Client | None = None):
        self._key = api_key or ""
        self.model = model_id
        self._client = client

    def transcribe(self, audio: Path, language: str, on_progress: ProgressFn,
                   cancel: threading.Event) -> Transcript:
        if not self._key.strip():
            raise UserError("No ElevenLabs API key set. Add it in Settings.")
        on_progress(0.1, "Uploading audio to ElevenLabs…")
        client = self._client or httpx.Client(timeout=httpx.Timeout(30.0, read=3600.0))
        data = {"model_id": self.model, "language_code": language, "diarize": "true",
                "tag_audio_events": "true"}
        try:
            with open(audio, "rb") as f:
                resp = client.post(URL, headers={"xi-api-key": self._key}, data=data,
                                   files={"file": (Path(audio).name, f, "application/octet-stream")})
        except httpx.TimeoutException:
            raise UserError("ElevenLabs took too long to respond. Try again.") from None
        except httpx.HTTPError as e:
            raise UserError(f"Couldn't connect to ElevenLabs (network error: {type(e).__name__}).") from None
        finally:
            if self._client is None:
                client.close()
        if cancel.is_set():
            raise Cancelled()
        if resp.status_code in (401, 403):
            raise UserError("ElevenLabs rejected the API key. Check it in Settings.")
        if resp.status_code >= 400:
            raise UserError(f"ElevenLabs returned an error ({resp.status_code}): {self._safe_detail(resp)}")
        on_progress(0.9, "Processing transcript…")
        return self._to_transcript(resp.json(), language)

    def _safe_detail(self, resp: httpx.Response) -> str:
        try:
            d = resp.json().get("detail")
            msg = d.get("message") if isinstance(d, dict) else str(d)
        except ValueError:
            msg = resp.text[:200]
        msg = (msg or "").replace(self._key, "***") if self._key else (msg or "")
        return msg[:300]

    def _to_transcript(self, body: dict, language: str) -> Transcript:
        words: list[Word] = []
        speakers: dict[str, str] = {}
        for item in body.get("words", []):
            kind = item.get("type", "word")
            if kind == "spacing":
                continue
            text = (item.get("text") or "").strip()
            if not text:
                continue
            spk = item.get("speaker_id")
            if spk is not None and spk not in speakers:
                speakers[spk] = f"Speaker {len(speakers) + 1}"
            words.append(Word(id=len(words), text=text, start=float(item.get("start") or 0.0),
                              end=float(item.get("end") or item.get("start") or 0.0), speaker=spk,
                              kind="event" if kind == "audio_event" else "word"))
        return Transcript(language=language, engine=self.name, model=self.model, words=words, speakers=speakers)
