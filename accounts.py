"""Accounts: signing up, signing in and joining a family tree."""

import hashlib
import re
import secrets
from datetime import date

from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db

MIN_PASSWORD_LENGTH = 8


class AccountError(Exception):
    """Something the person filling in the form can fix, shown on the page."""


# ---------- Looking things up ----------

def find_user(email):
    with get_db().cursor() as cur:
        cur.execute("SELECT * FROM users WHERE lower(email) = lower(%s)", (email.strip(),))
        return cur.fetchone()


def get_user(user_id):
    with get_db().cursor() as cur:
        cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()


def session_key(user):
    """Changes whenever the password does, so other devices get signed out."""
    return hashlib.sha256(user["password_hash"].encode()).hexdigest()[:16]


def check_login(email, password):
    """The user if the email and password match, otherwise None."""
    user = find_user(email)
    if user and check_password_hash(user["password_hash"], password):
        return user
    return None


# ---------- Forgotten passwords ----------

def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def start_password_reset(email):
    """Make a reset link token for this email, good for an hour.
    Returns (token, first name), or None if there's no account with that email."""
    user = find_user(email)
    if not user:
        return None
    token = secrets.token_urlsafe(32)
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE users SET reset_hash = %s, reset_expires = now() + interval '1 hour'
               WHERE id = %s""",
            (_token_hash(token), user["id"]))
        cur.execute("SELECT first_name FROM people WHERE id = %s", (user["person_id"],))
        person = cur.fetchone()
    conn.commit()
    return token, person["first_name"] if person else ""


def user_for_reset(token):
    """The user a reset link belongs to, or None if it's wrong, used or over an hour old."""
    with get_db().cursor() as cur:
        cur.execute("SELECT * FROM users WHERE reset_hash = %s AND reset_expires > now()",
                    (_token_hash(token),))
        return cur.fetchone()


