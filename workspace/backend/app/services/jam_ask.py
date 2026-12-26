"""Questions asked on a published jam's page, answered there by the jam's own agent.

A published jam is read-only for someone who isn't in it. Until now a visitor who wanted to ask
got a copy of the whole jam (services/jam_fork) and asked there. This is the short way: the
question goes to the jam's own cloud copy, and the answer comes back to the page the visitor is on.

What is asked this way is kept apart from the jam's conversation:

- Each message is an event of its own type (`TYPE`) on a target of its own
  (`channel/<thread>/visitor/<visitor>`). Everything that reads a jam's conversation reads
  `workspace.message.posted` on `channel/<thread>`, so none of it sees these: other visitors,
  guests, the public page, the copy's context for other people, a fork.
- The visitor reads their own exchange with the pass they were given (or their account).
- The jam's owner reads all of them (`questions`): that is what they get back for publishing.

A visitor is not a guest of the jam: there is no row for them, no place in the people list, and
no limit on how many there are. Someone with no account is a random id signed by this server;
someone signed in is their account. The free questions are counted per visitor by the cloud
copy, as for a guest (services/jam_cloud/copies.free_payer).

Nothing a visitor asks can change the page: their run's files are not kept (copies.on_event).
"""
import hashlib
import hmac
import logging
import secrets
import time
import uuid
from typing import Optional

from sqlalchemy import func, select

from app.config import config
from app.models import EventRecord, ThreadGuestLink, Workspace
from app.services import guest_links as svc

logger = logging.getLogger(__name__)

TYPE = "jam.private.message"
MAX_CHARS = 4000
HISTORY = 12   # earlier messages of this visitor the copy is shown with a new question


def enabled() -> bool:
    return bool(config.JAM_PUBLIC_ASKS and config.JAM_COPIES_ENABLED and config.WORKSPACE_SESSION_SECRET)


def _copy(db, workspace, channel):
    from app.services import jam_fork
    return jam_fork._copy(db, workspace, channel)


def available(db, workspace: Optional[Workspace], channel) -> bool:
    """A visitor may ask here: the jam is published and its agent is a cloud copy that is ready."""
    from app.services import jam_fork
    if not enabled() or not jam_fork.is_published(workspace):
        return False
    copy = _copy(db, workspace, channel)
    return copy is not None and copy.status == "ready" and bool(copy.pack_version)


# ── Who is asking ──────────────────────────────────────────────────────────

