"""Adding, changing and removing the moments on a family's timeline, besides births."""

from datetime import date

from db import get_db


class EventError(Exception):
    """Something the person can fix, shown on the form."""


def clean_year(value, what="the year"):
    value = (value or "").strip()
    if not value.isdigit() or not 1000 <= int(value) <= date.today().year:
        raise EventError(f"Enter {what} as four digits, like 1952.")
    return int(value)


def _details(form, sides, stories):
    """The form's values, checked. sides and stories are what this tree allows."""
    title = " ".join(form.get("title", "").split())[:120]
    if not title:
        raise EventError("Say what happened, like \"Ruth moves up north\".")
    year = clean_year(form.get("year"))
    side = form.get("side", "both")
    side = side if side in sides else "both"
    story = form.get("story") or None
    story = story if story in stories else None
    note = " ".join(form.get("note", "").split())[:160] or None
    return {"title": title, "year": year, "side": side, "story": story, "note": note}


def add_event(family_id, form, sides, stories):
    details = _details(form, sides, stories)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO events (family_id, year, title, side, story_id, note)
               VALUES (%(family)s, %(year)s, %(title)s, %(side)s, %(story)s, %(note)s) RETURNING id""",
            dict(details, family=family_id))
        event_id = cur.fetchone()["id"]
    conn.commit()
    return event_id


def update_event(event_id, form, sides, stories):
    details = _details(form, sides, stories)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE events SET year = %(year)s, title = %(title)s, side = %(side)s,
                                 story_id = %(story)s, note = %(note)s
               WHERE id = %(id)s""",
            dict(details, id=event_id))
    conn.commit()


def delete_event(event_id):
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM events WHERE id = %s", (event_id,))
    conn.commit()