def reset_password(token, password):
    """Set a new password from a reset link. The link only works once. Returns the user."""
    user = user_for_reset(token)
    if not user:
        raise AccountError("That link has expired or was already used. Ask for a new one.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AccountError(f"Use a password with at least {MIN_PASSWORD_LENGTH} characters.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE users SET password_hash = %s, reset_hash = NULL, reset_expires = NULL
               WHERE id = %s""",
            (generate_password_hash(password), user["id"]))
    conn.commit()
    return user


def find_family_by_code(code):
    with get_db().cursor() as cur:
        cur.execute("SELECT * FROM families WHERE upper(invite_code) = upper(%s)", (code.strip(),))
        return cur.fetchone()


def family_keeper(family_id):
    """The person who started a tree, for 'Thomas Miller invited you'."""
    with get_db().cursor() as cur:
        cur.execute(
            """SELECT p.first_name, p.last_name FROM members m
               JOIN people p ON p.id = m.person_id
               WHERE m.family_id = %s AND m.role = 'keeper'
               ORDER BY m.position LIMIT 1""",
            (family_id,))
        return cur.fetchone()


def families_of(person_id):
    """The trees someone belongs to, the one they keep first."""
    with get_db().cursor() as cur:
        cur.execute(
            """SELECT family_id FROM members
               WHERE person_id = %s AND role <> 'pending'
               ORDER BY role = 'keeper' DESC, family_id""",
            (person_id,))
        return [row["family_id"] for row in cur.fetchall()]


# ---------- Creating things ----------

def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def unique_id(cur, table, base):
    """'ruth', or 'ruth-2' if that's taken, for page addresses."""
    base = _slug(base) or table.rstrip("s")
    candidate, number = base, 2
    while True:
        cur.execute(f"SELECT 1 FROM {table} WHERE id = %s", (candidate,))
        if not cur.fetchone():
            return candidate
        candidate, number = f"{base}-{number}", number + 1


# no 0/O or 1/I/L, so codes are easy to read out over the phone
CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _invite_code(cur, tree_name):
    """MILLER-K7QF-29XD: the family name and eight random characters.

    About a trillion possible codes per name, so they can't be guessed.
    """
    words = [w for w in re.findall(r"[A-Za-z]+", tree_name) if w.lower() not in ("the", "family")]
    word = (words[-1] if words else "TREE").upper()[:12]
    while True:
        random_part = "".join(secrets.choice(CODE_LETTERS) for _ in range(8))
        code = f"{word}-{random_part[:4]}-{random_part[4:]}"
        cur.execute("SELECT 1 FROM families WHERE invite_code = %s", (code,))
        if not cur.fetchone():
            return code


def new_invite_code(family_id):
    """Replace a tree's invite code, so an old link that got shared stops working."""
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT name FROM families WHERE id = %s", (family_id,))
        family = cur.fetchone()
        code = _invite_code(cur, family["name"])
        cur.execute("UPDATE families SET invite_code = %s WHERE id = %s", (code, family_id))
    conn.commit()
    return code


def role_in(person_id, family_id):
    """keeper, editor, storyteller, pending or None."""
    with get_db().cursor() as cur:
        cur.execute("SELECT role FROM members WHERE person_id = %s AND family_id = %s",
                    (person_id, family_id))
        row = cur.fetchone()
        return row["role"] if row else None


# roles a Keeper can give someone from the Family page
CHANGEABLE_ROLES = ("editor", "storyteller")


def change_role(family_id, person_id, role):
    """Make a member an Editor or a Storyteller. Keepers and pending invites aren't changed here.
    Returns False if nothing was changed."""
    if role not in CHANGEABLE_ROLES:
        return False
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE members SET role = %s
               WHERE family_id = %s AND person_id = %s AND role IN ('editor', 'storyteller')""",
            (role, family_id, person_id))
        changed = cur.rowcount == 1
    conn.commit()
    return changed


def _check_new_account(email, password):
    if "@" not in email:
        raise AccountError("Enter an email address.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AccountError(f"Your password needs at least {MIN_PASSWORD_LENGTH} characters.")
    if find_user(email):
        raise AccountError("There's already an account with that email. Try signing in instead.")


def _sex(value):
    """'f', 'm', or None to keep relationship words neutral ("parent", "sibling")."""
    return value if value in ("f", "m") else None


def _create_person(cur, first, last, born=None, sex=None):
    person_id = unique_id(cur, "people", first)
    cur.execute(
        """INSERT INTO people (id, first_name, last_name, side, born, sex)
           VALUES (%s, %s, %s, 'both', %s, %s)""",
        (person_id, first.strip(), last.strip(), born, _sex(sex)))
    return person_id


def _create_user(cur, person_id, email, password):
    cur.execute(
        "INSERT INTO users (person_id, email, password_hash) VALUES (%s, %s, %s) RETURNING id",
        (person_id, email.strip().lower(), generate_password_hash(password)))
    return cur.fetchone()["id"]


def sign_up(first, last, born, email, password, tree_name, sex=None):
    """Create the person, their new tree and their account.

    Returns (user_id, person_id, family_id).
    """
    if not first.strip() or not last.strip():
        raise AccountError("Enter your first and last name.")
    if not tree_name.strip():
        raise AccountError("Give your tree a name.")
    if born is not None and not 1900 <= born <= date.today().year:
        raise AccountError("Check the year you were born.")
    _check_new_account(email, password)

    conn = get_db()
    with conn.cursor() as cur:
        person_id = _create_person(cur, first, last, born, sex)

        family_id = unique_id(cur, "families", tree_name)
        cur.execute(
            "INSERT INTO families (id, name, invite_code) VALUES (%s, %s, %s)",
            (family_id, tree_name.strip(), _invite_code(cur, tree_name)))
        cur.execute(
            """INSERT INTO family_branches (family_id, position, side, title, root_id)
               VALUES (%s, 0, 'both', %s, %s)""",
            (family_id, tree_name.strip(), person_id))
        cur.execute(
            """INSERT INTO members (family_id, person_id, role, note)
               VALUES (%s, %s, 'keeper', 'started the tree')""",
            (family_id, person_id))

        user_id = _create_user(cur, person_id, email, password)
    conn.commit()
    return user_id, person_id, family_id


def join(code, first, last, email, password, sex=None):
    """Create an account in an existing tree.

    If the tree already has a pending invite for someone with this name,
    the account takes over that person, so stories about them stay linked.
    Returns (user_id, person_id, family_id).
    """
    family = find_family_by_code(code)
    if not family:
        raise AccountError("We couldn't find that invite code. Check it and try again.")
    if not first.strip() or not last.strip():
        raise AccountError("Enter your first and last name.")
    _check_new_account(email, password)

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """SELECT m.person_id FROM members m
               JOIN people p ON p.id = m.person_id
               LEFT JOIN users u ON u.person_id = p.id
               WHERE m.family_id = %s AND m.role = 'pending' AND u.id IS NULL
                 AND lower(p.first_name) = lower(%s) AND lower(p.last_name) = lower(%s)""",
            (family["id"], first.strip(), last.strip()))
        invited = cur.fetchone()

        if invited:
            person_id = invited["person_id"]
            cur.execute(
                """UPDATE members SET role = 'storyteller', note = NULL
                   WHERE family_id = %s AND person_id = %s""",
                (family["id"], person_id))
            # what they said, unless the family already filled it in
            cur.execute("UPDATE people SET sex = COALESCE(sex, %s) WHERE id = %s", (_sex(sex), person_id))
        else:
            person_id = _create_person(cur, first, last, sex=sex)
            cur.execute(
                """INSERT INTO members (family_id, person_id, role, position)
                   VALUES (%s, %s, 'storyteller', 100)""",
                (family["id"], person_id))

        user_id = _create_user(cur, person_id, email, password)
    conn.commit()
    return user_id, person_id, family["id"]


# ---------- Joining another tree with the account you have ----------

def _merge_person(cur, old_id, new_id):
    """Fold a placeholder person (an invite) into someone's real profile.

    Everything linked to the placeholder in the other tree moves across: their place
    between parents and children, a husband or wife, stories, where a line starts.
    If both already have parents, the real profile keeps its own.
    """
    cur.execute("SELECT EXISTS (SELECT 1 FROM parents WHERE child_id = %s) AS has_parents", (new_id,))
    if not cur.fetchone()["has_parents"]:
        cur.execute(
            """INSERT INTO parents (child_id, parent_id)
               SELECT %s, parent_id FROM parents WHERE child_id = %s ON CONFLICT DO NOTHING""",
            (new_id, old_id))
    cur.execute(
        """INSERT INTO parents (child_id, parent_id)
           SELECT child_id, %s FROM parents WHERE parent_id = %s AND child_id <> %s ON CONFLICT DO NOTHING""",
        (new_id, old_id, new_id))
    cur.execute("DELETE FROM parents WHERE child_id = %s OR parent_id = %s", (old_id, old_id))

    cur.execute("SELECT id, spouse_id FROM people WHERE id IN (%s, %s)", (old_id, new_id))
    spouses = {row["id"]: row["spouse_id"] for row in cur.fetchall()}
    cur.execute("UPDATE people SET spouse_id = NULL WHERE spouse_id = %s OR id = %s", (old_id, old_id))
    if spouses.get(old_id) and not spouses.get(new_id) and spouses[old_id] != new_id:
        cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (new_id, spouses[old_id]))
        cur.execute("UPDATE people SET spouse_id = %s WHERE id = %s", (spouses[old_id], new_id))

    cur.execute("UPDATE stories SET teller_id = %s WHERE teller_id = %s", (new_id, old_id))
    cur.execute(
        """INSERT INTO story_subjects (story_id, person_id, position)
           SELECT story_id, %s, position FROM story_subjects WHERE person_id = %s ON CONFLICT DO NOTHING""",
        (new_id, old_id))
    cur.execute("UPDATE family_branches SET root_id = %s WHERE root_id = %s", (new_id, old_id))
    cur.execute("UPDATE families SET meet_a_id = %s WHERE meet_a_id = %s", (new_id, old_id))
    cur.execute("UPDATE families SET meet_b_id = %s WHERE meet_b_id = %s", (new_id, old_id))
    cur.execute("UPDATE members SET invited_by = %s WHERE invited_by = %s", (new_id, old_id))

    # details the real profile is missing, from what the family filled in
    cur.execute(
        """UPDATE people n SET sex = COALESCE(n.sex, o.sex), born = COALESCE(n.born, o.born),
                  birthplace = COALESCE(n.birthplace, o.birthplace),
                  photo = COALESCE(n.photo, o.photo), photo_caption = COALESCE(n.photo_caption, o.photo_caption)
           FROM people o WHERE n.id = %s AND o.id = %s""",
        (new_id, old_id))
    cur.execute("DELETE FROM people WHERE id = %s", (old_id,))


def join_with_account(person_id, code):
    """Someone signed in joins another tree. If it has an invite waiting under their
    name, they take that spot. Returns the family id."""
    family = find_family_by_code(code)
    if not family:
        raise AccountError("We couldn't find that invite code. Check it and try again.")

    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("SELECT role FROM members WHERE family_id = %s AND person_id = %s",
                    (family["id"], person_id))
        if cur.fetchone():
            raise AccountError(f"You're already in {family['name']}.")

        cur.execute(
            """SELECT m.person_id FROM members m
               JOIN people p ON p.id = m.person_id
               JOIN people me ON me.id = %s
               LEFT JOIN users u ON u.person_id = p.id
               WHERE m.family_id = %s AND m.role = 'pending' AND u.id IS NULL
                 AND lower(p.first_name) = lower(me.first_name) AND lower(p.last_name) = lower(me.last_name)""",
            (person_id, family["id"]))
        invited = cur.fetchone()
        if invited:
            _merge_person(cur, invited["person_id"], person_id)

        cur.execute(
            """INSERT INTO members (family_id, person_id, role, position)
               VALUES (%s, %s, 'storyteller', 100)""",
            (family["id"], person_id))
    conn.commit()
    return family["id"]



# ---------- Account settings ----------

def _check_password(user, password):
    if not user or not check_password_hash(user["password_hash"], password):
        raise AccountError("That password isn't right.")


def change_email(user_id, password, new_email):
    user = get_user(user_id)
    _check_password(user, password)
    new_email = new_email.strip().lower()
    if "@" not in new_email:
        raise AccountError("Enter an email address.")
    other = find_user(new_email)
    if other and other["id"] != user_id:
        raise AccountError("There's already an account with that email.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET email = %s WHERE id = %s", (new_email, user_id))
    conn.commit()


def change_password(user_id, current, new):
    """Returns the updated user, whose new session key signs out other devices."""
    user = get_user(user_id)
    _check_password(user, current)
    if len(new) < MIN_PASSWORD_LENGTH:
        raise AccountError(f"Use a password with at least {MIN_PASSWORD_LENGTH} characters.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE users SET password_hash = %s, reset_hash = NULL, reset_expires = NULL
               WHERE id = %s""",
            (generate_password_hash(new), user_id))
    conn.commit()
    return get_user(user_id)


