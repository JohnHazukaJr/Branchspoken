"""Saving new stories from the recorder."""

import os
import re
import secrets
from datetime import date
from pathlib import Path

from flask import g, has_app_context

import db
from accounts import unique_id
from db import get_db

# uploads live outside static/ so they're only served to the family (see /media in app.py).
# Online, set UPLOAD_DIR to a disk that survives restarts, like a Render persistent disk.
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR") or Path(__file__).with_name("uploads"))


class StoryError(Exception):
    """Something the person can fix, shown on the recorder page."""


# ---------- Checking uploads ----------

def _kind_of_file(start):
    """Work out the real file type from its first bytes, whatever its name says."""
    if start.startswith(b"\xff\xd8\xff"):
        return "image", "jpg"
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "png"
    if start.startswith((b"GIF87a", b"GIF89a")):
        return "image", "gif"
    if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
        return "image", "webp"
    if start.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio", "webm"
    if start.startswith(b"OggS"):
        return "audio", "ogg"
    if start[:4] == b"RIFF" and start[8:12] == b"WAVE":
        return "audio", "wav"
    if start.startswith(b"ID3") or (len(start) > 1 and start[0] == 0xFF and start[1] & 0xE0 == 0xE0):
        return "audio", "mp3"
    if start[4:8] == b"ftyp":
        return "audio", "m4a"
    return None, None


