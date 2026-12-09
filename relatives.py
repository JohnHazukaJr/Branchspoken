"""Adding relatives to a family tree and editing people's details."""

from datetime import date

from accounts import unique_id
from db import get_db
from memories import StoryError, delete_story_with, remove_upload, save_upload

RELATIONS = {
    "parent": "Parent",
    "child": "Child",
    "spouse": "Husband or wife",
    "sibling": "Brother or sister",
}


class RelativeError(Exception):
    """Something the person can fix, shown on the form."""


# ---------- Checking the form ----------

def _year(form, field, label):
    value = form.get(field, "").strip()
    if not value:
        return None
    if not value.isdigit() or not 1500 <= int(value) <= date.today().year:
        raise RelativeError(f"{label} should be a year, like 1931.")
    return int(value)


def clean_details(form):
    """The person's details from the form, checked and tidied."""
    first = form.get("first_name", "").strip()[:60]
    last = form.get("last_name", "").strip()[:60]
    if not first or not last:
        raise RelativeError("Enter a first and last name.")

    sex = form.get("sex", "")
    born = _year(form, "born", "Year born")
    died = _year(form, "died", "Year died")
    if born and died and died < born:
        raise RelativeError("The year they died can't be before the year they were born.")

    return {
        "first_name": first,
        "last_name": last,
        "sex": sex if sex in ("f", "m") else None,
        "born": born,
        "birthplace": form.get("birthplace", "").strip()[:80] or None,
        "died": died,
        "deathplace": form.get("deathplace", "").strip()[:80] or None,
        "photo_caption": form.get("photo_caption", "").strip()[:80] or None,
    }


def _photo(files):
    """Save an uploaded photo, turning upload problems into form errors."""
    try:
        return save_upload(files.get("photo"), "image")
    except StoryError as problem:
        raise RelativeError(str(problem)) from problem


# ---------- Editing ----------

