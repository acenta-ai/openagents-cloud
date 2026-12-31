# -*- coding: utf-8 -*-
"""
Computers tab (cloud only): the signed-in person's Acenta computers.

GET /v1/computers?network=<workspace>         The person's computers, and the ones shared with them
GET /v1/computers/{id}/shares?network=        Who a computer is shared with, and who it can be (owner)
PUT /v1/computers/{id}/shares?network=        Set who it is shared with (owner)
GET /v1/computers/agent?network=&agent=       The computers an agent may use (its owner's)
*   /v1/computers/{id}/agent/<tool>?network=&agent=   One computer tool call by that agent

The tab lists these next to the workspace's shared browser tabs. Computers belong to the
person, not the workspace: everyone sees only their own and the ones a teammate shared with
them, and an agent uses only the computers its owner can use. One person or agent operates a
computer at a time; Acenta keeps that lock and is told who each link and key is for.
"""

import threading
import time
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import repeats_machine_token, resolve_current_user
from app.database import get_db
from app.models import Node, User, WorkspaceMember, WorkspaceMembership
from app.response import ResponseCode, json_response, success_response
from app.routers.network import _resolve_workspace, _verify_workspace_access
from app.services import acenta_computers, computer_shares

router = APIRouter(prefix="/v1", tags=["Computers"])


def _holder(c: dict) -> Optional[dict]:
    """Who operates the computer now, when Acenta knows them by name."""
    h = c.get("holder") or None
    if not h or h.get("kind") not in ("person", "agent"):
        return None
    return {"kind": h["kind"], "name": h.get("name") or "", "you": bool(h.get("you"))}


def _names(db, emails) -> dict:
    emails = [e for e in emails if e]
    if not emails:
        return {}
    rows = db.execute(select(User.email, User.display_name, User.avatar_url).where(User.email.in_(emails))).all()
    return {email: {"email": email, "name": name or email.split("@")[0], "avatarUrl": avatar} for email, name, avatar in rows}


def _person(names: dict, email: str) -> dict:
    return names.get(email) or {"email": email, "name": email.split("@")[0], "avatarUrl": None}


def _format(c: dict) -> dict:
    agent = c.get("agent") or None
    return {
        "holder": _holder(c),
        "sharedBy": None,
        "sharedWith": [],
        "id": c.get("id"),
        "name": c.get("name"),
        "state": c.get("state"),
        "online": bool(c.get("online")),
        "control": c.get("control") or "agent",
        "attention": c.get("attention"),
        "manageUrl": c.get("manage_url"),
        "embedUrl": c.get("embed_url"),
        "thumbnailUrl": c.get("thumbnail_url"),
        "checkoutNeeded": bool(c.get("checkout_url")),
        "agent": {"id": agent.get("id"), "name": agent.get("name"), "tier": agent.get("tier")} if agent else None,
    }


