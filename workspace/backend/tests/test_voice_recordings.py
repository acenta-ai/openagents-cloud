"""Dictations kept for improving the speech model: off by default, one audio object and one record per piece."""
import json
from datetime import datetime, timezone

from app.services import voice_recordings as vr


class _S3:
    def __init__(self):
        self.put = []

    def put_object(self, **kw):
        self.put.append(kw)


ANSWER = {"transcript": "ship it on Friday", "language": "English", "audio_seconds": 2.5, "ms": {"total": 410}, "action": {"action": "dictate"}}
NOW = datetime(2026, 12, 27, 10, 15, 2, tzinfo=timezone.utc)


def _keep(**over):
    args = dict(audio=b"OggS....", content_type="audio/ogg", filename="command.ogg", context=json.dumps({"tiles": [], "recent_messages": [{"who": "a", "text": "Varnok"}]}),
                answer=ANSWER, workspace_id="ws-1", email="sam@example.com", user_agent="Mozilla/5.0", now=NOW)
    args.update(over)
    return vr.keep(**args)


def _on(monkeypatch):
    s3 = _S3()
    monkeypatch.setenv("VOICE_RECORD_BUCKET", "bucket-1")
    monkeypatch.setenv("VOICE_API_URL", "https://speech.example/v1/voice")
    monkeypatch.setattr(vr, "_client", s3)
    return s3


def test_nothing_is_kept_unless_a_bucket_is_set(monkeypatch):
    monkeypatch.delenv("VOICE_RECORD_BUCKET", raising=False)
    s3 = _S3(); monkeypatch.setattr(vr, "_client", s3)
    assert _keep() is None
    assert s3.put == []


def test_keeps_the_audio_and_a_record_of_what_was_given_and_answered(monkeypatch):
    s3 = _on(monkeypatch)
    base = _keep()
    assert base.startswith("dictation/2026/12/27/20261227T101502Z-")
    audio, record = s3.put
    assert audio["Bucket"] == "bucket-1" and audio["Key"] == base + ".ogg" and audio["Body"] == b"OggS...." and audio["ACL"] == "private"
    assert record["Key"] == base + ".json" and record["ACL"] == "private"
    kept = json.loads(record["Body"])
    assert kept["transcript"] == "ship it on Friday" and kept["language"] == "English"
    assert kept["audio"] == {"object": base + ".ogg", "content_type": "audio/ogg", "bytes": 8, "seconds": 2.5}
    assert kept["context"]["recent_messages"] == [{"who": "a", "text": "Varnok"}]
    assert kept["account"] == "sam@example.com" and kept["workspace"] == "ws-1" and kept["user_agent"] == "Mozilla/5.0"
    assert kept["speech_server"] == "https://speech.example/v1/voice" and kept["ms"] == {"total": 410}


def test_wav_and_token_callers(monkeypatch):
    s3 = _on(monkeypatch)
    base = _keep(content_type="audio/wav", filename="command.wav", email="")
    assert s3.put[0]["Key"] == base + ".wav"
    assert json.loads(s3.put[1]["Body"])["account"] is None


def test_only_the_listed_accounts_when_a_list_is_set(monkeypatch):
    s3 = _on(monkeypatch)
    monkeypatch.setenv("VOICE_RECORD_ONLY", "Sam@example.com, kim@example.com")
    assert _keep(email="lee@example.com") is None
    assert _keep(email="") is None
    assert _keep() is not None
    assert len(s3.put) == 2


def test_a_bucket_failure_never_reaches_the_caller(monkeypatch):
    _on(monkeypatch)

    class Broken:
        def put_object(self, **kw):
            raise RuntimeError("bucket down")
    monkeypatch.setattr(vr, "_client", Broken())
    assert _keep() is not None


def test_an_obviously_empty_recording_is_not_kept(monkeypatch):
    s3 = _on(monkeypatch)
    nothing = dict(ANSWER, transcript="")
    assert _keep(answer=dict(nothing, audio_seconds=0.0)) is None
    assert _keep(answer=dict(nothing, audio_seconds=0.79)) is None
    assert s3.put == []
    assert _keep(answer=dict(ANSWER, transcript="yes", audio_seconds=0.6)) is not None      # short, but something was said
    assert _keep(answer=dict(nothing, audio_seconds=9.0)) is not None                       # long and empty: kept, the misses are here
    assert _keep(answer={"transcript": "", "action": {"action": "none"}}) is not None       # a server that gives no length: kept
    assert len(s3.put) == 6
