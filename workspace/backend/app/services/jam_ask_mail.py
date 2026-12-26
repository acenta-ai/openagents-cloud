"""Telling a jam's owner that visitors asked their agent (hosted).

A visitor's question on a published jam is private to the visitor and the jam's owner
(services/jam_ask). The owner used to learn of it only by opening their jam. Now they get an
email at the address they signed in with:

- the first one a couple of minutes after a question, so it carries the agent's answer too;
- after that at most one a day per jam, with what was asked since the last one.

Nothing is sent for the owner's own questions, to an owner with no account, or once the owner
used the "stop" link at the foot of the email (the same switch as for mentions, under its own
name). What was sent is kept in the jam workspace's settings (`openagents_share.ask_mail`):
`sent` (when the last email went out) and `told` (the time of the newest question in it). No table.

`sweep` runs from the backend's timer loop on every node; a row lock on the jam's workspace
makes sure one node sends each email.
"""
import hashlib
import html
import logging
import re
import time
from typing import List, Optional

from sqlalchemy import func, select

from app.models import Channel, EventRecord, ThreadGuestLink, User, Workspace
from app.services import guest_links as svc

logger = logging.getLogger(__name__)

PERSON = "asks"                 # the name this email is muted under (jam_pings mute list)
EVERY_SECONDS = 24 * 3600       # at most one email per jam in this long
SETTLE_SECONDS = 120            # wait this long after the newest question: its answer is in by then
LOOK_BACK_SECONDS = 48 * 3600   # questions older than this are never mailed
SHOWN = 3                       # questions written out in one email
_CJK = re.compile(r"[㐀-鿿]")


def enabled() -> bool:
    import app.config as app_config
    from app.services import jam_ask
    from app.services.email import email_configured
    return bool(app_config.config.JAM_ASK_MAIL and jam_ask.enabled() and email_configured())


def _state(workspace) -> dict:
    share = (workspace.settings or {}).get("openagents_share") or {}
    kept = share.get("ask_mail") or {}
    return {"sent": int(kept.get("sent") or 0), "told": int(kept.get("told") or 0)}


def _owner_ids(db, workspace, link_ids: List[str]) -> set:
    """The visitor ids the owner's own account has on this jam's links (jam_ask.visitor_for)."""
    email = (workspace.creator_email or "").strip().lower()
    user = db.execute(select(User).where(func.lower(User.email) == email)).scalars().first() if email else None
    if user is None:
        return set()
    return {"u" + hashlib.sha256(f"{link_id}\n{user.id}".encode("utf-8")).hexdigest()[:16] for link_id in link_ids}


def pending(db, workspace, after_ms: int) -> List[dict]:
    """Visitors' questions newer than `after_ms`, oldest first, each with the agent's answer when
    there is one: [{channel, title, visitor, question, answer, at}]. The owner's own are left out."""
    from app.services import jam_ask
    rows = db.execute(select(EventRecord).where(
        EventRecord.network_id == str(workspace.id), EventRecord.type == jam_ask.TYPE, EventRecord.target.like("channel/%/visitor/%"),
        EventRecord.timestamp > after_ms).order_by(EventRecord.timestamp, EventRecord.id).limit(400)).scalars().all()
    link_ids = [l for (l,) in db.execute(select(ThreadGuestLink.id).where(ThreadGuestLink.workspace_id == str(workspace.id))).all()]
    own = _owner_ids(db, workspace, link_ids)
    out, last = [], {}
    for row in rows:
        _, channel, _, visitor = (row.target.split("/", 3) + ["", "", ""])[:4]
        if visitor in own:
            continue
        payload = row.payload or {}
        text = (payload.get("content") or "").strip()
        if (row.source or "").startswith("human:"):
            item = {"channel": channel, "visitor": visitor, "question": text, "answer": None, "at": row.timestamp or 0}
            out.append(item)
            last[row.target] = item
        elif (payload.get("message_type") or "chat") == "chat" and text and row.target in last and last[row.target]["answer"] is None:
            last[row.target]["answer"] = text
    return out


