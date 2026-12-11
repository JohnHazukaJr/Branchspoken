"""Database connection and loading.

Reads a family's trees out of PostgreSQL in the same shape the sample data in
data.py used, so family.py can work out relationships the same way.
"""

import atexit
import logging
import os

from dotenv import load_dotenv
from flask import g
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

load_dotenv()

# Opening a new connection costs about a tenth of a second, so each worker keeps a few open.
# Made on first use, so each gunicorn worker gets its own.
_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            os.environ["DATABASE_URL"],
            min_size=1,
            max_size=int(os.environ.get("DB_POOL_SIZE", "4")),
            # no cached query plans: seed.py and upgrade.sql can change the tables under a running app
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
            check=ConnectionPool.check_connection,   # replace connections the database has dropped
            open=True,
        )
        atexit.register(_pool.close)    # let its connections go cleanly when the worker stops
    return _pool


def get_db():
    """One connection per request, borrowed from the pool and handed back when the request ends."""
    if "db" not in g:
        g.db = _get_pool().getconn()
    return g.db


def when_done(callback):
    """Run callback(cursor, committed) once this request's changes are saved or thrown away,
    like deleting a file only after the database has stopped pointing at it."""
    g.setdefault("db_callbacks", []).append(callback)


def _run(callbacks, conn, committed):
    with conn.cursor() as cur:
        for callback in callbacks:
            try:
                callback(cur, committed)
            except Exception:
                logging.getLogger(__name__).exception("Cleaning up after a request didn't work")
                conn.rollback()
    conn.commit()


def close_db(error=None):
    conn = g.pop("db", None)
    callbacks = g.pop("db_callbacks", [])
    committed = error is None
    try:
        if conn is not None:
            try:
                if committed:
                    conn.commit()
                else:
                    conn.rollback()
            except Exception:
                committed = False
                conn.rollback()
                raise
            finally:
                if callbacks:
                    _run(callbacks, conn, committed)
        elif callbacks:
            with _get_pool().connection() as spare:
                _run(callbacks, spare, committed)
    finally:
        if conn is not None:
            _get_pool().putconn(conn)


def init_app(app):
    app.teardown_appcontext(close_db)


def _rows(sql, params=()):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def viewer_roles(person_id):
    """{family_id: role} for every tree someone belongs to or is invited to."""
    return {r["family_id"]: r["role"]
            for r in _rows("SELECT family_id, role FROM members WHERE person_id = %s ORDER BY family_id, position",
                           (person_id,))}


def all_family_ids():
    return [r["id"] for r in _rows("SELECT id FROM families ORDER BY id")]


# Everyone joined to these trees: their first people, members, storytellers and the
# people stories are about, and anyone reached from them through parents, children
# or marriage. That covers everyone family.py draws on the trees, plus the relatives
# it needs to work out how people are related.
_PEOPLE_IN_TREES = """
WITH RECURSIVE start(id) AS (
    SELECT root_id FROM family_branches WHERE family_id = ANY(%(families)s::text[])
    UNION SELECT meet_a_id FROM families WHERE id = ANY(%(families)s::text[]) AND meet_a_id IS NOT NULL
    UNION SELECT meet_b_id FROM families WHERE id = ANY(%(families)s::text[]) AND meet_b_id IS NOT NULL
    UNION SELECT person_id FROM members WHERE family_id = ANY(%(families)s::text[])
    UNION SELECT teller_id FROM stories WHERE family_id = ANY(%(families)s::text[]) AND teller_id IS NOT NULL
    UNION SELECT ss.person_id FROM story_subjects ss
          JOIN stories s ON s.id = ss.story_id WHERE s.family_id = ANY(%(families)s::text[])
    UNION SELECT id FROM people WHERE id = %(viewer)s::text
),
links(a, b) AS (
    SELECT child_id, parent_id FROM parents
    UNION ALL SELECT parent_id, child_id FROM parents
    UNION ALL SELECT id, spouse_id FROM people WHERE spouse_id IS NOT NULL
    UNION ALL SELECT spouse_id, id FROM people WHERE spouse_id IS NOT NULL
),
reached(id) AS (
    SELECT id FROM start
    UNION SELECT links.b FROM reached JOIN links ON links.a = reached.id
)
SELECT * FROM people WHERE id IN (SELECT id FROM reached) ORDER BY born, id
"""


