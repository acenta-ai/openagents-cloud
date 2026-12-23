"""Example questions on a published jam: written by a model, replaceable by the owner (services/jam_examples)."""
import pytest

from app.services import jam_examples
from tests.test_jam_ask import _published
from tests.test_jam_cloud import _ready, _test_accounts, _token, cloud, no_push  # noqa: F401

WRITTEN = ["Why a flat plan first?", "What went wrong most often?", "How do I price my own product?"]


@pytest.fixture
def model(monkeypatch):
    """The model is on and answers with WRITTEN; background work runs in place. `asked` holds what it was given."""
    asked = []
    monkeypatch.setattr("app.config.config.JAM_ASK_EXAMPLES_API_KEY", "test-key")
    monkeypatch.setattr("app.config.config.JAM_ASK_EXAMPLES_BASE_URL", "https://model.test/v1")

    def ask(owner, title, source):
        asked.append({"owner": owner, "title": title, "source": source})
        if isinstance(ask.answer, Exception):
            raise ask.answer
        return list(ask.answer)
    ask.answer = WRITTEN
    monkeypatch.setattr(jam_examples, "_ask_model", ask)
    monkeypatch.setattr(jam_examples, "_spawn", lambda work: work())
    monkeypatch.setattr("app.database.SessionLocal", lambda: _Session.current)
    return type("Model", (), {"asked": asked, "ask": staticmethod(ask)})()


class _Session:
    current = None


@pytest.fixture(autouse=True)
def _same_database(db):
    """Background work reads the test's database; closing its session must not close the test's."""
    class Shared:
        def __getattr__(self, name):
            return (lambda: None) if name == "close" else getattr(db, name)
    _Session.current = Shared()


def _page(client, token):
    return client.get(f"/v1/guest-links/public/{token}").json()["data"]


def _owner(client, owner, network):
    return client.get(f"/v1/jam/fork-setting?network={network}", headers=owner)


def test_questions_are_written_when_a_jam_is_published_and_shown_on_its_page(client, db, cloud, no_push, model, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    assert len(model.asked) == 1
    given = model.asked[0]
    assert given["owner"] == "Alex" and "Build me a landing page." in given["source"]
    assert "A private aside." not in given["source"]            # only what the jam shows
    assert _page(client, token)["askExamples"] == WRITTEN
    assert len(model.asked) == 1                                 # written once, not on every visit
    state = client.post(f"/v1/jam/publish?network={network}", json={"on": True}, headers=owner).json()["data"]
    assert state["askExamples"] == {"questions": WRITTEN, "custom": False, "generated": WRITTEN, "canWrite": True}


def test_the_owner_overwrites_them_and_goes_back(client, db, cloud, no_push, model, monkeypatch):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    mine = ["  What would you   do first? ", "Is this for me?", ""]
    r = client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": mine}, headers=owner)
    assert r.status_code == 200 and r.json()["data"] == {"questions": ["What would you do first?", "Is this for me?"], "custom": True, "generated": WRITTEN, "canWrite": True}
    assert _page(client, token)["askExamples"] == ["What would you do first?", "Is this for me?"]
    # New ones can be written without losing the owner's own; theirs stay on the page.
    model.ask.answer = ["A newer question?", "Another one?", "And a third?"]
    r = client.post(f"/v1/jam/ask-examples/write?network={network}", headers=owner)
    assert r.status_code == 200 and r.json()["data"]["generated"] == ["A newer question?", "Another one?", "And a third?"] and r.json()["data"]["custom"] is True
    assert _page(client, token)["askExamples"] == ["What would you do first?", "Is this for me?"]
    # An empty list: back to the written ones.
    r = client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": []}, headers=owner)
    assert r.json()["data"]["custom"] is False and _page(client, token)["askExamples"] == ["A newer question?", "Another one?", "And a third?"]
    # Limits, and the owner alone.
    assert client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": ["a?", "b?", "c?", "d?", "e?"]}, headers=owner).status_code == 400
    assert client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": ["x" * 141]}, headers=owner).status_code == 400
    assert client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": ["Mine?"]}).json()["code"] != 0
    assert client.post(f"/v1/jam/ask-examples/write?network={network}").json()["code"] != 0
    assert _page(client, token)["askExamples"] == ["A newer question?", "Another one?", "And a third?"]


def test_a_jam_published_before_gets_them_on_its_first_visit_and_a_failure_waits(client, db, cloud, no_push, model, monkeypatch):
    model.ask.answer = RuntimeError("model down")
    data, owner, network, token = _published(client, cloud, monkeypatch)
    assert len(model.asked) == 1 and _page(client, token)["askExamples"] == []     # the page keeps its general questions
    assert len(model.asked) == 1                                                    # and does not ask again on every visit
    model.ask.answer = WRITTEN
    monkeypatch.setattr(jam_examples, "RETRY_SECONDS", 0)
    assert _page(client, token)["askExamples"] in ([], WRITTEN)                     # this visit starts the writing
    assert _page(client, token)["askExamples"] == WRITTEN and len(model.asked) == 2
    # The owner asking for new ones while the model is down is told so; what is there stays.
    model.ask.answer = RuntimeError("model down")
    assert client.post(f"/v1/jam/ask-examples/write?network={network}", headers=owner).status_code == 502
    assert _page(client, token)["askExamples"] == WRITTEN


def test_nothing_is_written_for_a_private_jam_or_with_no_model(client, db, cloud, no_push, model, monkeypatch):
    data, owner, network = _ready(client, cloud)
    assert _page(client, _token(data["jam"]))["askExamples"] == [] and model.asked == []
    monkeypatch.setattr("app.config.config.JAM_ASK_EXAMPLES", False)
    data, owner, network, token = _published(client, cloud, monkeypatch)
    assert _page(client, token)["askExamples"] == [] and model.asked == []
    assert client.post(f"/v1/jam/ask-examples/write?network={network}", headers=owner).status_code == 409
    # The owner's own questions need no model.
    assert client.put(f"/v1/jam/ask-examples?network={network}", json={"questions": ["Mine?"]}, headers=owner).json()["data"]["canWrite"] is False
    assert _page(client, token)["askExamples"] == ["Mine?"]


def test_only_a_short_list_of_short_questions_is_used():
    assert jam_examples.clean(["  One?\n ", "One?", 7, "x" * 141, "“Two?”", "Three?", "Four?", "Five?"]) == ["One?", "Two?", "Three?", "Four?"]
    assert jam_examples.clean("not a list") == []
