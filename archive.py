"""Adding, changing and removing the photos, records and letters in a family's archive (the shoebox)."""

from accounts import unique_id
from db import get_db
from memories import StoryError, remove_upload, save_upload

KINDS = {
    "photo": "Photo",
    "record": "Record",
    "letter": "Letter",
    "document": "Document",
}


class RecordError(Exception):
    """Something the person can fix, shown on the form."""


def _details(form):
    title = form.get("title", "").strip()[:120]
    kind = form.get("kind", "")
    if not title:
        raise RecordError("Give it a title, like \"Train ticket\" or \"Wedding photo\".")
    if kind not in KINDS:
        raise RecordError("Choose what it is: a photo, record, letter or document.")
    return {
        "title": title, "kind": kind,
        "year": form.get("year", "").strip()[:40] or None,
        "people": form.get("people", "").strip()[:80] or None,
        "alt": " ".join(form.get("alt", "").split())[:200] or title,
        # a story someone could tell from it, shown at the top of the shoebox
        "waiting": " ".join(form.get("waiting", "").split())[:200] or None,
    }


def _image(files):
    try:
        return save_upload(files.get("image"), "image")
    except StoryError as problem:
        raise RecordError(str(problem)) from problem


def add_record(family_id, form, files):
    """Save a scanned or photographed item to the archive. Returns its id."""
    details = _details(form)
    image = _image(files)
    if not image:
        raise RecordError("Take a photo of it or pick one from your phone.")

    conn = get_db()
    with conn.cursor() as cur:
        record_id = unique_id(cur, "records", details["title"])
        # newest first in the shoebox
        cur.execute("SELECT COALESCE(MIN(position), 0) - 1 AS first FROM records WHERE family_id = %s",
                    (family_id,))
        position = cur.fetchone()["first"]
        cur.execute(
            """INSERT INTO records (id, family_id, title, kind, year_label, people_label, image, alt,
                                   waiting, position)
               VALUES (%(id)s, %(family)s, %(title)s, %(kind)s, %(year)s, %(people)s, %(image)s, %(alt)s,
                       %(waiting)s, %(position)s)""",
            dict(details, id=record_id, family=family_id, image=image, position=position))
    conn.commit()
    return record_id


def update_record(record_id, form, files):
    """Change what the shoebox says about an item, and its picture if a new one is given."""
    details = _details(form)
    image = _image(files)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE records SET title = %(title)s, kind = %(kind)s, year_label = %(year)s,
                                  people_label = %(people)s, alt = %(alt)s, waiting = %(waiting)s
               WHERE id = %(id)s""",
            dict(details, id=record_id))
        if image:
            cur.execute("SELECT image FROM records WHERE id = %s", (record_id,))
            old = cur.fetchone()["image"]
            cur.execute("UPDATE records SET image = %s WHERE id = %s", (image, record_id))
            remove_upload(cur, old)
    conn.commit()


def delete_record(record_id):
    """Remove an item from the shoebox. Stories that drew on it stay, without the link."""
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT image FROM records WHERE id = %s", (record_id,))
        image = cur.fetchone()["image"]
        cur.execute("DELETE FROM records WHERE id = %s", (record_id,))
        remove_upload(cur, image)
    conn.commit()
