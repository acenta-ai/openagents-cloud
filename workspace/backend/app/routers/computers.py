# -*- coding: utf-8 -*-
"""
Computers tab (cloud only): the signed-in person's Acenta computers.

GET /v1/computers?network=<workspace>   The person's computers, with an embed link each

The tab lists these next to the workspace's shared browser tabs. Computers belong to the
person, not the workspace: everyone sees only their own.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.access import resolve_current_user
from app.database import get_db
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