def _owner_page(workspace, channel_name: str) -> str:
    """The owner's page with the visitors' questions open. No owner token: the owner signs in."""
    return svc.owner_url(workspace, channel_name).split("?", 1)[0] + "?questions=1"


def _plain(text: str) -> str:
    """An answer is written in Markdown; the email shows it as plain words."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", text, flags=re.M)
    return re.sub(r"(\*\*|__|`|\*(?=\S)|(?<=\S)\*)", "", text)


def _clip(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def compose(title: str, items: List[dict], visitors: int, url: str, mute_url: str) -> tuple:
    """(subject, html) of one email. In Chinese when the jam's title or the questions are."""
    chinese = bool(_CJK.search(title + " ".join(i["question"] for i in items[:SHOWN])))
    count = len(items)
    if chinese:
        subject = f"有访客向你的智能体提问了：“{_clip(title, 40)}”" if count == 1 else f"{visitors} 位访客向你的智能体问了 {count} 个问题：“{_clip(title, 40)}”"
        heading = "一位访客向你的智能体提了一个问题" if count == 1 else f"{visitors} 位访客向你的智能体问了 {count} 个问题"
        answered, waiting, more = "智能体的回答", "智能体还在回答。", f"还有 {count - SHOWN} 个问题，打开页面查看。"
        button, why, stop = "查看全部提问", "你收到这封邮件，是因为有访客在你发布的 Jam 页面上向你的智能体提问。提问只有你和提问者能看到。每个 Jam 每天最多一封。", "不再接收这个 Jam 的提问邮件"
    else:
        subject = f"A visitor asked your agent a question on “{_clip(title, 60)}”" if count == 1 else f"{visitors} visitor{'s' if visitors != 1 else ''} asked your agent {count} questions on “{_clip(title, 60)}”"
        heading = "A visitor asked your agent a question" if count == 1 else f"{visitors} visitor{'s' if visitors != 1 else ''} asked your agent {count} questions"
        answered, waiting, more = "Your agent answered", "Your agent is still answering.", f"{count - SHOWN} more question{'s' if count - SHOWN != 1 else ''} on the page."
        button, why, stop = "See all questions", ("You get this because visitors asked your agent on a jam you published. Only you and the person who asked can see "
                                                 "a question. At most one email a day per jam."), "Stop these emails for this jam"
    blocks = []
    for item in items[:SHOWN]:
        answer = (f'<div style="margin:6px 0 0;font-size:12px;color:#71717a">{html.escape(answered)}</div>'
                  f'<div style="font-size:13.5px;line-height:1.6;color:#3f3f46">{html.escape(_clip(_plain(item["answer"]), 320))}</div>') if item["answer"] else \
                 f'<div style="margin:6px 0 0;font-size:12px;color:#a1a1aa">{html.escape(waiting)}</div>'
        blocks.append(f'<div style="margin:0 0 14px;padding:12px 14px;border-left:3px solid #7c3aed;background:#faf9ff">'
                      f'<div style="font-size:14.5px;line-height:1.6;font-weight:600">{html.escape(_clip(item["question"], 400))}</div>{answer}</div>')
    if count > SHOWN:
        blocks.append(f'<p style="margin:0 0 14px;font-size:13px;color:#52525b">{html.escape(more)}</p>')
    body = f"""\
<div style="font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;max-width:540px;margin:0 auto;padding:32px 24px;color:#18181b">
  <h2 style="margin:0 0 6px;font-size:18px">{html.escape(heading)}</h2>
  <p style="margin:0 0 18px;font-size:13px;color:#71717a">{html.escape(_clip(title, 120))}</p>
  {''.join(blocks)}
  <a href="{html.escape(url)}"
     style="display:inline-block;background:#6d28d9;color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;padding:10px 20px;border-radius:8px">
    {html.escape(button)}</a>
  <p style="margin:24px 0 0;font-size:12px;color:#a1a1aa;line-height:1.6">
    {html.escape(why)}
    <a href="{html.escape(mute_url)}" style="color:#71717a">{html.escape(stop)}</a>.</p>
</div>"""
    return subject, body


