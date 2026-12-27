"""Keeps every routing decision for evaluating and improving the routing model (hosted only).

Each time the router decides who handles a message, or whether another agent should
continue after a finished turn, one JSON record is stored in a private bucket with
everything the model was given and everything it answered: the exact prompt, the
structured context it was built from (candidates, history, plan, request), every
model attempt (dedicated classifier and backup: model, raw answer, latency, error),
and the final decision after the backend's own checks.

Off unless ROUTING_RECORD_BUCKET is set. Settings:
    ROUTING_RECORD_BUCKET, ROUTING_RECORD_ENDPOINT, ROUTING_RECORD_REGION,
    ROUTING_RECORD_KEY, ROUTING_RECORD_SECRET   the S3-compatible bucket
    ROUTING_RECORD_PREFIX                        folder in the bucket (default "routing")
    ROUTING_RECORD_ONLY                          comma separated emails; when set, only decisions
                                                 for these accounts are kept

Storing happens in the background and never changes or fails a routing decision.
Objects are laid out by kind and day:
    <prefix>/<kind>/2026/12/27/20261227T101502Z-<id>.json
Kinds: human_message, agent_message (who answers a message) and completion (who, if
anyone, continues after an agent finished its turn).
"""
import asyncio
import contextvars
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

_client = None
_current: contextvars.ContextVar = contextvars.ContextVar("routing_record", default=None)
MAX_TEXT = 200_000   # one record never grows past a few hundred KB


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def enabled() -> bool:
    return bool(_env("ROUTING_RECORD_BUCKET"))


def _wanted(email: Optional[str]) -> bool:
    only = {e.strip().lower() for e in _env("ROUTING_RECORD_ONLY").split(",") if e.strip()}
    return not only or bool(email and email.lower() in only)


def _s3():
    global _client
    if _client is None:
        import boto3
        from botocore.config import Config
        _client = boto3.client(
            "s3", endpoint_url=_env("ROUTING_RECORD_ENDPOINT") or None, region_name=_env("ROUTING_RECORD_REGION") or "us-east-1",
            aws_access_key_id=_env("ROUTING_RECORD_KEY"), aws_secret_access_key=_env("ROUTING_RECORD_SECRET"),
            config=Config(signature_version="s3v4", retries={"max_attempts": 2}, connect_timeout=5, read_timeout=20),
        )
    return _client


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + f"\n[... {len(value) - MAX_TEXT} characters cut]"
    return value


def start(kind: str, **fields) -> Optional[dict]:
    """Begins a record for one routing decision and makes it current for this task. None when nothing is kept."""
    if not enabled():
        return None
    try:
        rec = {"version": 1, "kind": kind, "at": datetime.now(timezone.utc).isoformat(), "attempts": [], "_t0": time.monotonic(), **fields}
        _current.set(rec)
        return rec
    except Exception:
        return None


def note(**fields) -> None:
    """Adds fields (prompt, context, ...) to the current record."""
    rec = _current.get()
    if rec is not None:
        rec.update({k: _clip(v) for k, v in fields.items()})


def attempt(*, client: str, model: str, provider: str, raw: Optional[str] = None, error: Optional[str] = None,
            ms: Optional[float] = None) -> None:
    """Notes one model call: which client and model, its raw answer or the error type, and how long it took."""
    rec = _current.get()
    if rec is not None:
        rec["attempts"].append({"client": client, "model": model, "provider": provider, "raw": _clip(raw),
                                "error": error, "ms": round(ms) if ms is not None else None})


def attempt_error(error: str) -> None:
    """Marks the latest attempt as rejected (invalid answer) or records a call that failed before answering."""
    rec = _current.get()
    if rec is None:
        return
    if rec["attempts"] and rec["attempts"][-1].get("error") is None:
        rec["attempts"][-1]["error"] = error
    else:
        rec["attempts"].append({"client": None, "model": None, "provider": None, "raw": None, "error": error, "ms": None})


def _store(key: str, record: dict) -> None:
    try:
        _s3().put_object(Bucket=_env("ROUTING_RECORD_BUCKET"), Key=key, Body=json.dumps(record, ensure_ascii=False, default=str).encode(),
                         ContentType="application/json", ACL="private")
    except Exception:
        logger.warning("routing record: could not store %s", key, exc_info=True)


def finish(rec: Optional[dict], decision: dict, *, account: Optional[str] = None) -> Optional[str]:
    """Stores the record with the final decision in the background. -> the object name, or None when nothing is kept."""
    if rec is None or rec.get("_done"):
        return None
    try:
        rec["_done"] = True
        if _current.get() is rec:
            _current.set(None)
        account = account if account is not None else rec.get("account")
        if not _wanted(account):
            return None
        record = {k: v for k, v in rec.items() if not k.startswith("_")}
        record["account"] = account or None
        record["decision"] = decision
        record["total_ms"] = round((time.monotonic() - rec.get("_t0", time.monotonic())) * 1000)
        now = datetime.fromisoformat(record["at"])
        key = f"{_env('ROUTING_RECORD_PREFIX').strip('/') or 'routing'}/{record['kind']}/{now:%Y/%m/%d}/{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:12]}.json"
        try:
            asyncio.get_running_loop().run_in_executor(None, _store, key, record)
        except RuntimeError:                     # no loop running (a plain call): store now
            _store(key, record)
        return key
    except Exception:
        logger.warning("routing record: could not finish", exc_info=True)
        return None