def update_person(person_id, form, files):
    details = clean_details(form)
    photo = _photo(files)

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE people SET first_name = %(first_name)s, last_name = %(last_name)s, sex = %(sex)s,
                                 born = %(born)s, birthplace = %(birthplace)s,
                                 died = %(died)s, deathplace = %(deathplace)s,
                                 photo_caption = %(photo_caption)s
               WHERE id = %(id)s""",
            dict(details, id=person_id))
        if photo:
            cur.execute("SELECT photo FROM people WHERE id = %s", (person_id,))
            old_photo = cur.fetchone()["photo"]
            cur.execute("UPDATE people SET photo = %s WHERE id = %s", (photo, person_id))
            remove_upload(cur, old_photo)
    conn.commit()


# ---------- Adding to the tree ----------

def _create_person(cur, details, photo, side):
    person_id = unique_id(cur, "people", details["first_name"])
    cur.execute(
        """INSERT INTO people (id, first_name, last_name, sex, side, born, birthplace,
                               died, deathplace, photo, photo_caption)
           VALUES (%(id)s, %(first_name)s, %(last_name)s, %(sex)s, %(side)s, %(born)s, %(birthplace)s,
                   %(died)s, %(deathplace)s, %(photo)s, %(photo_caption)s)""",
        dict(details, id=person_id, side=side, photo=photo))
    return person_id


def _link_parent(cur, child_id, parent_id):
    cur.execute(
        "INSERT INTO parents (child_id, parent_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (child_id, parent_id))


def add_relative(anchor_id, relation, form, files, family_id, existing_id=None, also_spouse=True):
    """Add a parent, child, spouse or sibling of anchor_id. Returns the relative's person id.

    existing_id places someone already in the family (like an accepted invite)
    instead of creating a new person. The route checks it's allowed.
    """
    if relation not in RELATIONS:
        raise RelativeError("Choose who you're adding.")
    if existing_id == anchor_id:
        raise RelativeError("Someone can't be their own relative.")

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT first_name, side, spouse_id FROM people WHERE id = %s", (anchor_id,))
        anchor = cur.fetchone()
        cur.execute("SELECT parent_id FROM parents WHERE child_id = %s", (anchor_id,))
        anchor_parents = [row["parent_id"] for row in cur.fetchall()]
        name = anchor["first_name"]

        # check the relationship makes sense before creating anyone
        if relation == "parent" and len(anchor_parents) >= 2:
            raise RelativeError(f"{name} already has two parents on the tree.")
        if relation == "spouse" and anchor["spouse_id"]:
            raise RelativeError(f"{name} already has a husband or wife on the tree.")
        if relation == "sibling" and not anchor_parents:
            raise RelativeError(f"Add a parent for {name} first. Brothers and sisters are linked through their parents.")

        if existing_id:
            cur.execute("SELECT spouse_id FROM people WHERE id = %s", (existing_id,))
            if relation == "spouse" and cur.fetchone()["spouse_id"]:
                raise RelativeError("That person already has a husband or wife on the tree.")
            # draw them in the same branch as the person they're joining
            cur.execute("UPDATE people SET side = %s WHERE id = %s", (anchor["side"], existing_id))
            person_id = existing_id
        else:
            details = clean_details(form)
            person_id = _create_person(cur, details, _photo(files), anchor["side"])

        if relation == "parent":
            _link_parent(cur, anchor_id, person_id)
            # the other parent, if they don't have one yet, becomes their husband or wife
            if anchor_parents:
                other = anchor_parents[0]
                cur.execute("SELECT spouse_id FROM people WHERE id IN (%s, %s)", (other, person_id))
                if all(row["spouse_id"] is None for row in cur.fetchall()):
                    cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (person_id, other))
                    cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (other, person_id))
            # if a family line starts at this person, start it at the new parent instead
            cur.execute(
                "UPDATE family_branches SET root_id = %s WHERE family_id = %s AND root_id = %s",
                (person_id, family_id, anchor_id))
            # their first parent on the tree, and no line reached them from above
            # (like someone who married in): the new parent starts a line of their own
            if cur.rowcount == 0 and not anchor_parents:
                cur.execute(
                    "SELECT first_name, last_name FROM people WHERE id = %s", (person_id,))
                new = cur.fetchone()
                cur.execute(
                    """INSERT INTO family_branches (family_id, position, side, title, root_id)
                       SELECT %s, COALESCE(MAX(position), -1) + 1, %s, %s, %s
                       FROM family_branches WHERE family_id = %s""",
                    (family_id, anchor["side"], f"The {new['last_name']}s", person_id, family_id))

        elif relation == "child":
            _link_parent(cur, person_id, anchor_id)
            if also_spouse and anchor["spouse_id"]:
                _link_parent(cur, person_id, anchor["spouse_id"])

        elif relation == "spouse":
            cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (person_id, anchor_id))
            cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (anchor_id, person_id))

        elif relation == "sibling":
            for parent_id in anchor_parents:
                _link_parent(cur, person_id, parent_id)

    conn.commit()
    return person_id


# ---------- Removing from the tree ----------

def _parents(cur, person_id):
    cur.execute("SELECT parent_id FROM parents WHERE child_id = %s", (person_id,))
    return [row["parent_id"] for row in cur.fetchall()]


def _keeps_place(cur, person_id, leaving_id):
    """True if person_id is still joined to the tree once leaving_id is gone."""
    if [p for p in _parents(cur, person_id) if p != leaving_id]:
        return True
    cur.execute(
        """SELECT EXISTS (SELECT 1 FROM family_branches WHERE root_id = %(p)s)
               OR EXISTS (SELECT 1 FROM families WHERE %(p)s IN (meet_a_id, meet_b_id)) AS placed""",
        {"p": person_id})
    return cur.fetchone()["placed"]


def _check_removal(cur, person_id):
    """Everything removing someone would change, and why it can't happen if it can't."""
    cur.execute("SELECT first_name, spouse_id, photo FROM people WHERE id = %s", (person_id,))
    person = cur.fetchone()
    name, spouse_id = person["first_name"], person["spouse_id"]
    plan = {"problem": None, "new_root": None, "photo": person["photo"]}

    cur.execute("SELECT EXISTS (SELECT 1 FROM users WHERE person_id = %s) AS has_account", (person_id,))
    if cur.fetchone()["has_account"]:
        plan["problem"] = f"{name} has their own account, so they can't be removed from the tree."
        return plan

    cur.execute("SELECT EXISTS (SELECT 1 FROM families WHERE %(p)s IN (meet_a_id, meet_b_id)) AS meets",
                {"p": person_id})
    if cur.fetchone()["meets"]:
        plan["problem"] = f"{name} is where two family lines meet, so the tree can't be drawn without them."
        return plan

    # stories they told about other people belong to those people too
    cur.execute(
        """SELECT count(DISTINCT s.id) AS told FROM stories s
           JOIN story_subjects ss ON ss.story_id = s.id
           WHERE s.teller_id = %(p)s AND ss.person_id <> %(p)s""",
        {"p": person_id})
    told = cur.fetchone()["told"]
    if told:
        plan["problem"] = (f"{name} told {told} {'story' if told == 1 else 'stories'} about other people. "
                           f"Delete {'it' if told == 1 else 'them'} first if you still want to remove {name}.")
        return plan

    # a parent who is only on the tree through them, like grandparents on one side
    for parent_id in _parents(cur, person_id):
        cur.execute(
            """SELECT p.first_name,
                      EXISTS (SELECT 1 FROM parents WHERE child_id = p.id) AS has_parents,
                      EXISTS (SELECT 1 FROM parents WHERE parent_id = p.id AND child_id <> %(me)s) AS other_children,
                      EXISTS (SELECT 1 FROM parents WHERE child_id = p.spouse_id) AS spouse_has_parents
               FROM people p WHERE p.id = %(p)s""",
            {"p": parent_id, "me": person_id})
        parent = cur.fetchone()
        if not (parent["has_parents"] or parent["other_children"] or parent["spouse_has_parents"]):
            plan["problem"] = (f"{parent['first_name']} is on the tree through {name}. "
                               f"Remove {parent['first_name']} first.")
            return plan

    cur.execute("SELECT child_id FROM parents WHERE parent_id = %s", (person_id,))
    children = [row["child_id"] for row in cur.fetchall()]
    cur.execute("SELECT EXISTS (SELECT 1 FROM family_branches WHERE root_id = %s) AS is_root", (person_id,))

    if cur.fetchone()["is_root"]:
        # the tree starts here, so start it at their husband or wife, or their only child
        if spouse_id and all(spouse_id in _parents(cur, child) for child in children):
            plan["new_root"] = spouse_id
        elif not spouse_id and len(children) == 1:
            # their child married into another line: they're drawn there, so this line just ends
            cur.execute(
                """SELECT EXISTS (SELECT 1 FROM people c JOIN parents p ON p.child_id = c.spouse_id
                                  WHERE c.id = %s) AS married_in""",
                (children[0],))
            if cur.fetchone()["married_in"]:
                plan["end_line"] = True
            else:
                plan["new_root"] = children[0]
        else:
            plan["problem"] = f"The tree starts at {name}, so they can't be removed."
        return plan

    if spouse_id and not _keeps_place(cur, spouse_id, person_id):
        cur.execute("SELECT first_name FROM people WHERE id = %s", (spouse_id,))
        spouse = cur.fetchone()["first_name"]
        plan["problem"] = f"{spouse} is on the tree through {name}. Remove {spouse} first."
    else:
        # each child needs another parent who stays on the tree
        for child in children:
            others = [p for p in _parents(cur, child) if p != person_id]
            if not any(_keeps_place(cur, other, person_id) for other in others):
                plan["problem"] = f"{name}'s children would lose their place on the tree. Remove them first."
                break
    return plan


def _stories_only_about(cur, person_id):
    cur.execute(
        """SELECT s.id, s.title FROM stories s
           WHERE EXISTS (SELECT 1 FROM story_subjects WHERE story_id = s.id AND person_id = %(p)s)
             AND NOT EXISTS (SELECT 1 FROM story_subjects WHERE story_id = s.id AND person_id <> %(p)s)
           ORDER BY s.added, s.title""",
        {"p": person_id})
    return cur.fetchall()


def removal_check(person_id):
    """What the "Remove from the tree?" page shows: a reason it can't happen,
    or the stories that would be deleted with them."""
    conn = get_db()
    with conn.cursor() as cur:
        plan = _check_removal(cur, person_id)
        plan["stories"] = [] if plan["problem"] else _stories_only_about(cur, person_id)
        cur.execute("SELECT EXISTS (SELECT 1 FROM members WHERE person_id = %s AND role = 'pending') AS invited",
                    (person_id,))
        plan["invited"] = cur.fetchone()["invited"]
    conn.rollback()
    return plan


def remove_person(person_id):
    """Take someone off the tree, with the stories only about them and any invite they had."""
    conn = get_db()
    with conn.cursor() as cur:
        plan = _check_removal(cur, person_id)
        if plan["problem"]:
            conn.rollback()
            raise RelativeError(plan["problem"])

        for story in _stories_only_about(cur, person_id):
            delete_story_with(cur, story["id"])
        if plan["new_root"]:
            cur.execute("UPDATE family_branches SET root_id = %s WHERE root_id = %s",
                        (plan["new_root"], person_id))
        if plan.get("end_line"):
            cur.execute("DELETE FROM family_branches WHERE root_id = %s", (person_id,))
        cur.execute("UPDATE people SET spouse_id = NULL WHERE spouse_id = %s", (person_id,))
        # parents, story subjects and invites go with them (ON DELETE CASCADE)
        cur.execute("DELETE FROM people WHERE id = %s", (person_id,))
        remove_upload(cur, plan["photo"])
    conn.commit()
