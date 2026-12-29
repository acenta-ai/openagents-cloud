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
