"""Inviting relatives to a family tree."""

import re
import secrets
from urllib.parse import quote

from accounts import create_person
from db import get_db

RELATIONSHIPS = {
    "grandparent": "Grandparent",
    "parent": "Parent",
    "aunt-uncle": "Aunt or uncle",
    "sibling": "Brother or sister",
    "cousin": "Cousin",
    "other": "Someone else",
}


class InviteError(Exception):
    """Something the person can fix, shown on the Family page."""


def _clean_contact(contact):
    """An email address or phone number, or an error."""
    contact = contact.strip()
    if "@" in contact and "." in contact.split("@")[-1]:
        return contact.lower()
    digits = re.sub(r"\D", "", contact)
    if 7 <= len(digits) <= 15:
        return contact
    raise InviteError("Enter an email address or a phone number.")


def create_invite(family_id, inviter_id, name, relationship, contact, on_tree=()):
    """Add someone to the tree as a pending member. Returns their person id.

    If they're already drawn on the tree (on_tree), the invite is for that person,
    so when they join they take their own place instead of arriving as a stranger.
    """
    parts = name.split()
    if len(parts) < 2:
        raise InviteError("Enter their first and last name, so their account links up when they join.")
    first, last = parts[0], " ".join(parts[1:])
    contact = _clean_contact(contact)
    relationship = relationship if relationship in RELATIONSHIPS else "other"

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """SELECT m.role, p.first_name FROM members m JOIN people p ON p.id = m.person_id
               WHERE m.family_id = %s AND lower(p.first_name) = lower(%s) AND lower(p.last_name) = lower(%s)""",
            (family_id, first, last))
        existing = cur.fetchone()
        if existing:
            if existing["role"] == "pending":
                raise InviteError(f"{existing['first_name']} has already been invited.")
            raise InviteError(f"{existing['first_name']} is already in this tree.")

        cur.execute(
            """SELECT p.id FROM people p LEFT JOIN users u ON u.person_id = p.id
               WHERE p.id = ANY(%s) AND u.id IS NULL
                 AND lower(p.first_name) = lower(%s) AND lower(p.last_name) = lower(%s)
               ORDER BY p.born NULLS LAST LIMIT 1""",
            (list(on_tree), first, last))
        on_the_tree = cur.fetchone()
        if on_the_tree:
            person_id = on_the_tree["id"]
        else:
            person_id = create_person(cur, first, last)
        cur.execute(
            """INSERT INTO members (family_id, person_id, role, position, invited_by, invited_at,
                                    invited_contact, invited_relationship, invite_token)
               VALUES (%s, %s, 'pending', 1000, %s, now(), %s, %s, %s)""",
            (family_id, person_id, inviter_id, contact, relationship, secrets.token_urlsafe(16)))
    conn.commit()
    return person_id


def get_invite(family_id, person_id, viewer_id, join_url):
    """A pending invite the viewer sent, with ready-made email and text links.
    join_url is this site's join page, like https://example.com/join."""
    with get_db().cursor() as cur:
        cur.execute(
            """SELECT m.*, p.first_name, p.last_name, f.name AS family_name, f.invite_code
               FROM members m
               JOIN people p ON p.id = m.person_id
               JOIN families f ON f.id = m.family_id
               WHERE m.family_id = %s AND m.person_id = %s AND m.role = 'pending' AND m.invited_by = %s""",
            (family_id, person_id, viewer_id))
        invite = cur.fetchone()
    if not invite:
        return None

    # the link is just for them: it saves their spot on the tree
    link = f"{join_url}?code={quote(invite['invite_code'])}&invite={quote(invite['invite_token'] or '')}"
    message = (f"Hi {invite['first_name']}, I added you to {invite['family_name']} on Branch Spoken, "
               f"where our family keeps the stories we tell about each other. "
               f"Join with this link, it's just for you: {link}")
    contact = invite["invited_contact"] or ""
    if not contact:
        send_link = send_label = None
    elif "@" in contact:
        send_link = f"mailto:{quote(contact)}?subject={quote('Join our family tree')}&body={quote(message)}"
        send_label = "Send by email"
    else:
        send_link = f"sms:{re.sub(r'[^0-9+]', '', contact)}?&body={quote(message)}"
        send_label = "Send by text"
    return dict(invite, link=link, message=message, send_link=send_link, send_label=send_label,
                email=contact if "@" in contact else None)


def cancel_invite(family_id, person_id, viewer_id, viewer_is_keeper):
    """Remove a pending invite. Only the person who sent it or the Keeper can."""
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT invited_by FROM members WHERE family_id = %s AND person_id = %s AND role = 'pending'",
            (family_id, person_id))
        invite = cur.fetchone()
        if not invite or not (viewer_is_keeper or invite["invited_by"] == viewer_id):
            return False

        cur.execute("DELETE FROM members WHERE family_id = %s AND person_id = %s", (family_id, person_id))

        # if nothing else refers to them, remove the placeholder person too
        cur.execute(
            """SELECT EXISTS (SELECT 1 FROM members WHERE person_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM users WHERE person_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM parents WHERE child_id = %(p)s OR parent_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM people WHERE spouse_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM stories WHERE teller_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM story_subjects WHERE person_id = %(p)s)
                   OR EXISTS (SELECT 1 FROM family_branches WHERE root_id = %(p)s) AS in_use""",
            {"p": person_id})
        if not cur.fetchone()["in_use"]:
            cur.execute("DELETE FROM people WHERE id = %s", (person_id,))
    conn.commit()
    return True
