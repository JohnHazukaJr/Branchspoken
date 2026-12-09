"""The family map: the places a family has lived and the journeys between them."""

from accounts import unique_id
from db import get_db
from events import EventError, clean_year


class PlaceError(Exception):
    """Something the person can fix, shown on the form."""


def _coordinate(value, limit, what):
    """A latitude or longitude, or None if the place isn't pinned yet."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        number = float(value)
    except ValueError:
        raise PlaceError(f"That {what} isn't a number. Search for the town or tap the map instead.") from None
    if not -limit <= number <= limit:
        raise PlaceError(f"That {what} is off the map. Search for the town or tap the map instead.")
    return round(number, 5)


def _place_details(form, sides):
    name = " ".join(form.get("name", "").split())[:80]
    if not name:
        raise PlaceError("Give the place a name, like \"Boston, Massachusetts\".")
    short = " ".join(form.get("short", "").split())[:40] or name.split(",")[0].strip()[:40]
    lat = _coordinate(form.get("lat"), 90, "latitude")
    lng = _coordinate(form.get("lng"), 180, "longitude")
    if (lat is None) != (lng is None):
        raise PlaceError("The pin needs both a latitude and a longitude. Search for the town or tap the map.")
    side = form.get("side", "both")
    return {
        "name": name, "short": short, "lat": lat, "lng": lng,
        "side": side if side in sides else "both",
        "families": " ".join(form.get("families", "").split())[:80] or None,
        "years": " ".join(form.get("years", "").split())[:40] or None,
    }


def add_place(family_id, form, sides):
    details = _place_details(form, sides)
    conn = get_db()
    with conn.cursor() as cur:
        place_id = unique_id(cur, "places", details["name"])
        cur.execute(
            """INSERT INTO places (id, family_id, name, short_name, side, families, years, lat, lng)
               VALUES (%(id)s, %(family)s, %(name)s, %(short)s, %(side)s, %(families)s, %(years)s,
                       %(lat)s, %(lng)s)""",
            dict(details, id=place_id, family=family_id))
    conn.commit()
    return place_id


def update_place(place_id, form, sides):
    details = _place_details(form, sides)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE places SET name = %(name)s, short_name = %(short)s, side = %(side)s,
                                 families = %(families)s, years = %(years)s, lat = %(lat)s, lng = %(lng)s
               WHERE id = %(id)s""",
            dict(details, id=place_id))
    conn.commit()


def delete_place(place_id):
    """Its journeys go with it. Stories that happened there keep their words and lose the link."""
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM places WHERE id = %s", (place_id,))
    conn.commit()


# ---------- Journeys ----------

def _journey_details(form, places, sides, stories):
    start, end = form.get("from", ""), form.get("to", "")
    if start not in places or end not in places:
        raise PlaceError("Choose where the journey started and where it ended.")
    if start == end:
        raise PlaceError("A journey needs two different places.")
    try:
        year = clean_year(form.get("year"))
    except EventError as problem:
        raise PlaceError(str(problem)) from problem
    text = " ".join(form.get("text", "").split())[:160]
    if not text:
        raise PlaceError("Say who travelled, like \"Ruth takes the train north\".")
    side = form.get("side", "both")
    story = form.get("story") or None
    return {"from": start, "to": end, "year": year, "text": text,
            "side": side if side in sides else "both",
            "story": story if story in stories else None}


def add_journey(family_id, form, places, sides, stories):
    details = _journey_details(form, places, sides, stories)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO journeys (family_id, year, from_place, to_place, side, text, story_id)
               VALUES (%(family)s, %(year)s, %(from)s, %(to)s, %(side)s, %(text)s, %(story)s) RETURNING id""",
            dict(details, family=family_id))
        journey_id = cur.fetchone()["id"]
    conn.commit()
    return journey_id


def update_journey(journey_id, form, places, sides, stories):
    details = _journey_details(form, places, sides, stories)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE journeys SET year = %(year)s, from_place = %(from)s, to_place = %(to)s,
                                   side = %(side)s, text = %(text)s, story_id = %(story)s
               WHERE id = %(id)s""",
            dict(details, id=journey_id))
    conn.commit()


def delete_journey(journey_id):
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM journeys WHERE id = %s", (journey_id,))
    conn.commit()