def my_families(person_id):
    """The trees someone belongs to, their role, and whether anyone else there has an account."""
    with get_db().cursor() as cur:
        cur.execute(
            """SELECT m.family_id, f.name, m.role,
                      EXISTS (SELECT 1 FROM members o JOIN users u ON u.person_id = o.person_id
                              WHERE o.family_id = m.family_id AND o.person_id <> m.person_id
                                AND o.role <> 'pending') AS others
               FROM members m JOIN families f ON f.id = m.family_id
               WHERE m.person_id = %s AND m.role <> 'pending'
               ORDER BY m.role = 'keeper' DESC, f.name""",
            (person_id,))
        return cur.fetchall()


def keeper_candidates(family_id, keeper_id):
    """Members with their own account who could take over as Keeper."""
    with get_db().cursor() as cur:
        cur.execute(
            """SELECT p.id, p.first_name, p.last_name FROM members m
               JOIN people p ON p.id = m.person_id JOIN users u ON u.person_id = p.id
               WHERE m.family_id = %s AND m.person_id <> %s AND m.role IN ('editor', 'storyteller')
               ORDER BY p.first_name""",
            (family_id, keeper_id))
        return cur.fetchall()


def hand_over(family_id, keeper_id, new_keeper_id):
    """Make someone else the Keeper. The old Keeper becomes an Editor."""
    if new_keeper_id not in [p["id"] for p in keeper_candidates(family_id, keeper_id)]:
        raise AccountError("Choose someone in the tree who has their own account.")
    if role_in(keeper_id, family_id) != "keeper":
        raise AccountError("Only the Keeper can hand the tree over.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("UPDATE members SET role = 'keeper', note = NULL WHERE family_id = %s AND person_id = %s",
                    (family_id, new_keeper_id))
        cur.execute("UPDATE members SET role = 'editor', note = NULL WHERE family_id = %s AND person_id = %s",
                    (family_id, keeper_id))
    conn.commit()


