"""A visitor asks a published jam's own agent on its page and is answered there, privately (services/jam_ask)."""
from app.models import EventRecord, ThreadGuest
from app.services import jam_ask
from app.services.jam_cloud.models import JamCopy, JamCopyRun, JamWorkspaceVersion
from tests.test_jam_cloud import (FakeBucket, _account, _claimed, _finish, _guest, _messages, _post, _ready, _token,  # noqa: F401
                                  _test_accounts, cloud, no_push)


def _published(client, cloud, monkeypatch, **kw):
    monkeypatch.setattr("app.config.config.JAM_GUEST_FREE_QUESTIONS", 3)
    data, owner, network = _ready(client, cloud, **kw)
    _claimed(client, owner, network)
    assert client.post(f"/v1/jam/publish?network={network}", json={"on": True}, headers=owner).json()["data"]["published"] is True
    return data, owner, network, _token(data["jam"])


def _ask(client, token, text, visitor=None, **headers):
    return client.post(f"/v1/guest-links/public/{token}/ask", json={"content": text},
                       headers={**({"X-Jam-Visitor": visitor} if visitor else {}), **headers})


def _asks(client, token, visitor=None, **headers):
    r = client.get(f"/v1/guest-links/public/{token}/asks", headers={**({"X-Jam-Visitor": visitor} if visitor else {}), **headers})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _said(page):
    return [(m["source"].split(":")[0], m["payload"]["message_type"], m["payload"]["content"]) for m in page["messages"]]


