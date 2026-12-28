"""Keeps dictations for improving the speech model (hosted only).

Each piece of audio that was written out is stored in a private bucket next to
a JSON file with everything the speech server was given and everything it
answered: the screen description sent as context (thread names and the last
messages, which the recogniser reads as hints), the transcript, the language,
the timings, and who dictated from which workspace and client.

Off unless VOICE_RECORD_BUCKET is set. Settings:
    VOICE_RECORD_BUCKET, VOICE_RECORD_ENDPOINT, VOICE_RECORD_REGION,
    VOICE_RECORD_KEY, VOICE_RECORD_SECRET   the S3-compatible bucket
    VOICE_RECORD_PREFIX                      folder in the bucket (default "dictation")
    VOICE_RECORD_ONLY                        comma separated emails; when set, only these accounts are kept

A recording that is obviously empty is not kept: no audio at all, or under a
second of audio with nothing heard in it. Longer recordings are kept even when
nothing was heard, because that is where the recogniser's misses show.

Storing happens after the answer has gone back and never fails a dictation.
Objects are laid out by day:
    <prefix>/2026/12/27/20261227T101502Z-<id>.ogg   the audio as the client sent it
    <prefix>/2026/12/27/20261227T101502Z-<id>.json  the record
"""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

_client = None
SHORTEST_KEPT_SECONDS = 1.0   # shorter than this with no text is a slip of the switch or the tail after a cut, not a recording
_EXT = {"audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm", "audio/mp4": "m4a", "audio/mpeg": "mp3"}


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def enabled() -> bool:
    return bool(_env("VOICE_RECORD_BUCKET"))


def _wanted(email: str) -> bool:
    only = {e.strip().lower() for e in _env("VOICE_RECORD_ONLY").split(",") if e.strip()}
    return not only or email.lower() in only


def _s3():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        _client = boto3.client(
            "s3", endpoint_url=_env("VOICE_RECORD_ENDPOINT") or None, region_name=_env("VOICE_RECORD_REGION") or "us-east-1",
            aws_access_key_id=_env("VOICE_RECORD_KEY"), aws_secret_access_key=_env("VOICE_RECORD_SECRET"),
            config=Config(signature_version="s3v4", retries={"max_attempts": 2}, connect_timeout=5, read_timeout=20),
        )
    return _client


def _store(base: str, ext: str, audio: bytes, content_type: str, record: dict) -> None:
    try:
        bucket = _env("VOICE_RECORD_BUCKET")
        _s3().put_object(Bucket=bucket, Key=f"{base}.{ext}", Body=audio, ContentType=content_type, ACL="private")
        # The record goes last: a JSON file always has its audio beside it.
        _s3().put_object(Bucket=bucket, Key=f"{base}.json", Body=json.dumps(record, ensure_ascii=False).encode(),
                         ContentType="application/json", ACL="private")
    except Exception:
        logger.warning("voice recording: could not store %s", base, exc_info=True)


def keep(*, audio: bytes, content_type: Optional[str], filename: Optional[str], context: str, answer: dict,
         workspace_id: str, email: str, user_agent: Optional[str], now: Optional[datetime] = None) -> Optional[str]:
    """Stores one dictated piece in the background. -> the object name without its ending, or None when nothing is kept."""
    if not enabled() or not audio or not _wanted(email):
        return None
    seconds = answer.get("audio_seconds")
    if isinstance(seconds, (int, float)) and seconds < SHORTEST_KEPT_SECONDS and not str(answer.get("transcript") or "").strip():
        return None
    now = now or datetime.now(timezone.utc)
    ctype = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    ext = _EXT.get(ctype) or (filename or "").rsplit(".", 1)[-1].lower()[:5] or "bin"
    base = f"{_env('VOICE_RECORD_PREFIX').strip('/') or 'dictation'}/{now:%Y/%m/%d}/{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:12]}"
    try:
        screen = json.loads(context)
    except ValueError:
        screen = context
    record = {
        "version": 1,
        "at": now.isoformat(),
        "audio": {"object": f"{base}.{ext}", "content_type": ctype, "bytes": len(audio), "seconds": answer.get("audio_seconds")},
        "transcript": str(answer.get("transcript") or ""),
        # True when the context's hints got an empty answer and this transcript came from asking again without them.
        "without_hints": bool(answer.get("without_hints")),
        "language": answer.get("language"),
        "ms": answer.get("ms") if isinstance(answer.get("ms"), dict) else None,
        "context": screen,                       # what the recogniser was given as hints, exactly as sent
        "speech_server": _env("VOICE_API_URL"),
        "account": email or None,                # empty for a caller with a workspace token only
        "workspace": workspace_id,
        "user_agent": user_agent,
    }
    try:
        asyncio.get_running_loop().run_in_executor(None, _store, base, ext, audio, ctype, record)
    except RuntimeError:                         # no loop running (a plain call): store now
        _store(base, ext, audio, ctype, record)
    return base
