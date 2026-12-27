"""Routing decisions kept for evaluating the routing model: off by default, one record per decision."""
import asyncio
import json
from unittest.mock import MagicMock

import pytest

from app.services import routing_records as rr
from tests.test_llm_router import _make_event, _mock_openai_response, _run, classifier_clients  # noqa: F401
from tests.test_response_mode import multi_agent_workspace, router_workspace  # noqa: F401
from app.mods.workspace_mod import _route_with_llm


class _S3:
    def __init__(self):
        self.put = []

    def put_object(self, **kw):
        self.put.append(kw)


@pytest.fixture
def s3(monkeypatch):
    store = _S3()
    monkeypatch.setenv("ROUTING_RECORD_BUCKET", "bucket-1")
    monkeypatch.delenv("ROUTING_RECORD_ONLY", raising=False)
    monkeypatch.delenv("ROUTING_RECORD_PREFIX", raising=False)
    monkeypatch.setattr(rr, "_client", store)
    return store


def _records(store):
    return [(p["Key"], json.loads(p["Body"])) for p in store.put]


def test_nothing_is_kept_unless_a_bucket_is_set(monkeypatch):
    monkeypatch.delenv("ROUTING_RECORD_BUCKET", raising=False)
    store = _S3(); monkeypatch.setattr(rr, "_client", store)
    rec = rr.start("human_message", workspace="ws")
    rr.note(prompt="p")
    assert rec is None and rr.finish(rec, {"targets": []}) is None and store.put == []


def test_a_record_has_prompt_context_attempts_and_decision(s3):
    rec = rr.start("human_message", workspace="ws-1", channel="ch", event_id="e1", sender="human:sam@example.com", account="sam@example.com")
    rr.note(prompt="PROMPT", context={"candidates": ["a"]})
    rr.attempt(client="dedicated", model="m", provider="openai", raw="garbage", ms=12.3)
    rr.attempt_error("invalid")
    rr.attempt(client="backup", model="b", provider="openai", raw="next:a", ms=40)
    key = rr.finish(rec, {"targets": ["a"]})
    assert key.startswith("routing/human_message/") and key.endswith(".json")
    (k, kept), = _records(s3)
    assert k == key and s3.put[0]["ACL"] == "private" and s3.put[0]["Bucket"] == "bucket-1"
    assert kept["prompt"] == "PROMPT" and kept["context"] == {"candidates": ["a"]}
    assert [a["error"] for a in kept["attempts"]] == ["invalid", None]
    assert kept["attempts"][1]["raw"] == "next:a" and kept["decision"] == {"targets": ["a"]}
    assert kept["account"] == "sam@example.com" and kept["workspace"] == "ws-1" and "_t0" not in kept
    assert rr.finish(rec, {"targets": []}) is None and len(s3.put) == 1     # a decision is stored once


def test_only_listed_accounts_when_a_list_is_set(s3, monkeypatch):
    monkeypatch.setenv("ROUTING_RECORD_ONLY", "Sam@example.com")
    assert rr.finish(rr.start("human_message", account="lee@example.com"), {}) is None
    assert rr.finish(rr.start("agent_message", account=None), {}) is None
    assert rr.finish(rr.start("human_message", account="sam@example.com"), {}) is not None
    assert len(s3.put) == 1


def test_a_bucket_failure_never_reaches_the_caller(s3, monkeypatch):
    class Broken:
        def put_object(self, **kw):
            raise RuntimeError("bucket down")
    monkeypatch.setattr(rr, "_client", Broken())
    assert rr.finish(rr.start("completion"), {"action": "stop"}) is not None


def test_message_routing_is_recorded_with_its_prompt_and_model_answer(s3, db, multi_agent_workspace, classifier_clients):  # noqa: F811
    primary, _, _, _ = classifier_clients
    primary.chat.completions.create.return_value = _mock_openai_response("next:agent-worker")
    event = _make_event("human:user@example.com", "channel/session-test", "Please open the page")
    assert _run(_route_with_llm(multi_agent_workspace["channel"], event, db, multi_agent_workspace["workspace"],
                                allow_human_stop=True)) == ["agent-worker"]
    (key, kept), = _records(s3)
    assert key.startswith("routing/human_message/")
    assert "Please open the page" in kept["prompt"] and kept["context"]["content"] == "Please open the page"
    assert "agent-worker" in kept["context"]["candidates"]
    assert kept["attempts"] == [{"client": "dedicated", "model": "dedicated-model", "provider": "openai",
                                 "raw": "next:agent-worker", "error": None, "ms": kept["attempts"][0]["ms"]}]
    assert kept["decision"]["targets"] == ["agent-worker"] and kept["decision"]["routing_decision"] == "assign"
    assert kept["account"] == "user@example.com" and kept["event_id"] == event.id


def test_backup_after_an_invalid_dedicated_answer_is_recorded(s3, db, multi_agent_workspace, classifier_clients):  # noqa: F811
    primary, backup, _, _ = classifier_clients
    primary.chat.completions.create.return_value = _mock_openai_response("next:nobody")
    event = _make_event("openagents:agent-master", "channel/session-test", "Done, please review")
    assert _run(_route_with_llm(multi_agent_workspace["channel"], event, db, multi_agent_workspace["workspace"])) == ["agent-worker"]
    (key, kept), = _records(s3)
    assert key.startswith("routing/agent_message/") and kept["account"] is None
    assert [(a["client"], a["raw"], a["error"]) for a in kept["attempts"]] == [
        ("dedicated", "next:nobody", "invalid"), ("backup", "next:agent-worker", None)]


def test_completion_decision_is_recorded_with_the_model_context(s3, monkeypatch):
    from app.config import config
    from app.services import completion_routing as routing
    monkeypatch.setattr(config, "ROUTER_LLM_ENABLED", True)
    monkeypatch.setattr(config, "MESSAGE_ROUTER_MODEL", "")
    monkeypatch.setattr("app.mods.workspace_mod._get_router_api_key", lambda: "test")
    model = MagicMock(); model.with_options.return_value = model
    model.chat.completions.create.return_value = _mock_openai_response('{"action":"stop","human_input_required":false,"reason":"done"}')
    monkeypatch.setattr("app.mods.workspace_mod._get_llm_client", lambda: (model, "openai"))
    monkeypatch.setattr("app.mods.workspace_mod._get_router_model", lambda: "general-model")
    rec = rr.start("completion", workspace="ws", account="sam@example.com")
    decision = asyncio.run(routing.decide({"request": {"content": "Review"}}))
    rr.finish(rec, {"action": decision["action"]})
    (key, kept), = _records(s3)
    assert key.startswith("routing/completion/") and kept["context"] == {"request": {"content": "Review"}}
    assert kept["prompt"].endswith(json.dumps({"request": {"content": "Review"}}))
    assert kept["attempts"][0]["raw"].startswith('{"action":"stop"') and kept["decision"] == {"action": "stop"}