def _signature(link_id: str, visitor: str) -> str:
    key = hmac.new(config.WORKSPACE_SESSION_SECRET.encode("utf-8"), b"jam-visitor", hashlib.sha256).digest()
    return hmac.new(key, f"{link_id}\n{visitor}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def new_pass(link: ThreadGuestLink) -> str:
    """A pass for a visitor with no account: an id and this server's signature over it, for this jam only."""
    visitor = "v" + secrets.token_hex(8)
    return f"{visitor}.{_signature(link.id, visitor)}"


def _from_pass(link: ThreadGuestLink, value: Optional[str]) -> Optional[str]:
    visitor, _, signature = (value or "").strip().partition(".")
    if not visitor or len(visitor) > 40 or not signature:
        return None
    return visitor if hmac.compare_digest(signature, _signature(link.id, visitor)) else None


def visitor_for(db, link: ThreadGuestLink, visitor_pass: Optional[str], authorization: Optional[str]) -> Optional[dict]:
    """{"id", "email", "name"} of whoever is asking: their account when signed in (the same on every
    device), else the pass their browser keeps. None for someone new with no account."""
    from app.access import resolve_current_user
    user = resolve_current_user(db, authorization) if authorization else None
    if user is not None and user.email:
        return {"id": "u" + hashlib.sha256(f"{link.id}\n{user.id}".encode("utf-8")).hexdigest()[:16],
                "email": user.email.strip().lower(), "name": user.display_name or user.email.split("@")[0]}
    visitor = _from_pass(link, visitor_pass)
    return {"id": visitor, "email": None, "name": "Visitor"} if visitor else None


def target_for(channel_name: str, visitor: str) -> str:
    return f"channel/{channel_name}/visitor/{visitor}"


def room_of(db, run) -> Optional[str]:
    """Where a run's messages go when it answers a visitor's question, else None (the jam's thread)."""
    if run is None or run.kind != "request" or not run.trigger_event_id:
        return None
    asked = db.get(EventRecord, run.trigger_event_id)
    return asked.target if asked is not None and asked.type == TYPE else None


# ── Writing and reading ────────────────────────────────────────────────────

def say(db, copy, target: str, content: str, *, message_type: str = "chat", metadata: Optional[dict] = None,
        attachments: Optional[list] = None) -> EventRecord:
    """A message from the copy to one visitor. Stored as it is: it wakes nobody and is delivered to nobody."""
    payload = {"content": content, "message_type": message_type, "sender_type": "agent", "sender_name": copy.agent_name}
    if attachments:
        payload["attachments"] = attachments
    record = EventRecord(id=str(uuid.uuid4()), network_id=copy.workspace_id, type=TYPE, source=f"openagents:{copy.agent_name}",
                         target=target, payload=payload, metadata_=dict(metadata or {}), timestamp=int(time.time() * 1000), visibility="direct")
    db.add(record)
    db.commit()
    return record


def _serialize(record: EventRecord, channel_name: str) -> dict:
    """In the shape of a jam message, so the page shows it with what it already has."""
    out = svc.serialize_event(record)
    out["type"], out["target"] = "workspace.message.posted", f"channel/{channel_name}"
    out["metadata"]["jam_private"] = True
    follow = (record.metadata_ or {}).get("jam_followups")
    if follow is not None:   # questions to tap under this answer, or "pending" while they are written (jam_examples)
        out["metadata"]["jam_followups"] = follow
    return out


def _mine(copy_or_workspace_id: str, channel_name: str, visitor: str):
    return select(EventRecord).where(EventRecord.network_id == str(copy_or_workspace_id), EventRecord.type == TYPE,
                                     EventRecord.target == target_for(channel_name, visitor))


def _busy(db, copy, visitor: str) -> bool:
    """This visitor has a question the copy hasn't finished with."""
    from app.services.jam_cloud.models import JamCopyRun
    from app.services.jam_cloud import copies
    waiting = db.execute(select(JamCopyRun.trigger_event_id).where(
        JamCopyRun.copy_id == copy.id, JamCopyRun.kind == "request", JamCopyRun.state.notin_(copies.FINAL))).scalars().all()
    if not waiting:
        return False
    return bool(db.execute(select(func.count()).select_from(EventRecord).where(
        EventRecord.id.in_(waiting), EventRecord.type == TYPE, EventRecord.target == target_for(copy.channel_name, visitor))).scalar())


def _free(db, copy, visitor: Optional[dict]) -> Optional[dict]:
    """Free questions someone with no account has here ({"limit", "left"}); None for an account (it has its own)."""
    from app.services.jam_cloud.models import JamCopyRun
    from app.services.jam_cloud import copies
    if visitor is not None and visitor.get("email"):
        return None
    limit = max(0, config.JAM_GUEST_FREE_QUESTIONS)
    if visitor is None:
        return {"limit": limit, "left": limit}
    used = db.execute(select(func.count()).select_from(JamCopyRun).where(
        JamCopyRun.kind == "request", JamCopyRun.state != "refused", JamCopyRun.copy_id == copy.id,
        JamCopyRun.payer_email == copies._free_key({"metadata": {"guest": {"id": visitor["id"]}}}))).scalar() or 0
    return {"limit": limit, "left": max(0, limit - used)}


def history(db, copy, target: str, before_id: Optional[str]) -> list:
    """This visitor's earlier questions and the answers, oldest first, for the copy's context."""
    rows = db.execute(select(EventRecord).where(EventRecord.network_id == copy.workspace_id, EventRecord.type == TYPE,
                                                EventRecord.target == target)
                      .order_by(EventRecord.timestamp.desc(), EventRecord.id.desc()).limit(HISTORY * 4)).scalars().all()
    out = []
    for record in rows:
        payload = record.payload or {}
        text = (payload.get("content") or "").strip()
        if record.id == before_id or (payload.get("message_type") or "chat") != "chat" or not text:
            continue
        mine = (record.source or "") == f"openagents:{copy.agent_name}"
        out.append({"sender": copy.agent_name if mine else "The visitor", "kind": "agent_self" if mine else "person", "text": text[:4000]})
        if len(out) >= HISTORY:
            break
    return list(reversed(out))


READ_ONLY_RULE = ("[This question comes from a visitor to the published page and is answered to them alone. Answer from what is "
                  "on the page and what you were given. Do not create, change or delete files: nothing written in this request is kept.]")


def ask(db, token: str, content: str, visitor_pass: Optional[str], authorization: Optional[str], client_key: Optional[str] = None,
        how: Optional[str] = None) -> dict:
    """Take a visitor's question and hand it to the jam's copy. Returns the stored question, the
    visitor's pass (new for someone new) and what they have left."""
    from app.services.jam_cloud import copies
    link, workspace, channel = svc.live_link(db, token, authorization)
    if not available(db, workspace, channel):
        raise svc.LinkError(409, "This jam's agent can't take questions here right now.", data={"publicAsk": False})
    if (link.approval_mode or "none") == "off":
        raise svc.LinkError(403, f"{link.owner_name or 'The owner'} doesn't let visitors ask the agent.")
    text = (content or "").strip()
    if not text:
        raise svc.LinkError(400, "Message is empty")
    if len(text) > MAX_CHARS:
        raise svc.LinkError(400, f"Questions are limited to {MAX_CHARS} characters")
    copy = _copy(db, workspace, channel)
    visitor = visitor_for(db, link, visitor_pass, authorization)
    issued = None
    if visitor is None:
        issued = new_pass(link)
        visitor = {"id": issued.partition(".")[0], "email": None, "name": "Visitor"}
    target = target_for(channel.name, visitor["id"])
    key = (client_key or "").strip()[:128]
    if key:
        again = db.execute(_mine(workspace.id, channel.name, visitor["id"]).order_by(EventRecord.timestamp.desc()).limit(20)).scalars().all()
        for record in again:
            if (record.metadata_ or {}).get("client_key") == key:   # a retry of a question already taken
                return {"message": _serialize(record, channel.name), "visitor": issued, "free": _free(db, copy, visitor), "busy": _busy(db, copy, visitor["id"])}
    if _busy(db, copy, visitor["id"]):
        raise svc.LinkError(409, "Wait for the answer to your last question, then ask the next one.", data={"busy": True})
    if not svc._take_budget(db, ThreadGuestLink, link.id, svc.LINK_POSTS_PER_HOUR):
        db.rollback()
        raise svc.LinkError(429, "A lot of people are asking right now. Try again in a while.")
    record = EventRecord(
        id=str(uuid.uuid4()), network_id=str(workspace.id), type=TYPE, source=f"human:{svc.guest_address(visitor['id'])}", target=target,
        payload={"content": text, "message_type": "chat", "sender_type": "human", "sender_name": visitor["name"], "sender_display_name": visitor["name"]},
        metadata_={"guest": {"id": visitor["id"], "name": visitor["name"]}, "guest_link_id": link.id, **({"client_key": key} if key else {})},
        timestamp=int(time.time() * 1000), visibility="direct")
    if visitor["email"]:
        signature = copies._payer_signature(record.id, visitor["email"])
        if signature:   # the account that asked pays once its free questions are used (copies.payer_of)
            record.metadata_["jam_payer"] = {"email": visitor["email"], "sig": signature}
    event = {"id": record.id, "source": record.source, "target": record.target, "payload": dict(record.payload), "metadata": dict(record.metadata_)}
    try:
        payer = copies.payer_for_question(db, copy, event)
    except copies.CopyError as e:
        db.rollback()
        from app.services import jam_analytics
        jam_analytics.ask_limit_reached(db, workspace, authorization, signed_in=bool(visitor["email"]))
        raise svc.LinkError(e.status, e.message, data={"freeSpent": True, "signedIn": bool(visitor["email"])})
    db.add(record)
    db.commit()
    copies.start_question(db, workspace, copy, event, payer, text)
    free = _free(db, copy, visitor)
    from app.services import jam_analytics
    nth = db.execute(select(func.count()).select_from(EventRecord).where(
        EventRecord.network_id == str(workspace.id), EventRecord.type == TYPE, EventRecord.target == target, EventRecord.source.like("human:%"))).scalar() or 1
    jam_analytics.visitor_asked(db, workspace, authorization, nth=nth, how=how, free_left=free["left"] if free else None)
    return {"message": _serialize(record, channel.name), "visitor": issued, "free": free, "busy": True}


def messages(db, token: str, visitor_pass: Optional[str], authorization: Optional[str], after: Optional[str] = None, limit: int = 200) -> dict:
    """A visitor's own exchange with the jam's agent, oldest first."""
    link, workspace, channel = svc.live_link(db, token, authorization)
    copy = _copy(db, workspace, channel)
    on = available(db, workspace, channel)
    visitor = visitor_for(db, link, visitor_pass, authorization)
    if visitor is None or copy is None:
        return {"messages": [], "busy": False, "available": on, "free": _free(db, copy, None) if copy is not None else None}
    query = _mine(workspace.id, channel.name, visitor["id"])
    if after:
        anchor = db.get(EventRecord, after)
        if anchor is not None and anchor.target == target_for(channel.name, visitor["id"]):
            query = query.where((EventRecord.timestamp > anchor.timestamp) | ((EventRecord.timestamp == anchor.timestamp) & (EventRecord.id > anchor.id)))
    rows = db.execute(query.order_by(EventRecord.timestamp, EventRecord.id).limit(max(1, min(int(limit or 200), 200)))).scalars().all()
    return {"messages": [_serialize(r, channel.name) for r in rows], "busy": _busy(db, copy, visitor["id"]), "available": on,
            "free": _free(db, copy, visitor)}


def questions(db, workspace: Workspace, channel, limit: int = 100) -> dict:
    """For the jam's owner: what visitors asked and what the agent answered, newest first."""
    prefix = f"channel/{channel.name}/visitor/"
    base = (EventRecord.network_id == str(workspace.id), EventRecord.type == TYPE, EventRecord.target.like(prefix + "%"))
    asked = (*base, EventRecord.source.like("human:%"))
    total = db.execute(select(func.count()).select_from(EventRecord).where(*asked)).scalar() or 0
    visitors = db.execute(select(func.count(func.distinct(EventRecord.target))).where(*asked)).scalar() or 0
    limit = max(1, min(int(limit or 100), 200))
    recent = db.execute(select(EventRecord).where(*asked).order_by(EventRecord.timestamp.desc(), EventRecord.id.desc()).limit(limit)).scalars().all()
    out = []
    if recent:
        targets = {r.target for r in recent}
        oldest = min(r.timestamp or 0 for r in recent)
        replies = db.execute(select(EventRecord).where(*base, EventRecord.target.in_(targets), EventRecord.source.like("openagents:%"),
                                                       EventRecord.timestamp >= oldest).order_by(EventRecord.timestamp, EventRecord.id)).scalars().all()
        answers = [r for r in replies if ((r.payload or {}).get("message_type") or "chat") == "chat"]
        # Each visitor's questions in order: a question's answer is the first reply after it and before their next one.
        by_target = {}
        for r in sorted(recent, key=lambda r: (r.timestamp or 0, r.id)):
            by_target.setdefault(r.target, []).append(r)
        answer_of = {}
        for target, asked_rows in by_target.items():
            theirs = [a for a in answers if a.target == target]
            for at, row in enumerate(asked_rows):
                until = asked_rows[at + 1].timestamp if at + 1 < len(asked_rows) else None
                found = next((a for a in theirs if (a.timestamp or 0) >= (row.timestamp or 0) and (until is None or (a.timestamp or 0) < until)), None)
                answer_of[row.id] = found
        for r in recent:
            answer = answer_of.get(r.id)
            visitor = r.target[len(prefix):]
            out.append({"id": r.id, "visitor": visitor[:6], "signedIn": visitor.startswith("u"),
                        "question": ((r.payload or {}).get("content") or "")[:MAX_CHARS], "at": r.timestamp,
                        "answer": (((answer.payload or {}).get("content") or "") if answer is not None else None),
                        "answeredAt": answer.timestamp if answer is not None else None})
    return {"total": total, "visitors": visitors, "questions": out}
