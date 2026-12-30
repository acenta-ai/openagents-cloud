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


def list_for_user(*, subject: str, email: str) -> dict:
    """The user's computers. Pass an email only once it is verified: Acenta also matches accounts
    by email, and an embed link opens that computer's screen and terminal."""
    return hosting._request("GET", "", base=_COMPUTERS_PATH, params={"subject": subject, "email": email})


def agent_access(computer_id: str, *, subject: str, email: str) -> dict:
    """A short-lived key (about an hour) for an agent to use one of this person's computers: the agent
    tools only. {"token", "expires_in", "api": "<acenta>/api/v1/computers/<id>"}."""
    return hosting._request("POST", f"/{computer_id}/agent-access", base=_COMPUTERS_PATH,
                            json={"subject": subject, "email": email})
