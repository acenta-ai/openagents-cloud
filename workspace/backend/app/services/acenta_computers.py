# -*- coding: utf-8 -*-
"""Acenta computers for the Computers tab (cloud only).

A person's Acenta computers (the ones they bought, and their agents' own computers) are
listed server to server with the same integration secret as hosted agents. Each comes
with an embed link: Acenta's own viewer page (live screen, take over, terminal) for that
one computer, signed by Acenta and valid for a few hours, which the tab frames.
"""

from app.services import hosted_agents as hosting

_COMPUTERS_PATH = "/api/integrations/openagents/computers"


def enabled() -> bool:
    return hosting.enabled()


def _who(actor: str, actor_name: str) -> dict:
    return {"actor": actor, "actor_name": actor_name} if actor else {}


def list_for_user(*, subject: str, email: str, actor: str = "", actor_name: str = "") -> dict:
    """The user's computers. Pass an email only once it is verified: Acenta also matches accounts
    by email, and an embed link opens that computer's screen and terminal.

    `actor` ("person:<email>") names who the embed links are for, so the computer can show who
    holds it; it is the viewer, who is not the owner when the computer was shared with them."""
    return hosting._request("GET", "", base=_COMPUTERS_PATH,
                            params={"subject": subject, "email": email, **_who(actor, actor_name)})


def agent_access(computer_id: str, *, subject: str, email: str, actor: str = "", actor_name: str = "") -> dict:
    """A short-lived key (about an hour) for an agent to use one of this person's computers: the agent
    tools only. {"token", "expires_in", "api": "<acenta>/api/v1/computers/<id>"}.
    `actor` ("agent:<name>") names the agent, so only one agent works on the computer at a time."""
    return hosting._request("POST", f"/{computer_id}/agent-access", base=_COMPUTERS_PATH,
                            json={"subject": subject, "email": email, **_who(actor, actor_name)})
