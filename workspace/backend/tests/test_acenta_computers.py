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
    # …and Acenta is told who the links are for, so the computer can show who holds it.
    assert acenta[0][2]["params"] == {"subject": "vic@acme.test", "email": "", "actor": "person:vic@acme.test", "actor_name": "Vic"}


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
    assert calls[-1][2]["json"] == {"subject": "uid-mia", "email": "mia@acme.test",
                                    "actor": f"agent:{workspace['id']}/agent-alpha", "actor_name": "agent-alpha"}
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


# ---------------------------------------------------------------------------- sharing

@pytest.fixture
def adams_computer(monkeypatch, db, workspace, people):
    """Adam owns the computer c1; nobody else has one. Mia owns agent-alpha."""
    from app.models import WorkspaceMember
    from app.routers import computers as router_mod
    from app.services import computer_shares
    member = db.query(WorkspaceMember).filter_by(workspace_id=workspace["id"], agent_name="agent-alpha").one()
    member.owner_email = "mia@acme.test"
    db.commit()
    calls, relayed = [], []

    def fake(method, path, **kwargs):
        calls.append((method, path, kwargs))
        who = kwargs.get("params") or kwargs.get("json") or {}
        owns = who.get("subject") == "adam@acme.test"
        if path.endswith("/agent-access"):
            if not owns:
                raise hosting.ProviderError("No computer of this person has that id.", status=404)
            return {"token": "acagt.c1.o.9.s", "expires_in": 3600, "api": "https://acenta.test/api/v1/computers/c1"}
        computers = [{"id": "c1", "name": "desk", "state": "ready", "online": True, "control": "person",
                      "holder": {"kind": "person", "name": "Adam", "you": who.get("actor") == "person:adam@acme.test"},
                      "manage_url": "https://acenta.test/computers/c1",
                      "embed_url": "https://acenta.test/embed/c1?t=for-" + who.get("actor", ""), "agent": None}]
        return {"has_account": owns, "offer": {"open": True, "url": "https://acenta.test/computers"},
                "computers": computers if owns else []}

    async def relay(method, url, params, body, headers):
        relayed.append((method, url, params, body, headers))
        import httpx
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(config, "ACENTA_API_URL", "https://endpoint.acenta.test")
    monkeypatch.setattr(config, "ACENTA_INTEGRATION_SECRET", "secret")
    monkeypatch.setattr(hosting, "_request", fake)
    monkeypatch.setattr(router_mod, "_relay", relay)
    router_mod._ACCESS.clear()
    computer_shares._ensured = False
    return calls, relayed


def _computers(client, workspace, who):
    return client.get(f"/v1/computers?network={workspace['id']}", headers=_bearer(who, workspace)).json()["data"]["computers"]


def test_owner_shares_a_computer_with_a_teammate(client, workspace, adams_computer):
    net = f"?network={workspace['id']}"
    assert _computers(client, workspace, "mia") == []
    # The owner sees the people of the workspace to pick from, without themselves.
    got = client.get(f"/v1/computers/c1/shares{net}", headers=_bearer("adam", workspace)).json()["data"]
    assert got["sharedWith"] == [] and {p["email"] for p in got["people"]} >= {"mia@acme.test", "vic@acme.test"}
    assert "adam@acme.test" not in {p["email"] for p in got["people"]}
    put = client.put(f"/v1/computers/c1/shares{net}", json={"emails": ["mia@acme.test"]}, headers=_bearer("adam", workspace))
    assert [p["email"] for p in put.json()["data"]["sharedWith"]] == ["mia@acme.test"]

    # The owner's card lists who it is shared with; Mia now has it, marked with whose it is.
    own = _computers(client, workspace, "adam")[0]
    assert [p["name"] for p in own["sharedWith"]] == ["Mia"] and own["sharedBy"] is None and own["holder"]["you"] is True
    shared = _computers(client, workspace, "mia")
    assert len(shared) == 1 and shared[0]["id"] == "c1" and shared[0]["sharedBy"]["name"] == "Adam"
    # Her link is made out to her, the owner's Acenta page is not hers, and she sees that Adam holds it.
    assert shared[0]["embedUrl"].endswith("for-person:mia@acme.test") and shared[0]["manageUrl"] is None
    assert shared[0]["holder"] == {"kind": "person", "name": "Adam", "you": False}
    # Someone it is not shared with still has nothing.
    assert _computers(client, workspace, "vic") == []

    # Taking it back.
    client.put(f"/v1/computers/c1/shares{net}", json={"emails": []}, headers=_bearer("adam", workspace))
    assert _computers(client, workspace, "mia") == []


def test_only_the_owner_shares_and_only_with_workspace_people(client, workspace, adams_computer):
    net = f"?network={workspace['id']}"
    # Mia does not own it: she can neither read nor change its sharing, also once it is shared with her.
    assert client.put(f"/v1/computers/c1/shares{net}", json={"emails": ["vic@acme.test"]}, headers=_bearer("mia", workspace)).json()["code"] == 404
    client.put(f"/v1/computers/c1/shares{net}", json={"emails": ["mia@acme.test"]}, headers=_bearer("adam", workspace))
    assert client.put(f"/v1/computers/c1/shares{net}", json={"emails": ["vic@acme.test"]}, headers=_bearer("mia", workspace)).json()["code"] == 404
    assert client.get(f"/v1/computers/c1/shares{net}", headers=_bearer("mia", workspace)).json()["code"] == 404
    # Not with someone outside the workspace, and not without signing in.
    out = client.put(f"/v1/computers/c1/shares{net}", json={"emails": ["stranger@else.test"]}, headers=_bearer("adam", workspace))
    assert out.json()["code"] == 400 and "not a member" in out.json()["message"]
    from tests.test_visibility import _tok
    assert client.put(f"/v1/computers/c1/shares{net}", json={"emails": []}, headers=_tok(workspace)).json()["code"] == 401


def test_agents_of_the_person_it_is_shared_with_can_use_it(client, workspace, adams_computer):
    calls, relayed = adams_computer
    from tests.test_visibility import _tok
    listing = f"/v1/computers/agent?network={workspace['id']}&agent=agent-alpha"
    call = f"/v1/computers/c1/agent/browser/navigate?network={workspace['id']}&agent=agent-alpha"
    # Before sharing, Mia's agent has no computers and cannot reach Adam's.
    assert client.get(listing, headers=_tok(workspace)).json()["data"]["computers"] == []
    assert client.post(call, json={"url": "https://example.com"}, headers=_tok(workspace)).status_code in (400, 404)
    assert not relayed
    client.put(f"/v1/computers/c1/shares?network={workspace['id']}", json={"emails": ["mia@acme.test"]}, headers=_bearer("adam", workspace))
    # After: it is listed with whose it is and who is using it, and calls go through Adam's account under the agent's name.
    listed = client.get(listing, headers=_tok(workspace)).json()["data"]["computers"]
    assert [(c["id"], c["sharedBy"], c["inUseBy"]) for c in listed] == [("c1", "adam@acme.test", "Adam")]
    assert client.post(call, json={"url": "https://example.com"}, headers=_tok(workspace)).status_code == 200
    assert len(relayed) == 1
    assert calls[-1][2]["json"]["subject"] == "adam@acme.test" and calls[-1][2]["json"]["actor_name"] == "agent-alpha"
    # Taken back: the next call is refused although a key was already made.
    client.put(f"/v1/computers/c1/shares?network={workspace['id']}", json={"emails": []}, headers=_bearer("adam", workspace))
    assert client.post(call, json={"url": "https://example.com"}, headers=_tok(workspace)).status_code in (400, 404)
    assert len(relayed) == 1