def load_family_data(family_ids, viewer_id=None):
    """Everything family.py needs about these trees, and nothing about anyone else's."""
    family_ids = list(family_ids)
    scope = {"families": family_ids}

    people = {}
    for row in _rows(_PEOPLE_IN_TREES, {"families": family_ids, "viewer": viewer_id}):
        person = {
            "first": row["first_name"], "last": row["last_name"], "sex": row["sex"],
            "side": row["side"], "born": row["born"], "birthplace": row["birthplace"],
            "parents": [], "spouse": row["spouse_id"],
            "photo": row["photo"], "photo_caption": row["photo_caption"],
        }
        if row["died"]:
            person["died"] = row["died"]
            person["deathplace"] = row["deathplace"]
        people[row["id"]] = person
    # father first, then mother
    for row in _rows("""SELECT pa.child_id, pa.parent_id FROM parents pa
                        JOIN people pe ON pe.id = pa.parent_id
                        WHERE pa.child_id = ANY(%(people)s::text[])
                        ORDER BY pa.child_id, pe.sex DESC""", {"people": list(people)}):
        people[row["child_id"]]["parents"].append(row["parent_id"])

    families = {}
    for row in _rows("SELECT * FROM families WHERE id = ANY(%(families)s::text[]) ORDER BY id", scope):
        families[row["id"]] = {
            "name": row["name"], "branches": [],
            "meet": [row["meet_a_id"], row["meet_b_id"]] if row["meet_a_id"] else None,
            "married": row["married"], "invite_code": row["invite_code"],
        }
    for row in _rows("SELECT * FROM family_branches WHERE family_id = ANY(%(families)s::text[]) ORDER BY family_id, position", scope):
        families[row["family_id"]]["branches"].append(
            {"side": row["side"], "title": row["title"], "root": row["root_id"]})

    records = {}
    for row in _rows("SELECT * FROM records WHERE family_id = ANY(%(families)s::text[]) ORDER BY position", scope):
        records[row["id"]] = {
            "family": row["family_id"], "title": row["title"], "kind": row["kind"], "year": row["year_label"],
            "people": row["people_label"], "image": row["image"], "alt": row["alt"],
            "waiting": row["waiting"],
        }

    stories = {}
    for row in _rows("SELECT * FROM stories WHERE family_id = ANY(%(families)s::text[]) ORDER BY added DESC, id", scope):
        story = {
            "family": row["family_id"], "title": row["title"], "type": row["type"], "teller": row["teller_id"],
            "subjects": [], "records": [],
            "era": row["era"], "year": row["year"], "place": row["place_id"],
            "added": row["added"].isoformat(), "excerpt": row["excerpt"],
            "body": [p for p in row["body"].split("\n\n") if p.strip()],
        }
        # only copy the optional fields a story actually has
        for column in ["minutes", "detail", "photo", "photo_alt", "photo_caption",
                       "audio", "audio_length", "records_note", "reply_to"]:
            if row[column] is not None:
                story[column] = row[column]
        stories[row["id"]] = story
    for row in _rows("""SELECT ss.story_id, ss.person_id FROM story_subjects ss JOIN stories s ON s.id = ss.story_id
                        WHERE s.family_id = ANY(%(families)s::text[]) ORDER BY ss.story_id, ss.position""", scope):
        stories[row["story_id"]]["subjects"].append(row["person_id"])
    for row in _rows("""SELECT sr.story_id, sr.record_id FROM story_records sr JOIN stories s ON s.id = sr.story_id
                        WHERE s.family_id = ANY(%(families)s::text[]) ORDER BY sr.story_id, sr.position""", scope):
        stories[row["story_id"]]["records"].append(row["record_id"])

    places = {}
    # east to west, roughly the way families travelled
    for row in _rows("SELECT * FROM places WHERE family_id = ANY(%(families)s::text[]) ORDER BY lng DESC NULLS LAST, name", scope):
        places[row["id"]] = {
            "family": row["family_id"], "name": row["name"], "short": row["short_name"], "side": row["side"],
            "families": row["families"], "years": row["years"], "lat": row["lat"], "lng": row["lng"],
        }

    journeys = [
        {"id": r["id"], "family": r["family_id"], "year": r["year"], "from": r["from_place"], "to": r["to_place"],
         "side": r["side"], "text": r["text"], "story": r["story_id"]}
        for r in _rows("SELECT * FROM journeys WHERE family_id = ANY(%(families)s::text[]) ORDER BY year, id", scope)
    ]

    events = []
    for r in _rows("SELECT * FROM events WHERE family_id = ANY(%(families)s::text[]) ORDER BY year, id", scope):
        event = {"id": r["id"], "family": r["family_id"], "year": r["year"], "title": r["title"], "side": r["side"]}
        for column in ["story", "note", "anchor"]:
            value = r["story_id"] if column == "story" else r[column]
            if value:
                event[column] = value
        events.append(event)

    members = [
        {"family": r["family_id"], "person": r["person_id"], "role": r["role"], "note": r["note"],
         "invited_by": r["invited_by"], "invited_at": r["invited_at"]}
        for r in _rows("SELECT * FROM members WHERE family_id = ANY(%(families)s::text[]) ORDER BY family_id, position", scope)
    ]

    questions = [r["text"] for r in _rows("SELECT text FROM questions ORDER BY position")]
    family_questions = {}
    for r in _rows("SELECT * FROM family_questions WHERE family_id = ANY(%(families)s::text[]) ORDER BY family_id, position, id", scope):
        family_questions.setdefault(r["family_id"], []).append({"id": r["id"], "text": r["text"]})

    return {
        "people": people, "families": families, "stories": stories, "records": records,
        "places": places, "journeys": journeys, "events": events, "members": members,
        "questions": questions, "family_questions": family_questions,
    }
