# -*- coding: utf-8 -*-
"""Computers tab: the signed-in person's Acenta computers (Acenta faked at hosting._request)."""

import pytest

from app.config import config
from app.services import hosted_agents as hosting
from tests.test_visibility import _bearer, no_push, people  # noqa: F401


@pytest.fixture
def acenta(monkeypatch):
    calls = []

    def fake(method, path, **kwargs):
        calls.append((method, path, kwargs))
        assert kwargs.get("base") == "/api/integrations/openagents/computers"
        return {"has_account": True, "offer": {"open": True, "price": "$5/month", "url": "https://acenta.test/computers"},
                "computers": [{"id": "c1", "name": "desk", "state": "ready", "online": True, "control": "agent",
                               "attention": None, "manage_url": "https://acenta.test/computers/c1",
                               "embed_url": "https://acenta.test/embed/computers/c1?t=acemb.x",
                               "thumbnail_url": "https://acenta.test/api/computers/c1/thumbnail?key=acemb.x",
                               "checkout_url": None, "agent": {"id": "a1", "name": "helper", "tier": "smart"}}]}

    monkeypatch.setattr(config, "ACENTA_API_URL", "https://endpoint.acenta.test")
    monkeypatch.setattr(config, "ACENTA_INTEGRATION_SECRET", "secret")
    monkeypatch.setattr(hosting, "_request", fake)
    return calls


def test_lists_the_persons_computers(client, workspace, people, acenta):
    r = client.get(f"/v1/computers?network={workspace['id']}", headers=_bearer("vic", workspace))
    data = r.json()["data"]
    assert data["available"] and data["hasAccount"]
    c = data["computers"][0]
    assert c["embedUrl"].startswith("https://acenta.test/embed/computers/c1") and c["agent"]["name"] == "helper"
    # An unverified email is not sent: Acenta would match accounts by it.
    assert acenta[0][2]["params"] == {"subject": "vic@acme.test", "email": ""}


def test_needs_a_signed_in_person(client, workspace, people, acenta):
    from tests.test_visibility import _tok
    r = client.get(f"/v1/computers?network={workspace['id']}", headers=_tok(workspace))
    assert r.json()["code"] == 401 or r.status_code == 401
    assert not acenta


def test_off_without_acenta(client, workspace, people, monkeypatch):
    monkeypatch.setattr(config, "ACENTA_API_URL", "")
    data = client.get(f"/v1/computers?network={workspace['id']}", headers=_bearer("mia", workspace)).json()["data"]
    assert data == {"available": False, "hasAccount": False, "computers": [], "offer": None}


# ---------------------------------------------------------------------------- agents

@pytest.fixture
def agent_acenta(monkeypatch, db, workspace):
    from datetime import datetime, timezone
    from app.models import User, WorkspaceMember
    from app.routers import computers as router_mod
    member = db.query(WorkspaceMember).filter_by(workspace_id=workspace["id"], agent_name="agent-alpha").one()
    member.owner_email = "mia@acme.test"
    mia = db.query(User).filter_by(email="mia@acme.test").one_or_none()  # already there with the `people` fixture
    if mia is None:
        mia = User(email="mia@acme.test", display_name="Mia")
        db.add(mia)
    mia.firebase_uid, mia.email_verified_at = "uid-mia", datetime.now(timezone.utc)
    db.commit()
    calls, relayed = [], []

    def fake(method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path.endswith("/agent-access"):
            return {"token": "acagt.c1.o.9.s", "expires_in": 3600, "api": "https://acenta.test/api/v1/computers/c1"}
        return {"has_account": True, "offer": {"open": True, "url": "https://acenta.test/computers"},
                "computers": [{"id": "c1", "name": "desk", "state": "ready", "online": True, "control": "agent",
                               "embed_url": "https://acenta.test/embed/x", "agent": None}]}

    async def relay(method, url, params, body, headers):
        relayed.append((method, url, params, body, headers))
        import httpx
        return httpx.Response(200, json={"ok": True, "url": url})

    monkeypatch.setattr(config, "ACENTA_API_URL", "https://endpoint.acenta.test")
    monkeypatch.setattr(config, "ACENTA_INTEGRATION_SECRET", "secret")
    monkeypatch.setattr(hosting, "_request", fake)
    monkeypatch.setattr(router_mod, "_relay", relay)
    router_mod._ACCESS.clear()
    return calls, relayed


def test_agent_sees_its_owners_computers(client, workspace, agent_acenta):
    calls, _ = agent_acenta
    from tests.test_visibility import _tok
    data = client.get(f"/v1/computers/agent?network={workspace['id']}&agent=agent-alpha", headers=_tok(workspace)).json()["data"]
    assert data["available"] and data["owner"] == "mia@acme.test"
    assert data["computers"][0]["id"] == "c1" and "embed_url" not in data["computers"][0] and "embedUrl" not in data["computers"][0]
    assert calls[0][2]["params"] == {"subject": "uid-mia", "email": "mia@acme.test"}


def test_agent_tool_call_is_relayed_with_scoped_access(client, workspace, agent_acenta):
    calls, relayed = agent_acenta
    from tests.test_visibility import _tok
    base = f"/v1/computers/c1/agent/browser/navigate?network={workspace['id']}&agent=agent-alpha"
    r = client.post(base, json={"url": "https://example.com"}, headers=_tok(workspace))
    assert r.status_code == 200 and r.json()["url"] == "https://acenta.test/api/v1/computers/c1/browser/navigate"
    assert relayed[0][4]["Authorization"] == "Bearer acagt.c1.o.9.s" and b"example.com" in relayed[0][3]
    assert calls[-1][2]["json"] == {"subject": "uid-mia", "email": "mia@acme.test"}
    client.post(base, json={"url": "https://example.org"}, headers=_tok(workspace))
    assert sum(1 for c in calls if c[1].endswith("/agent-access")) == 1  # access is reused
    # Only computer tools, and only for an agent with an owner.
    assert client.post(f"/v1/computers/c1/agent/control?network={workspace['id']}&agent=agent-alpha",
                       json={"holder": "person"}, headers=_tok(workspace)).status_code == 404
    assert client.delete(f"/v1/computers/c1/agent?network={workspace['id']}&agent=agent-alpha", headers=_tok(workspace)).status_code == 405
    assert client.get(f"/v1/computers/c1/agent/tabs?network={workspace['id']}&agent=nobody", headers=_tok(workspace)).status_code == 403


def test_a_teammate_cannot_use_another_persons_computer_through_their_agent(client, workspace, people, agent_acenta):
    calls, relayed = agent_acenta
    listing = f"/v1/computers/agent?network={workspace['id']}&agent=agent-alpha"
    call = f"/v1/computers/c1/agent/exec?network={workspace['id']}&agent=agent-alpha"
    # Vic is a member of the workspace, but agent-alpha is Mia's.
    assert client.get(listing, headers=_bearer("vic", workspace)).status_code == 403
    assert client.post(call, json={"command": "id"}, headers=_bearer("vic", workspace)).status_code == 403
    assert not calls and not relayed
    # Mia herself may.
    assert client.get(listing, headers=_bearer("mia", workspace)).json()["data"]["owner"] == "mia@acme.test"
