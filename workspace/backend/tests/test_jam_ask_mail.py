"""The owner of a published jam is mailed what visitors asked their agent (services/jam_ask_mail)."""
import time

import pytest

from app.models import Workspace
from app.services import jam_ask_mail, jam_pings
from tests.test_jam_ask import _ask, _published
from tests.test_jam_cloud import (FakeBucket, _account, _finish, _test_accounts, cloud, no_push)  # noqa: F401


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr("app.services.email.email_configured", lambda: True)
    monkeypatch.setattr("app.services.email.send_email", lambda to, subject, body: sent.append({"to": to, "subject": subject, "body": body}) or True)
    return sent


def _later(seconds):
    return int(time.time()) + seconds


def test_the_owner_is_mailed_the_first_question_with_its_answer_then_at_most_once_a_day(client, db, cloud, no_push, monkeypatch, outbox):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    first = _ask(client, token, "How do I price a small product?").json()["data"]
    assert _finish(client, cloud.started[-1], output="Start with one flat plan.").status_code == 200

    # Too soon: the answer may not be in yet.
    assert jam_ask_mail.sweep(db) == 0 and outbox == []
    assert jam_ask_mail.sweep(db, _later(200)) == 1
    mail = outbox[0]
    assert mail["to"].endswith("@example.com") or "@" in mail["to"]
    assert "A visitor asked your agent a question" in mail["subject"]
    assert "How do I price a small product?" in mail["body"] and "Start with one flat plan." in mail["body"]
    # The link opens the owner's page on the questions, with no owner token in it.
    workspace = db.query(Workspace).filter_by(slug=network).one() if db.query(Workspace).filter_by(slug=network).count() else db.get(Workspace, network)
    assert "?questions=1" in mail["body"] and workspace.password_hash not in mail["body"]

    # More questions the same day wait for tomorrow's email, which carries all of them.
    assert _ask(client, token, "And per seat?", visitor=first["visitor"]).status_code == 200
    assert _finish(client, cloud.started[-1], output="Only when teams ask.").status_code == 200
    other = _ask(client, token, "Who wrote this?").json()["data"]
    assert other["visitor"] != first["visitor"]
    assert _finish(client, cloud.started[-1], output="Pat did.").status_code == 200
    assert jam_ask_mail.sweep(db, _later(3600)) == 0 and len(outbox) == 1
    assert jam_ask_mail.sweep(db, _later(200 + 24 * 3600 + 5)) == 1
    summary = outbox[1]
    assert "2 visitors asked your agent 2 questions" in summary["subject"]
    assert "And per seat?" in summary["body"] and "Who wrote this?" in summary["body"] and "How do I price" not in summary["body"]
    # Nothing new: nothing more is sent.
    assert jam_ask_mail.sweep(db, _later(3 * 24 * 3600)) == 0 and len(outbox) == 2


def test_no_mail_for_the_owners_own_question_or_after_the_stop_link(client, db, cloud, no_push, monkeypatch, outbox):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    # The owner tries their own page while signed in: that is not a visitor's question.
    assert _ask(client, token, "Is this working?", Authorization=f"Bearer {_account('Pat Owner')}").status_code == 200
    assert _finish(client, cloud.started[-1], output="Yes.").status_code == 200
    assert jam_ask_mail.sweep(db, _later(200)) == 0 and outbox == []

    assert _ask(client, token, "A real question").status_code == 200
    assert _finish(client, cloud.started[-1], output="A real answer.").status_code == 200
    workspace = db.query(Workspace).filter(Workspace.creator_email.isnot(None)).order_by(Workspace.created_at.desc()).first()
    stop = jam_pings.mute_token(str(workspace.id), jam_ask_mail.PERSON)
    page = client.get(f"/v1/jam/pings/mute?t={stop}")
    assert page.status_code == 200 and "visitors' questions" in page.text
    db.expire_all()
    assert jam_ask_mail.sweep(db, _later(400)) == 0 and outbox == []
    # Turned back on, the waiting question is mailed.
    assert client.get(f"/v1/jam/pings/mute?t={stop}&on=1").status_code == 200
    db.expire_all()
    assert jam_ask_mail.sweep(db, _later(400)) == 1 and "A real question" in outbox[0]["body"]


def test_a_chinese_jam_gets_a_chinese_email(client, db, cloud, no_push, monkeypatch, outbox):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    assert _ask(client, token, "海外 GEO 第一步先做什么？").status_code == 200
    assert _finish(client, cloud.started[-1], output="先做四个自检。").status_code == 200
    assert jam_ask_mail.sweep(db, _later(200)) == 1
    assert "有访客向你的智能体提问了" in outbox[0]["subject"] and "查看全部提问" in outbox[0]["body"]


def test_nothing_is_sent_when_the_switch_is_off(client, db, cloud, no_push, monkeypatch, outbox):
    data, owner, network, token = _published(client, cloud, monkeypatch)
    assert _ask(client, token, "Anyone there?").status_code == 200
    monkeypatch.setattr("app.config.config.JAM_ASK_MAIL", False)
    assert jam_ask_mail.sweep(db, _later(200)) == 0 and outbox == []


def test_an_answer_is_shown_as_plain_words_not_markdown():
    from app.services import jam_ask_mail
    items = [{"channel": "c", "visitor": "v1", "at": 1, "question": "Flat or per seat?",
              "answer": "**Short answer:** start with two tiers.\n\n- Flat plan: one price\n- See [the table](https://x.test/t)\n\n## Next\n`code`"}]
    _, body = jam_ask_mail.compose("Pricing", items, 1, "https://x.test/o", "https://x.test/m")
    assert "Short answer: start with two tiers. Flat plan: one price See the table Next code" in body
    assert "**" not in body and "##" not in body