@router.get("/computers")
def list_my_computers(
    network: str = Query(..., description="Workspace ID or slug"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    workspace = _resolve_workspace(db, network)
    if not workspace:
        return json_response(ResponseCode.NOT_FOUND, "Network not found")
    if not _verify_workspace_access(workspace, x_workspace_token, authorization):
        return json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")
    if not acenta_computers.enabled():
        return success_response({"available": False, "hasAccount": False, "computers": [], "offer": None})
    user = resolve_current_user(db, authorization) if authorization else None
    if user is None:
        return json_response(ResponseCode.UNAUTHORIZED, "Sign in to see your computers")
    email = user.email.strip().lower()
    me = {"actor": f"person:{email}", "actor_name": user.display_name or email.split("@")[0]}
    try:
        result = acenta_computers.list_for_user(subject=user.firebase_uid or email,
                                                email=email if user.email_verified_at else "", **me)
    except acenta_computers.hosting.ProviderError as error:
        return json_response(ResponseCode.BAD_REQUEST, str(error))
    offer = result.get("offer") or {}
    mine = computer_shares.by_owner(db, email)
    theirs = computer_shares.for_person(db, email)
    names = _names(db, {e for people in mine.values() for e in people} | set(theirs))
    computers = []
    for c in result.get("computers", []):
        item = _format(c)
        item["sharedWith"] = [_person(names, e) for e in mine.get(c.get("id"), [])]
        computers.append(item)
    # Computers a teammate shared with this person: listed from the teammate's account, with links
    # made out to this person. The owner's Acenta page stays the owner's.
    for owner, ids in theirs.items():
        subject, owner_email = _identity(db, owner)
        try:
            shared = acenta_computers.list_for_user(subject=subject, email=owner_email, **me)
        except acenta_computers.hosting.ProviderError:
            continue
        for c in shared.get("computers", []):
            if c.get("id") in ids:
                item = _format(c)
                item["sharedBy"], item["manageUrl"] = _person(names, owner), None
                computers.append(item)
    return success_response({
        "available": True,
        "hasAccount": bool(result.get("has_account")),
        "computers": computers,
        "offer": {"open": bool(offer.get("open")), "price": offer.get("price"), "url": offer.get("url")} if offer else None,
    })


# ---------------------------------------------------------------------------- sharing


class SharesBody(BaseModel):
    emails: list = Field(default_factory=list, max_length=computer_shares.MAX_PEOPLE)


def _owner_context(db, network, computer_id, x_workspace_token, authorization):
    """(workspace, the signed-in owner's email, error): only the computer's owner manages its sharing."""
    workspace = _resolve_workspace(db, network)
    if not workspace:
        return None, None, json_response(ResponseCode.NOT_FOUND, "Network not found")
    if not _verify_workspace_access(workspace, x_workspace_token, authorization):
        return None, None, json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")
    if not acenta_computers.enabled():
        return None, None, json_response(ResponseCode.NOT_FOUND, "Computers aren’t available in this workspace")
    user = resolve_current_user(db, authorization) if authorization else None
    if user is None:
        return None, None, json_response(ResponseCode.UNAUTHORIZED, "Sign in to share your computers")
    email = user.email.strip().lower()
    try:
        result = acenta_computers.list_for_user(subject=user.firebase_uid or email,
                                                email=email if user.email_verified_at else "")
    except acenta_computers.hosting.ProviderError as error:
        return None, None, json_response(ResponseCode.BAD_REQUEST, str(error))
    if not any(c.get("id") == computer_id for c in result.get("computers", [])):
        return None, None, json_response(ResponseCode.NOT_FOUND, "Only the owner of a computer can share it")
    return workspace, email, None


def _workspace_people(db, workspace, but: str) -> list:
    rows = db.execute(select(User.email, User.display_name, User.avatar_url)
                      .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
                      .where(WorkspaceMembership.workspace_id == workspace.id)
                      .order_by(User.display_name, User.email)).all()
    return [{"email": (email or "").strip().lower(), "name": name or (email or "").split("@")[0], "avatarUrl": avatar}
            for email, name, avatar in rows if email and email.strip().lower() != but]


@router.get("/computers/{computer_id}/shares")
def get_computer_shares(
    computer_id: str,
    network: str = Query(..., description="Workspace ID or slug"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """Who the owner shares this computer with, and the people of this workspace they can pick."""
    workspace, owner, denied = _owner_context(db, network, computer_id, x_workspace_token, authorization)
    if denied is not None:
        return denied
    shared = computer_shares.people_of(db, computer_id, owner)
    names = _names(db, shared)
    return success_response({"sharedWith": [_person(names, e) for e in shared],
                             "people": _workspace_people(db, workspace, owner)})


@router.put("/computers/{computer_id}/shares")
def set_computer_shares(
    computer_id: str,
    body: SharesBody,
    network: str = Query(..., description="Workspace ID or slug"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """Set who this computer is shared with. Each of them, and their agents, can then operate it."""
    workspace, owner, denied = _owner_context(db, network, computer_id, x_workspace_token, authorization)
    if denied is not None:
        return denied
    wanted = [str(e).strip().lower() for e in body.emails if isinstance(e, str)]
    # New people come from this workspace; someone already on the list stays even if they left it.
    allowed = {p["email"] for p in _workspace_people(db, workspace, owner)} | set(computer_shares.people_of(db, computer_id, owner))
    unknown = [e for e in wanted if e and e != owner and e not in allowed]
    if unknown:
        return json_response(ResponseCode.BAD_REQUEST, f"{unknown[0]} is not a member of this workspace")
    shared = computer_shares.set_people(db, computer_id, owner, workspace.id, wanted)
    names = _names(db, shared)
    return success_response({"sharedWith": [_person(names, e) for e in shared]})


# ---------------------------------------------------------------------------- agents
# An agent uses its owner's computers (the person who connected it) with dedicated computer tools.
# The workspace relays each call to Acenta with a short-lived key for that one computer.



# The computer tools an agent may call: method + path under /api/v1/computers/<id>.
AGENT_TOOLS = {
    ("GET", ""), ("GET", "tabs"), ("POST", "tabs/sleep"), ("GET", "screen/screenshot"), ("POST", "screen/input"),
    ("POST", "exec"), ("GET", "files"), ("PUT", "files"), ("POST", "ask"),
    *{("POST", f"browser/{tool}") for tool in ("tabs", "observe", "act", "screenshot", "navigate", "upload")},
}
_ACCESS: dict = {}  # (computer id, owner email, agent) -> (token, api, expires at)
_ACCESS_LOCK = threading.Lock()


def _agent_owner(db, workspace, x_workspace_token: Optional[str], agent: str) -> Optional[str]:
    """The email of the person who owns this agent. An agent's own connection token names its owner;
    with the shared workspace token, the agent's membership does."""
    agent = (agent or "").removeprefix("openagents:")
    node = db.execute(select(Node).where(Node.token == x_workspace_token, Node.workspace_id == workspace.id)
                      ).scalar_one_or_none() if x_workspace_token else None
    if node is not None:
        return (node.owner_email or "").strip().lower() or None
    member = db.execute(select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace.id, WorkspaceMember.agent_name == agent,
        WorkspaceMember.status != "removed")).scalar_one_or_none() if agent else None
    return (member.owner_email or "").strip().lower() or None if member else None


def _identity(db, email: str) -> tuple:
    """(subject, email for Acenta): the OpenAgents identity, and the email only once it is verified."""
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        return email, ""
    return user.firebase_uid or email, email if user.email_verified_at else ""


def _agent_actor(workspace, agent: str) -> dict:
    """How Acenta knows this agent: one agent works on a computer at a time, and the others are told its name."""
    name = (agent or "").removeprefix("openagents:")
    return {"actor": f"agent:{workspace.id}/{name}", "actor_name": name} if name else {}


def _access(computer_id: str, owner: str, subject: str, email: str, actor: Optional[dict] = None) -> tuple:
    actor = actor or {}
    key = (computer_id, owner, actor.get("actor", ""))
    now = time.time()
    with _ACCESS_LOCK:
        hit = _ACCESS.get(key)
        if hit and hit[2] - now > 300:
            return hit[0], hit[1]
    got = acenta_computers.agent_access(computer_id, subject=subject, email=email, **actor)
    with _ACCESS_LOCK:
        _ACCESS[key] = (got["token"], got["api"], now + int(got.get("expires_in") or 3600))
    return got["token"], got["api"]


async def _relay(method: str, url: str, params, body: bytes, headers: dict) -> httpx.Response:
    # Commands may run up to 10 minutes on the computer.
    async with httpx.AsyncClient(timeout=httpx.Timeout(660, connect=15)) as client:
        return await client.request(method, url, params=params, content=body or None, headers=headers)


def _agent_context(db, network, x_workspace_token, authorization, agent):
    workspace = _resolve_workspace(db, network)
    if not workspace:
        return None, None, json_response(ResponseCode.NOT_FOUND, "Network not found")
    if not _verify_workspace_access(workspace, x_workspace_token, authorization):
        return None, None, json_response(ResponseCode.UNAUTHORIZED, "Invalid workspace credentials")
    owner = _agent_owner(db, workspace, x_workspace_token, agent)
    if not owner:
        return workspace, None, json_response(ResponseCode.FORBIDDEN, "This agent has no owner, so it has no computers to use")
    # A signed-in person may act for their own agents only: being a member of the
    # workspace does not open a teammate's computers by naming the teammate's agent.
    if authorization and not repeats_machine_token(x_workspace_token, authorization):
        user = resolve_current_user(db, authorization)
        if user is None or (user.email or "").strip().lower() != owner:
            return workspace, None, json_response(ResponseCode.FORBIDDEN, "Only this agent or its owner can use its computers")
    return workspace, owner, None


def _agent_view(c: dict, shared_by: Optional[str] = None) -> dict:
    agent = c.get("agent") or None
    holder = _holder(c)
    return {"id": c.get("id"), "name": c.get("name"), "state": c.get("state"), "online": bool(c.get("online")),
            "control": c.get("control") or "agent", "attention": c.get("attention"),
            # Who operates it now, if someone does: an agent waits for another agent or a person to finish.
            "inUseBy": holder["name"] if holder and not holder["you"] else None,
            "sharedBy": shared_by,
            "notPaid": bool(c.get("checkout_url")), "ofAgent": agent.get("name") if agent else None}


@router.get("/computers/agent")
def list_agent_computers(
    network: str = Query(..., description="Workspace ID or slug"),
    agent: str = Query("", description="The calling agent's name"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """The computers this agent may use: its owner's, and the ones shared with its owner."""
    if not acenta_computers.enabled():
        return success_response({"available": False, "computers": []})
    workspace, owner, denied = _agent_context(db, network, x_workspace_token, authorization, agent)
    if denied is not None:
        return denied
    subject, email = _identity(db, owner)
    try:
        result = acenta_computers.list_for_user(subject=subject, email=email)
    except acenta_computers.hosting.ProviderError as error:
        return json_response(ResponseCode.BAD_REQUEST, str(error))
    offer = result.get("offer") or {}
    computers = [_agent_view(c) for c in result.get("computers", [])]
    for sharer, ids in computer_shares.for_person(db, owner).items():
        try:
            shared = acenta_computers.list_for_user(**dict(zip(("subject", "email"), _identity(db, sharer))))
        except acenta_computers.hosting.ProviderError:
            continue
        computers += [_agent_view(c, shared_by=sharer) for c in shared.get("computers", []) if c.get("id") in ids]
    return success_response({"available": True, "owner": owner,
                             "computers": computers,
                             "getOneUrl": offer.get("url") if offer.get("open") else None})


@router.api_route("/computers/{computer_id}/agent/{path:path}", methods=["GET", "POST", "PUT"])
@router.api_route("/computers/{computer_id}/agent", methods=["GET"])
async def agent_computer_call(
    computer_id: str,
    request: Request,
    path: str = "",
    network: str = Query(..., description="Workspace ID or slug"),
    agent: str = Query("", description="The calling agent's name"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """One computer tool call by an agent on a computer its owner can use, relayed to Acenta."""
    if (request.method, path.strip("/")) not in AGENT_TOOLS:
        return json_response(ResponseCode.NOT_FOUND, "Not a computer tool")
    if not acenta_computers.enabled():
        return json_response(ResponseCode.NOT_FOUND, "Computers aren’t available in this workspace")
    workspace, owner, denied = _agent_context(db, network, x_workspace_token, authorization, agent)
    if denied is not None:
        return denied
    # A computer a teammate shared with the agent's owner is reached through the teammate's account.
    owner = computer_shares.owner_for(db, computer_id, owner) or owner
    subject, email = _identity(db, owner)
    actor = _agent_actor(workspace, agent)
    try:
        token, api = _access(computer_id, owner, subject, email, actor)
    except acenta_computers.hosting.ProviderError as error:
        status = error.status if error.status in (402, 404) else 400
        return json_response(ResponseCode.NOT_FOUND if status == 404 else ResponseCode.BAD_REQUEST, str(error))
    query = [(k, v) for k, v in request.query_params.multi_items() if k not in ("network", "agent")]
    body = await request.body()
    try:
        upstream = await _relay(request.method, api + ("/" + path.strip("/") if path.strip("/") else ""), query, body,
                                {"Authorization": f"Bearer {token}",
                                 "Content-Type": request.headers.get("content-type", "application/json")})
    except httpx.HTTPError:
        return json_response(ResponseCode.BAD_REQUEST, "The computer could not be reached. Try again shortly.")
    if upstream.status_code == 401:
        with _ACCESS_LOCK:
            _ACCESS.pop((computer_id, owner, actor.get("actor", "")), None)
    if upstream.status_code >= 400:
        # Acenta's messages are written for the agent ("The person has taken control…"): pass them on.
        try:
            detail = upstream.json().get("detail")
        except ValueError:
            detail = None
        message = detail if isinstance(detail, str) else f"The computer returned an error ({upstream.status_code})."
        return JSONResponse(status_code=upstream.status_code, content={"code": upstream.status_code, "message": message, "data": None})
    return Response(content=upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type", "application/json"))