def due(state: dict, items: List[dict], now: int) -> bool:
    """There is something to tell, the newest question has had time to be answered, and the
    owner was not mailed about this jam in the last day."""
    if not items or now - state["sent"] < EVERY_SECONDS:
        return False
    return now - max(i["at"] for i in items) // 1000 >= SETTLE_SECONDS


def tell(db, workspace_id: str, now: Optional[int] = None) -> bool:
    """Mail one jam's owner what was asked since the last email, when it is due. True when sent."""
    import app.config as app_config
    from app.services import jam_analytics, jam_pings
    from app.services.email import send_email
    now = int(now or time.time())
    workspace = db.execute(select(Workspace).where(Workspace.id == workspace_id).with_for_update()).scalars().first()
    email = (getattr(workspace, "creator_email", None) or "").strip().lower()
    if workspace is None or not email or jam_analytics._internal(email) or jam_pings.is_muted(workspace, PERSON):
        db.rollback()
        return False
    state = _state(workspace)
    items = pending(db, workspace, max(state["told"], (now - LOOK_BACK_SECONDS) * 1000))
    if not due(state, items, now):
        db.rollback()
        return False
    channel_name = items[-1]["channel"]
    channel = db.execute(select(Channel).where(Channel.workspace_id == str(workspace.id), Channel.name == channel_name)).scalars().first()
    title = (getattr(channel, "title", None) or workspace.name or "your jam")
    mute_url = f"{app_config.config.PUBLIC_API_BASE.rstrip('/')}/v1/jam/pings/mute?t={jam_pings.mute_token(str(workspace.id), PERSON)}"
    subject, body = compose(title, items, len({i["visitor"] for i in items}), _owner_page(workspace, channel_name), mute_url)
    svc._set_share_flag(db, workspace, ask_mail={"sent": now, "told": max(i["at"] for i in items)})
    db.commit()   # recorded first: an email that fails is not sent twice by the next node
    sent = bool(send_email(email, subject, body))
    jam_analytics.owner_told(workspace, questions=len(items), visitors=len({i["visitor"] for i in items}), sent=sent)
    return sent


def sweep(db, now: Optional[int] = None) -> int:
    """Every jam with a recent visitor question: mail its owner when due. Returns how many were sent."""
    from app.services import jam_ask
    if not enabled():
        return 0
    now = int(now or time.time())
    # Only a published jam takes visitors' questions. Looking per jam keeps each lookup on the
    # events table's (workspace, type, time) index; one search across all workspaces does not
    # finish there.
    from app.services.jam_cloud.models import JamPublished
    since = (now - LOOK_BACK_SECONDS) * 1000
    ids = []
    for (workspace_id,) in db.execute(select(JamPublished.workspace_id)).all():
        asked = db.execute(select(EventRecord.id).where(
            EventRecord.network_id == str(workspace_id), EventRecord.type == jam_ask.TYPE,
            EventRecord.timestamp > since).limit(1)).first()
        if asked:
            ids.append(str(workspace_id))
    sent = 0
    for workspace_id in ids:
        try:
            sent += 1 if tell(db, workspace_id, now) else 0
        except Exception:
            db.rollback()
            logger.exception("jam ask mail: workspace %s", workspace_id)
    return sent


def sweep_blocking() -> int:
    """`sweep` with a session of its own, for the timer loop. Never raises."""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        return sweep(db)
    except Exception:
        logger.exception("jam ask mail: sweep failed")
        return 0
    finally:
        db.close()
