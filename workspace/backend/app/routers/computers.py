# -*- coding: utf-8 -*-
"""
Computers tab (cloud only): the signed-in person's Acenta computers.

GET /v1/computers?network=<workspace>         The person's computers, with an embed link each
GET /v1/computers/agent?network=&agent=       The computers an agent may use (its owner's)
*   /v1/computers/{id}/agent/<tool>?network=&agent=   One computer tool call by that agent

The tab lists these next to the workspace's shared browser tabs. Computers belong to the
person, not the workspace: everyone sees only their own, and an agent uses only its owner's.
"""

import threading
import time
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import repeats_machine_token, resolve_current_user
from app.database import get_db
from app.models import Node, User, WorkspaceMember
from app.response import ResponseCode, json_response, success_response
from app.routers.network import _resolve_workspace, _verify_workspace_access
from app.services import acenta_computers

router = APIRouter(prefix="/v1", tags=["Computers"])


def _format(c: dict) -> dict:
    agent = c.get("agent") or None
    return {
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
    try:
        result = acenta_computers.list_for_user(subject=user.firebase_uid or email,
                                                email=email if user.email_verified_at else "")
    except acenta_computers.hosting.ProviderError as error:
        return json_response(ResponseCode.BAD_REQUEST, str(error))
    offer = result.get("offer") or {}
    return success_response({
        "available": True,
        "hasAccount": bool(result.get("has_account")),
        "computers": [_format(c) for c in result.get("computers", [])],
        "offer": {"open": bool(offer.get("open")), "price": offer.get("price"), "url": offer.get("url")} if offer else None,
    })


# ---------------------------------------------------------------------------- agents
# An agent uses its owner's computers (the person who connected it) with dedicated computer tools.
# The workspace relays each call to Acenta with a short-lived key for that one computer.



# The computer tools an agent may call: method + path under /api/v1/computers/<id>.
AGENT_TOOLS = {
    ("GET", ""), ("GET", "tabs"), ("POST", "tabs/sleep"), ("GET", "screen/screenshot"), ("POST", "screen/input"),
    ("POST", "exec"), ("GET", "files"), ("PUT", "files"), ("POST", "ask"),
    *{("POST", f"browser/{tool}") for tool in ("tabs", "observe", "act", "screenshot", "navigate", "upload")},
}
_ACCESS: dict = {}  # (computer id, owner email) -> (token, api, expires at)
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


def _access(computer_id: str, owner: str, subject: str, email: str) -> tuple:
    now = time.time()
    with _ACCESS_LOCK:
        hit = _ACCESS.get((computer_id, owner))
        if hit and hit[2] - now > 300:
            return hit[0], hit[1]
    got = acenta_computers.agent_access(computer_id, subject=subject, email=email)
    with _ACCESS_LOCK:
        _ACCESS[(computer_id, owner)] = (got["token"], got["api"], now + int(got.get("expires_in") or 3600))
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


def _agent_view(c: dict) -> dict:
    agent = c.get("agent") or None
    return {"id": c.get("id"), "name": c.get("name"), "state": c.get("state"), "online": bool(c.get("online")),
            "control": c.get("control") or "agent", "attention": c.get("attention"),
            "notPaid": bool(c.get("checkout_url")), "ofAgent": agent.get("name") if agent else None}


@router.get("/computers/agent")
def list_agent_computers(
    network: str = Query(..., description="Workspace ID or slug"),
    agent: str = Query("", description="The calling agent's name"),
    db: Session = Depends(get_db),
    x_workspace_token: Optional[str] = Header(None),
    authorization: Optional[str] = Header(None),
):
    """The computers this agent may use: its owner's."""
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
    return success_response({"available": True, "owner": owner,
                             "computers": [_agent_view(c) for c in result.get("computers", [])],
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
    """One computer tool call by an agent on its owner's computer, relayed to Acenta."""
    if (request.method, path.strip("/")) not in AGENT_TOOLS:
        return json_response(ResponseCode.NOT_FOUND, "Not a computer tool")
    if not acenta_computers.enabled():
        return json_response(ResponseCode.NOT_FOUND, "Computers aren’t available in this workspace")
    workspace, owner, denied = _agent_context(db, network, x_workspace_token, authorization, agent)
    if denied is not None:
        return denied
    subject, email = _identity(db, owner)
    try:
        token, api = _access(computer_id, owner, subject, email)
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
            _ACCESS.pop((computer_id, owner), None)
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