def leave_family(person_id, family_id):
    """Stop being a member of a tree. They stay on it as a relative, just without access."""
    role = role_in(person_id, family_id)
    if role is None or role == "pending":
        raise AccountError("You're not in that tree.")
    if role == "keeper":
        raise AccountError("You're the Keeper. Hand the tree over to someone before you leave.")
    if len(families_of(person_id)) <= 1:
        raise AccountError("This is your only tree. To leave it, delete your account instead.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM members WHERE family_id = %s AND person_id = %s", (family_id, person_id))
    conn.commit()


def delete_account(user_id, password, families, people):
    """Delete an account. families are the trees going with it (ones nobody else has an account in)
    and people are those only in those trees. Everyone else's trees are left as they are."""
    from memories import delete_story_with, remove_upload   # memories imports this module

    user = get_user(user_id)
    _check_password(user, password)
    families, people = list(families), list(people)

    conn = get_db()
    with conn.cursor() as cur:
        # stories shared in the trees that are going, and stories only about people who are going
        cur.execute(
            """SELECT s.id FROM stories s
               WHERE s.family_id = ANY(%s)
                  OR (EXISTS (SELECT 1 FROM story_subjects WHERE story_id = s.id)
                      AND NOT EXISTS (SELECT 1 FROM story_subjects
                                      WHERE story_id = s.id AND NOT (person_id = ANY(%s))))""",
            (families, people))
        for story in cur.fetchall():
            delete_story_with(cur, story["id"])
        cur.execute("UPDATE stories SET teller_id = NULL WHERE teller_id = ANY(%s)", (people,))
        cur.execute(
            "UPDATE stories SET place_id = NULL WHERE place_id IN (SELECT id FROM places WHERE family_id = ANY(%s))",
            (families,))

        cur.execute("SELECT photo FROM people WHERE id = ANY(%s) AND photo IS NOT NULL", (people,))
        files = [row["photo"] for row in cur.fetchall()]
        cur.execute("SELECT image FROM records WHERE family_id = ANY(%s) AND image IS NOT NULL", (families,))
        files += [row["image"] for row in cur.fetchall()]

        cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
        cur.execute("DELETE FROM members WHERE person_id = %s", (user["person_id"],))
        cur.execute("UPDATE people SET spouse_id = NULL WHERE spouse_id = ANY(%s)", (people,))
        # places, records, journeys, events, lines and members go with each tree
        cur.execute("DELETE FROM families WHERE id = ANY(%s)", (families,))
        cur.execute("DELETE FROM people WHERE id = ANY(%s)", (people,))
        for path in files:
            remove_upload(cur, path)
    conn.commit()


# ---------- The tree's name and interview questions ----------

def rename_family(family_id, name):
    name = " ".join(name.split())[:80]
    if not name:
        raise AccountError("Give your tree a name.")
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("UPDATE families SET name = %s WHERE id = %s", (name, family_id))
    conn.commit()
    return name


def save_questions(family_id, text):
    """The recorder's questions for this tree, one per line. Empty goes back to the starting list."""
    questions = [" ".join(line.split())[:200] for line in text.splitlines() if line.strip()][:40]
    conn = get_db()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM family_questions WHERE family_id = %s", (family_id,))
        for position, question in enumerate(questions):
            cur.execute("INSERT INTO family_questions (family_id, position, text) VALUES (%s, %s, %s)",
                        (family_id, position, question))
    conn.commit()
    return questions