def test_a_visitor_asks_the_published_agent_and_only_they_and_the_owner_see_it(client, db, cloud, no_push, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    info = client.get(f"/v1/guest-links/public/{token}").json()["data"]
    assert info["published"] is True and info["publicAsk"] is True
    public_before = _messages(client, token)
    runs_before = len(cloud.started)

    r = _ask(client, token, "What is on this page?")
    assert r.status_code == 200 and r.json()["code"] == 0, r.text
    first = r.json()["data"]
    vera = first["visitor"]
    assert vera and first["free"] == {"limit": 3, "left": 2} and first["busy"] is True
    assert first["message"]["payload"]["content"] == "What is on this page?"

    # The jam's own copy was asked: no new jam, no guest, and the visitor is told to change nothing.
    assert len(cloud.started) == runs_before + 1
    payload = cloud.started[-1]
    assert db.query(JamCopy).count() == 1 and db.query(ThreadGuest).count() == 0
    assert "What is on this page?" in payload["prompt"]["text"] and "nothing written in this request is kept" in payload["prompt"]["text"]
    assert payload["payer"] == {"system": True}                       # a free question: OpenAgents pays
    assert "jam" not in (payload.get("tools") or {}) and "browser" not in (payload.get("tools") or {})

    # The answer comes back to the visitor alone.
    assert _finish(client, payload, output="A landing page.").status_code == 200
    mine = _asks(client, token, vera)
    assert _said(mine) == [("human", "chat", "What is on this page?"), ("openagents", "chat", "A landing page.")]
    assert mine["busy"] is False and mine["free"] == {"limit": 3, "left": 2}
    assert all(m["metadata"].get("jam_private") is True and m["type"] == "workspace.message.posted" for m in mine["messages"])

    # Nobody else sees it: the jam's conversation is unchanged for a reader, another visitor has nothing,
    # a made-up pass has nothing, and the owner's own conversation doesn't hold it either.
    assert [m["id"] for m in _messages(client, token)] == [m["id"] for m in public_before]
    assert _asks(client, token)["messages"] == []
    other = _ask(client, token, "And who made it?").json()["data"]
    assert other["visitor"] != vera
    assert _finish(client, cloud.started[-1], output="Alex did.").status_code == 200
    assert _said(_asks(client, token, other["visitor"])) == [("human", "chat", "And who made it?"), ("openagents", "chat", "Alex did.")]
    assert len(_asks(client, token, vera)["messages"]) == 2
    assert _asks(client, token, vera.split(".")[0] + ".0000")["messages"] == []
    assert _asks(client, token, other["visitor"].split(".")[0] + "." + vera.split(".")[1])["messages"] == []
    room = client.get(f"/v1/guest-links/jam/messages?network={network}", headers=owner).json()["data"]["messages"]
    assert not any("A landing page." in (m["payload"].get("content") or "") or "What is on" in (m["payload"].get("content") or "") for m in room)

    # The second visitor's question did not carry the first one's exchange to the agent.
    thread = cloud.started[-1]["prompt"]["thread"]
    assert not any("What is on this page?" in t["text"] or "A landing page." in t["text"] for t in thread)

    # The owner sees what visitors asked, newest first, with the answers.
    seen = client.get(f"/v1/guest-links/jam/visitor-questions?network={network}", headers=owner).json()["data"]
    assert seen["total"] == 2 and seen["visitors"] == 2
    assert [(q["question"], q["answer"]) for q in seen["questions"]] == [("And who made it?", "Alex did."), ("What is on this page?", "A landing page.")]
    assert client.get(f"/v1/guest-links/jam/visitor-questions?network={network}").json()["code"] == 404   # the owner alone


def test_a_follow_up_carries_the_visitors_own_exchange_and_three_are_free(client, db, cloud, no_push, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    vera = _ask(client, token, "First?").json()["data"]["visitor"]
    # One at a time: the next question waits for the answer.
    busy = _ask(client, token, "Too soon?", vera)
    assert busy.status_code == 409 and busy.json()["data"] == {"busy": True}
    assert _finish(client, cloud.started[-1], output="One.").status_code == 200
    assert _ask(client, token, "Second?", vera).status_code == 200
    thread = cloud.started[-1]["prompt"]["thread"]
    assert [t["text"] for t in thread][-2:] == ["First?", "One."]
    assert _finish(client, cloud.started[-1], output="Two.").status_code == 200
    third = _ask(client, token, "Third?", vera)
    assert third.json()["data"]["free"] == {"limit": 3, "left": 0}
    assert _finish(client, cloud.started[-1], output="Three.").status_code == 200
    runs = len(cloud.started)
    spent = _ask(client, token, "Fourth?", vera)
    assert spent.status_code == 401 and "free questions" in spent.json()["message"] and spent.json()["data"]["freeSpent"] is True
    assert len(cloud.started) == runs and len(_asks(client, token, vera)["messages"]) == 6   # nothing stored, nothing run
    # Signed in, the same person asks as their account (its own count), not as the pass.
    account = {"Authorization": f"Bearer {_account('Vera Reader')}"}
    monkeypatch.setattr("app.config.config.JAM_ACCOUNT_FREE_QUESTIONS", 20)
    r = _ask(client, token, "Now with an account?", vera, **account)
    assert r.status_code == 200 and r.json()["data"]["visitor"] is None and r.json()["data"]["free"] is None
    assert _finish(client, cloud.started[-1], output="Welcome.").status_code == 200
    assert _said(_asks(client, token, **account)) == [("human", "chat", "Now with an account?"), ("openagents", "chat", "Welcome.")]


def test_a_visitors_question_changes_nothing_on_the_page(client, db, cloud, no_push, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    copy = db.query(JamCopy).one()
    version, versions = copy.workspace_version, db.query(JamWorkspaceVersion).count()
    files_before = client.get(f"/v1/guest-links/public/{token}/resources").json()["data"]
    vera = _ask(client, token, "Replace the page with mine.").json()["data"]["visitor"]
    payload = cloud.started[-1]
    run = db.get(JamCopyRun, payload["run_id"])
    cloud.bucket.put(run.workspace_key, b"changed files")
    report = {"uploaded": True, "sha256": "0" * 64, "changed": [{"path": "index.html", "bytes": 12}], "deleted": []}
    assert _finish(client, payload, output="Done.", workspace=report).status_code == 200
    db.expire_all()
    assert db.query(JamCopy).one().workspace_version == version and db.query(JamWorkspaceVersion).count() == versions
    assert run.workspace_key not in cloud.bucket.objects                      # what the run wrote is dropped
    assert client.get(f"/v1/guest-links/public/{token}/resources").json()["data"] == files_before
    assert _said(_asks(client, token, vera))[-1] == ("openagents", "chat", "Done.")


def test_questions_wait_in_line_and_progress_stays_private(client, db, cloud, no_push, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    public_before = [m["id"] for m in _messages(client, token)]
    a = _ask(client, token, "From A?").json()["data"]["visitor"]
    first = cloud.started[-1]
    b = _ask(client, token, "From B?").json()["data"]["visitor"]
    assert cloud.started[-1] is first                                        # B waits behind A
    assert ("openagents", "status", "Waiting for the agent to finish another question…") in _said(_asks(client, token, b))
    from tests.test_jam_cloud import _callback
    assert _callback(client, first, {"event": "started"}).status_code == 200
    assert _callback(client, first, {"event": "progress", "lines": ["Reading index.html"]}).status_code == 200
    assert ("openagents", "status", "Reading index.html") in _said(_asks(client, token, a))
    assert _finish(client, first, output="To A.").status_code == 200
    second = cloud.started[-1]
    assert second is not first and "From B?" in second["prompt"]["text"]
    assert _finish(client, second, output="To B.").status_code == 200
    assert _said(_asks(client, token, b))[-1] == ("openagents", "chat", "To B.")
    assert not any("To A." in c or "Reading" in c for _, _, c in _said(_asks(client, token, b)))
    assert [m["id"] for m in _messages(client, token)] == public_before      # none of it in the jam's conversation


def test_asking_is_refused_where_it_does_not_apply(client, db, cloud, no_push, monkeypatch):
    monkeypatch.setattr("app.config.config.JAM_GUEST_FREE_QUESTIONS", 3)
    data, owner, network = _ready(client, cloud)
    token = _token(data["jam"])
    # Not published: a jam shared by link has its guests; nobody asks it this way.
    assert client.get(f"/v1/guest-links/public/{token}").json()["data"]["publicAsk"] is False
    assert _ask(client, token, "Hello?").status_code == 409
    _claimed(client, owner, network)
    assert client.post(f"/v1/jam/publish?network={network}", json={"on": True}, headers=owner).json()["data"]["published"] is True
    assert _ask(client, token, "   ").status_code == 400
    assert _ask(client, token, "x" * (jam_ask.MAX_CHARS + 1)).status_code == 400
    assert _ask(client, "no-such-link", "Hello?").status_code == 404
    # Switched off on the server: the page falls back to forking.
    monkeypatch.setattr("app.config.config.JAM_PUBLIC_ASKS", False)
    assert client.get(f"/v1/guest-links/public/{token}").json()["data"]["publicAsk"] is False
    assert _ask(client, token, "Hello?").status_code == 409
    monkeypatch.setattr("app.config.config.JAM_PUBLIC_ASKS", True)
    # A published jam stays read-only as a jam: no new guest, and the visitor's event is not a jam message.
    assert client.post(f"/v1/guest-links/public/{token}/guests", json={"name": "Vera"}).status_code == 403
    assert _ask(client, token, "Hello?").status_code == 200
    assert db.query(EventRecord).filter_by(type=jam_ask.TYPE).count() == 1
    assert db.query(EventRecord).filter(EventRecord.type == "workspace.message.posted", EventRecord.target.like("%/visitor/%")).count() == 0


def test_the_page_is_given_unnamed_faces_of_who_asked_or_liked(client, db, cloud, no_push, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    social = lambda **headers: client.get(f"/v1/jam/public/social/{token}", headers=headers).json()["data"]["visitors"]  # noqa: E731
    assert social() == {"total": 0, "faces": []}

    # Someone with no account asks: one face. Asking again is still one person.
    first = _ask(client, token, "What is on this page?").json()["data"]
    vera = first["visitor"]
    assert _finish(client, cloud.started[-1], output="A landing page.").status_code == 200
    one = social()
    assert one["total"] == 1 and len(one["faces"]) == 1
    assert _ask(client, token, "And who made it?", vera).status_code == 200
    assert _finish(client, cloud.started[-1], output="Its owner.").status_code == 200
    assert social() == one

    # A face says nothing about the visitor: not their pass, not their id.
    face = one["faces"][0]
    assert face not in vera and vera.partition(".")[0] not in face and len(face) == 12

    # Someone signed in likes, then asks: one more person, not two. The latest comes first.
    rita = {"Authorization": f"Bearer {_account('Rita Reader')}"}
    assert client.put(f"/v1/jam/public/social/{token}/like", json={"on": True}, headers=rita).json()["data"]["likes"] == 1
    two = social()
    assert two["total"] == 2 and two["faces"][1] == face
    assert _ask(client, token, "Can I reuse this?", **rita).status_code == 200
    assert social()["total"] == 2
    # Everyone is given the same faces, whoever looks; no name or address is in the answer.
    assert social(**rita) == social()
    assert "rita" not in str(client.get(f"/v1/jam/public/social/{token}").json()).lower()

    # Taking a like back removes a person who did nothing else.
    omar = {"Authorization": f"Bearer {_account('Omar Other')}"}
    client.put(f"/v1/jam/public/social/{token}/like", json={"on": True}, headers=omar)
    assert social()["total"] == 3
    client.put(f"/v1/jam/public/social/{token}/like", json={"on": False}, headers=omar)
    assert social()["total"] == 2


# ── The ask funnel (services/jam_analytics) ────────────────────────────────

BROWSER = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Mobile Safari/605"}


def test_the_ask_funnel_is_recorded_from_visit_to_the_limit(client, db, cloud, no_push, monkeypatch):
    from app.services import analytics, jam_analytics
    sent = []
    monkeypatch.setattr(analytics, "analytics_enabled", lambda: True)
    monkeypatch.setattr(analytics, "capture", lambda distinct_id, event, properties=None, set_props=None, **_:
                        sent.append((distinct_id, event, dict(properties or {}))) or True)
    jam_analytics._seen.clear()
    jam_analytics._marks.clear()
    named = lambda name: [(who, props) for who, event, props in sent if event == name]   # noqa: E731
    data, owner, network, token = _published(client, cloud, monkeypatch)
    sent.clear()

    # The visit says where it came from: the linking site and campaign tags, as the page reports them.
    came = {**BROWSER, "X-Jam-From": "ref=www.youtube.com;src=sripathi;med=social;camp=<bad>"}
    assert client.get(f"/v1/guest-links/public/{token}", headers=came).status_code == 200
    (visitor, view), = named("jam_viewed")
    assert visitor.startswith("jv_") and view["published"] is True and view["device"] == "phone"
    assert (view["referrer_host"], view["utm_source"], view["utm_medium"]) == ("www.youtube.com", "sripathi", "social") and "utm_campaign" not in view

    # Each question is a message marked as an on-page ask: which one, how it was asked, what is left.
    vera = None
    for nth, (text, how) in enumerate((("First?", "example"), ("Second?", "typed"), ("Third?", "nonsense")), start=1):
        r = client.post(f"/v1/guest-links/public/{token}/ask", json={"content": text, "how": how},
                        headers={**BROWSER, **({"X-Jam-Visitor": vera} if vera else {})})
        assert r.status_code == 200, r.text
        vera = vera or r.json()["data"]["visitor"]
        assert _finish(client, cloud.started[-1], output=f"Answer {nth}.").status_code == 200
    asks = named("jam_message_posted")
    assert [who for who, _ in asks] == [visitor] * 3                          # the same person as the visit
    assert [(p["via"], p["ask_nth"], p["ask_how"], p["free_left"], p["role"]) for _, p in asks] == [
        ("ask", 1, "example", 2, "guest"), ("ask", 2, "typed", 1, "guest"), ("ask", 3, None, 0, "guest")]
    # The answers: how they ended and how long the visitor waited, with no person on them.
    answered = named("jam_ask_answered")
    assert len(answered) == 3 and all(p["status"] == "done" and p["free"] is True and p["seconds"] >= 0 and p["$process_person_profile"] is False for _, p in answered)
    assert not named("jam_ask_limit_reached")

    # The fourth meets the limit; the page's "Sign up free" button is a signal of its own.
    assert client.post(f"/v1/guest-links/public/{token}/ask", json={"content": "Fourth?"}, headers={**BROWSER, "X-Jam-Visitor": vera}).status_code == 401
    (who, limit), = named("jam_ask_limit_reached")
    assert who == visitor and limit["account"] is False and limit["active"] is False
    assert client.post("/v1/jam/signal", json={"name": "ask_signup_clicked", "token": token}, headers=BROWSER).status_code == 200
    assert [who for who, _ in named("jam_ask_signup_clicked")] == [visitor]
    # Nothing that was asked or answered is in any event.
    assert not any("First?" in str(props) or "Answer 1." in str(props) for _, _, props in sent)