def save_upload(file, expected):
    """Save an uploaded audio or image file under a random name.

    Returns the path to store on the story, or None if nothing was uploaded.
    """
    if not file or not file.filename:
        return None

    start = file.stream.read(16)
    file.stream.seek(0)
    kind, extension = _kind_of_file(start)
    if kind != expected:
        if expected == "audio":
            raise StoryError("That recording isn't an audio file we can play. Try MP3, M4A, WAV, OGG or WebM.")
        raise StoryError("That photo isn't an image we can show. Try JPG, PNG, GIF or WebP.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(16)}.{extension}"
    file.save(UPLOAD_DIR / name)
    path = f"uploads/{name}"
    _clean_up_if_unused(path)
    return path


def in_use(cur, path):
    """True if a story, person or archive record points at this file."""
    cur.execute(
        """SELECT EXISTS (SELECT 1 FROM stories WHERE audio = %(p)s OR photo = %(p)s)
               OR EXISTS (SELECT 1 FROM people WHERE photo = %(p)s)
               OR EXISTS (SELECT 1 FROM records WHERE image = %(p)s) AS used""",
        {"p": path})
    return cur.fetchone()["used"]


def _delete_file(path):
    (UPLOAD_DIR / path.removeprefix("uploads/")).unlink(missing_ok=True)


def _clean_up_if_unused(path):
    """Once the request is over, delete the file if nothing ended up pointing at it:
    a photo saved before the form turned out to have a problem, or changes that were rolled back."""
    if not has_app_context():
        return
    waiting = g.setdefault("uploads_to_check", set())
    if not waiting:
        def check(cur, committed):
            for p in g.pop("uploads_to_check", set()):
                if not in_use(cur, p):
                    _delete_file(p)
        db.when_done(check)
    waiting.add(path)


# ---------- Turning the form into a story ----------

def _paragraphs(transcript):
    """Split the transcript on blank lines, or on single lines if there are none."""
    text = transcript.replace("\r\n", "\n").strip()
    parts = re.split(r"\n\s*\n", text) if "\n\n" in text else text.split("\n")
    return [" ".join(p.split()) for p in parts if p.strip()]


def _excerpt(paragraphs):
    if not paragraphs:
        return None
    first = re.split(r"(?<=[.!?])\s", paragraphs[0], maxsplit=1)[0]
    return first if len(first) <= 160 else first[:157].rstrip() + "..."


def _place_for(cur, family_id, typed, subjects, year):
    """The family's place for what was typed in "Where?". 'Boston' or 'Boston, Massachusetts'
    finds the Boston pin. Somewhere new is added to the family's places, without a pin yet."""
    typed = " ".join(typed.split())[:80]
    if not typed or not family_id:
        return None
    cur.execute("SELECT id, name, short_name FROM places WHERE family_id = %s", (family_id,))
    for place in cur.fetchall():
        name, short = place["name"].lower(), place["short_name"].lower()
        if typed.lower() in (name, short) or typed.lower().startswith(short):
            return place["id"]

    # the same color as the family line of the person it's about
    cur.execute("SELECT side FROM people WHERE id = %s", (subjects[0],))
    person = cur.fetchone()
    place_id = unique_id(cur, "places", typed)
    cur.execute(
        """INSERT INTO places (id, family_id, name, short_name, side, years)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (place_id, family_id, typed, typed.split(",")[0].strip()[:40] or typed[:40],
         person["side"] if person else "both", str(year) if year else None))
    return place_id


def _when(form):
    """What was typed in "When?", and the year in it if there is one: "Summer of 1952" -> 1952.
    A year still to come isn't a memory yet, so it isn't taken as the year."""
    when = form.get("when", "").strip()[:60]
    years = [int(y) for y in re.findall(r"\b(1\d\d\d|20\d\d)\b", when) if int(y) <= date.today().year]
    return when, years[0] if years else None


def _length(seconds):
    minutes, seconds = divmod(seconds, 60)
    if minutes and seconds:
        return f"{minutes} min {seconds} sec"
    return f"{minutes} min" if minutes else f"{seconds} sec"


def save_memory(form, files, teller_id, subjects, family_id, record_id=None, reply_to=None):
    """Create a story from the recorder form. Returns the new story's id.

    teller_id and subjects must already be checked as people the viewer can see,
    and family_id is the tree it's shared in: only that tree's members see it.
    """
    if not family_id:
        raise StoryError("Start a family tree or join one before adding stories.")
    title = form.get("title", "").strip()[:120]
    paragraphs = _paragraphs(form.get("transcript", ""))
    if not title:
        raise StoryError("Give the story a title.")
    if not subjects:
        raise StoryError("Pick at least one person the story is about.")

    audio = kept_upload(form.get("kept_audio"), "audio") or save_upload(files.get("audio"), "audio")
    photo = save_upload(files.get("photo"), "image")
    if not (paragraphs or audio or photo):
        raise StoryError("Record something, write it down or add a photo before saving.")

    story_type = "voice" if audio else "photo" if photo and not paragraphs else "text"
    when, year_number = _when(form)

    seconds = int(form["duration"]) if form.get("duration", "").isdigit() else 0
    if not paragraphs:
        paragraphs = ["No transcript yet."] if audio else [title]

    conn = get_db()
    with conn.cursor() as cur:
        story_id = unique_id(cur, "stories", title, fallback="story")
        cur.execute(
            """INSERT INTO stories (id, family_id, title, type, teller_id, era, year, minutes, place_id, added,
                                    excerpt, body, photo, photo_alt, photo_caption, audio, audio_length,
                                    reply_to)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (story_id, family_id, title, story_type, teller_id, when or None, year_number,
             max(1, round(seconds / 60)) if audio and seconds else None,
             _place_for(cur, family_id, form.get("place", ""), subjects, year_number), date.today(),
             _excerpt(paragraphs), "\n\n".join(paragraphs),
             photo, title if photo else None, title if photo else None,
             audio, _length(seconds) if audio and seconds else None, reply_to))
        for position, person_id in enumerate(subjects):
            cur.execute(
                "INSERT INTO story_subjects (story_id, person_id, position) VALUES (%s, %s, %s)",
                (story_id, person_id, position))
        if record_id:
            cur.execute(
                "INSERT INTO story_records (story_id, record_id, position) VALUES (%s, %s, 0)",
                (story_id, record_id))
    conn.commit()
    return story_id


# ---------- Keeping a recording when the form has a problem ----------
#
# A browser can't put a file back into a form, so when a story can't be saved yet
# (no title, say) the recording would be lost. Instead it's saved, and the form
# carries its name back so the next try uses it.

def keep_upload(file, expected):
    """Save an upload now so the form can be sent again without it. Returns its path, or None."""
    try:
        path = save_upload(file, expected)
    except StoryError:
        return None
    # it waits for the next try, so it isn't cleaned up at the end of this one
    if path and has_app_context():
        g.get("uploads_to_check", set()).discard(path)
    return path


def discard_kept(paths):
    """Recordings kept from earlier tries that the saved story didn't use."""
    for path in paths:
        if kept_upload(path, "audio"):
            _clean_up_if_unused(path)


def kept_upload(path, expected):
    """A recording kept from an earlier try at the form, if it's really one of ours and unused."""
    if not path or not re.fullmatch(r"uploads/[\w-]{22}\.(webm|ogg|wav|mp3|m4a|jpg|png|gif|webp)", path):
        return None
    found = UPLOAD_DIR / path.removeprefix("uploads/")
    if not found.is_file():
        return None
    with found.open("rb") as f:
        kind, _ = _kind_of_file(f.read(16))
    if kind != expected:
        return None
    with get_db().cursor() as cur:
        if in_use(cur, path):
            return None
    return path


# ---------- Editing and deleting ----------

def remove_upload(cur, path):
    """Delete an uploaded file once no story, person or archive record uses it any more.

    In a request this waits until the change is saved: if it's rolled back, the
    file is still there for whatever points at it."""
    if not path or not path.startswith("uploads/"):
        return
    if has_app_context():
        _clean_up_if_unused(path)
    elif not in_use(cur, path):
        _delete_file(path)


def update_story(story_id, form, files, subjects, family_id):
    """Save changes to a story. Who told it stays the same; the recording can be replaced or removed."""
    title = form.get("title", "").strip()[:120]
    paragraphs = _paragraphs(form.get("transcript", ""))
    if not title:
        raise StoryError("Give the story a title.")
    if not subjects:
        raise StoryError("Pick at least one person the story is about.")
    if not paragraphs:
        raise StoryError("The story needs some words. Write a line or two about it.")

    new_photo = save_upload(files.get("photo"), "image")
    new_audio = save_upload(files.get("audio"), "audio")
    seconds = int(form["duration"]) if form.get("duration", "").isdigit() else 0
    when, year_number = _when(form)

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT type, photo, audio FROM stories WHERE id = %s", (story_id,))
        old = cur.fetchone()
        old_photo = old["photo"]
        cur.execute(
            """UPDATE stories SET title = %s, era = %s, year = %s, place_id = %s, excerpt = %s, body = %s
               WHERE id = %s""",
            (title, when or None, year_number,
             _place_for(cur, family_id, form.get("place", ""), subjects, year_number),
             _excerpt(paragraphs), "\n\n".join(paragraphs),
             story_id))
        if new_photo:
            cur.execute("UPDATE stories SET photo = %s, photo_alt = %s, photo_caption = %s WHERE id = %s",
                        (new_photo, title, title, story_id))
            remove_upload(cur, old_photo)
        elif form.get("remove_photo") and old_photo:
            cur.execute("UPDATE stories SET photo = NULL, photo_alt = NULL, photo_caption = NULL WHERE id = %s",
                        (story_id,))
            remove_upload(cur, old_photo)

        # a new recording, or none at all
        if new_audio or (form.get("remove_audio") and old["audio"]):
            cur.execute(
                "UPDATE stories SET audio = %s, audio_length = %s, minutes = %s WHERE id = %s",
                (new_audio, _length(seconds) if new_audio and seconds else None,
                 max(1, round(seconds / 60)) if new_audio and seconds else None, story_id))
            remove_upload(cur, old["audio"])
        # what kind of story it is follows what it has now; stories narrated from a record stay that way
        if old["type"] != "record":
            cur.execute("SELECT audio, photo FROM stories WHERE id = %s", (story_id,))
            now = cur.fetchone()
            kind = "voice" if now["audio"] else "photo" if now["photo"] and old["type"] == "photo" else "text"
            cur.execute("UPDATE stories SET type = %s WHERE id = %s", (kind, story_id))

        cur.execute("DELETE FROM story_subjects WHERE story_id = %s", (story_id,))
        for position, person_id in enumerate(subjects):
            cur.execute(
                "INSERT INTO story_subjects (story_id, person_id, position) VALUES (%s, %s, %s)",
                (story_id, person_id, position))
    conn.commit()


def delete_story_with(cur, story_id):
    """Delete a story inside a bigger change, like removing someone from the tree."""
    cur.execute("SELECT audio, photo FROM stories WHERE id = %s", (story_id,))
    files = cur.fetchone()
    # map journeys and timeline events stay, they just stop linking here
    cur.execute("UPDATE journeys SET story_id = NULL WHERE story_id = %s", (story_id,))
    cur.execute("UPDATE events SET story_id = NULL WHERE story_id = %s", (story_id,))
    cur.execute("DELETE FROM stories WHERE id = %s", (story_id,))
    remove_upload(cur, files["audio"])
    remove_upload(cur, files["photo"])


def delete_story(story_id):
    """Delete a story, its links to people and records, and its uploaded files."""
    conn = get_db()
    with conn.cursor() as cur:
        delete_story_with(cur, story_id)
    conn.commit()
