"""Adding photos, records and letters to a family's archive (the shoebox)."""

from accounts import unique_id
from db import get_db
from memories import StoryError, save_upload

KINDS = {
    "photo": "Photo",
    "record": "Record",
    "letter": "Letter",
    "document": "Document",
}


class RecordError(Exception):
    """Something the person can fix, shown on the form."""


def add_record(family_id, form, files):
    """Save a scanned or photographed item to the archive. Returns its id."""
    title = form.get("title", "").strip()[:120]
    kind = form.get("kind", "")
    if not title:
        raise RecordError("Give it a title, like \"Train ticket\" or \"Wedding photo\".")
    if kind not in KINDS:
        raise RecordError("Choose what it is: a photo, record, letter or document.")
    try:
        image = save_upload(files.get("image"), "image")
    except StoryError as problem:
        raise RecordError(str(problem)) from problem
    if not image:
        raise RecordError("Take a photo of it or pick one from your phone.")

    conn = get_db()
    with conn.cursor() as cur:
        record_id = unique_id(cur, "records", title)
        # newest first in the shoebox
        cur.execute("SELECT COALESCE(MIN(position), 0) - 1 AS first FROM records WHERE family_id = %s",
                    (family_id,))
        position = cur.fetchone()["first"]
        cur.execute(
            """INSERT INTO records (id, family_id, title, kind, year_label, people_label, image, alt, position)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (record_id, family_id, title, kind,
             form.get("year", "").strip()[:40] or None,
             form.get("people", "").strip()[:80] or None,
             image, title, position))
    conn.commit()
    return record_id
