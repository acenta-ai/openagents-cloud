# -*- coding: utf-8 -*-
"""Sharing a computer with a teammate (cloud only).

A computer belongs to one person. Its owner can share it with other people of the
workspace. There is one level: a person it is shared with, and their agents, can open
and operate it like the owner. They cannot share it further, and the owner's Acenta page
(billing, deleting, the agent instruction) stays the owner's.

The shares live in their own table, made on first use where computers are switched on,
so a server without computers never gets it.
"""
import logging
from datetime import datetime, timezone
from typing import Iterable, List, Optional

from sqlalchemy import Column, DateTime, Index, Text, select

from app.database import Base

logger = logging.getLogger(__name__)
MAX_PEOPLE = 50


def _now():
    return datetime.now(timezone.utc)


class ComputerShare(Base):
    __tablename__ = "computer_shares"

    computer_id = Column(Text, primary_key=True)
    shared_with = Column(Text, primary_key=True)   # email, lower case
    owner_email = Column(Text, nullable=False)     # the computer's owner, who shared it
    workspace_id = Column(Text, nullable=False)    # where it was shared (the person was picked from its people)
    created_at = Column(DateTime(timezone=True), default=_now)

    __table_args__ = (Index("idx_computer_shares_person", "shared_with"),)


_ensured = False


def _ready(db) -> bool:
    global _ensured
    if _ensured:
        return True
    from app.services import acenta_computers
    if not acenta_computers.enabled():
        return False
    try:
        Base.metadata.create_all(bind=db.get_bind(), tables=[ComputerShare.__table__], checkfirst=True)
    except Exception:  # raced with another node: the table exists now
        logger.info("computer shares: table already being created elsewhere")
    _ensured = True
    return True


def _norm(email: Optional[str]) -> str:
    return (email or "").strip().lower()


def people_of(db, computer_id: str, owner: str) -> List[str]:
    """Who this owner shared this computer with."""
    if not _ready(db):
        return []
    rows = db.execute(select(ComputerShare.shared_with).where(
        ComputerShare.computer_id == computer_id, ComputerShare.owner_email == _norm(owner))
        .order_by(ComputerShare.created_at)).scalars().all()
    return list(rows)


def by_owner(db, owner: str) -> dict:
    """{computer id: [emails]} for everything this owner shares."""
    if not _ready(db):
        return {}
    out: dict = {}
    for computer_id, email in db.execute(select(ComputerShare.computer_id, ComputerShare.shared_with).where(
            ComputerShare.owner_email == _norm(owner)).order_by(ComputerShare.created_at)).all():
        out.setdefault(computer_id, []).append(email)
    return out


def for_person(db, email: str) -> dict:
    """{owner email: {computer ids}} shared with this person."""
    if not _ready(db) or not _norm(email):
        return {}
    out: dict = {}
    for computer_id, owner in db.execute(select(ComputerShare.computer_id, ComputerShare.owner_email).where(
            ComputerShare.shared_with == _norm(email))).all():
        out.setdefault(owner, set()).add(computer_id)
    return out


def owner_for(db, computer_id: str, person: str) -> Optional[str]:
    """The owner who shared this computer with this person, else None."""
    if not _ready(db) or not _norm(person):
        return None
    return db.execute(select(ComputerShare.owner_email).where(
        ComputerShare.computer_id == computer_id, ComputerShare.shared_with == _norm(person))).scalars().first()


def set_people(db, computer_id: str, owner: str, workspace_id: str, emails: Iterable[str]) -> List[str]:
    """Make the list of people this computer is shared with exactly `emails`."""
    if not _ready(db):
        return []
    owner = _norm(owner)
    wanted = []
    for email in emails:
        email = _norm(email)
        if email and email != owner and email not in wanted:
            wanted.append(email)
    rows = db.execute(select(ComputerShare).where(
        ComputerShare.computer_id == computer_id, ComputerShare.owner_email == owner)).scalars().all()
    have = {row.shared_with: row for row in rows}
    for email, row in have.items():
        if email not in wanted:
            db.delete(row)
    for email in wanted:
        if email not in have:
            db.add(ComputerShare(computer_id=computer_id, shared_with=email, owner_email=owner, workspace_id=str(workspace_id)))
    db.commit()
    return wanted
