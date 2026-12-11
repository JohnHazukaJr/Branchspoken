"""Works out relationships, story counts and page data from the family data.

Each request gets its own FamilyState, kept on flask.g, holding only the trees
the signed-in person belongs to. Nothing is shared between requests, so a
worker can serve several at once.
"""

import math
from contextlib import contextmanager
from datetime import datetime, timezone

from flask import g, has_app_context

import db


class FamilyState:
    """Everything one request knows about the family, read from the database once."""

    def __init__(self, data=None, viewer_id=None, viewer_roles=None):
        data = data or {}
        self.people = data.get("people", {})
        self.families = data.get("families", {})
        self.stories = data.get("stories", {})
        self.records = data.get("records", {})
        self.places = data.get("places", {})
        self.journeys = data.get("journeys", [])
        self.events = data.get("events", [])
        self.members = data.get("members", [])
        self.questions = data.get("questions", [])
        self.family_questions = data.get("family_questions", {})

        # who is signed in, and their role in each tree (pending invites included)
        self.viewer_id = viewer_id
        self.viewer_roles = viewer_roles or {}
        # the trees the viewer belongs to. Nobody outside them is shown to the viewer.
        self.viewer_families = [f for f, role in self.viewer_roles.items()
                                if role != "pending" and f in self.families]

        # worked out on first use, once per request
        self.layouts = {}
        self.ancestors = {}
        self.cache = {}
        self._visible = None

    @property
    def visible(self):
        """Everyone in the viewer's trees, drawn on them or members of them."""
        if self._visible is None:
            found = set()
            if self.viewer_families:
                with using(self):
                    for family_id in self.viewer_families:
                        found |= tree_and_members(family_id)
            self._visible = found
        return self._visible

    def members_of(self, family_id):
        """Everyone who belongs to a tree, invites included."""
        if "members" not in self.cache:
            by_family = {}
            for m in self.members:
                by_family.setdefault(m["family"], set()).add(m["person"])
            self.cache["members"] = by_family
        return self.cache["members"].get(family_id, set())


_EMPTY = FamilyState()


def _s():
    """The family data for this request."""
    if has_app_context():
        return g.get("family_state") or _EMPTY
    return _EMPTY


def state():
    return _s()


def load(viewer_id=None, family_ids=None):
    """Read a FamilyState from the database: the viewer's own trees, or the trees asked for."""
    roles = db.viewer_roles(viewer_id) if viewer_id else {}
    if family_ids is None:
        family_ids = [f for f, role in roles.items() if role != "pending"]
    data = db.load_family_data(family_ids, viewer_id)
    return FamilyState(data, viewer_id, roles)


def refresh(viewer_id=None):
    """Load the viewer's trees for this request so new stories show up right away."""
    g.family_state = load(viewer_id)
    return g.family_state


@contextmanager
def using(other):
    """Work something out with another FamilyState for a moment, like a tree the viewer is joining."""
    before = g.get("family_state")
    g.family_state = other
    try:
        yield other
    finally:
        g.family_state = before


def can_see(person_id):
    return person_id in _s().visible


def families_with(person_id):
    """The viewer's trees that include this person, on the tree or as a member."""
    return [f for f in _s().viewer_families
            if person_id in tree_people(f) or person_id in _s().members_of(f)]


def can_add_relatives(person_id):
    """Keepers and Editors can add relatives to anyone in their trees."""
    return any(_s().viewer_roles.get(f) in ("keeper", "editor") for f in families_with(person_id))


def can_edit_person(person_id):
    """Keepers and Editors can edit anyone in their trees, everyone can edit themselves."""
    return person_id == _s().viewer_id or can_add_relatives(person_id)


def can_edit_story(story_id):
    """Whoever told the story, or a Keeper or Editor of a tree it's about."""
    story = _s().stories.get(story_id)
    if not story or not can_see_story(story_id):
        return False
    if story["teller"] == _s().viewer_id:
        return True
    return can_tend(story["family"])


def can_tend(family_id):
    """Keepers and Editors look after a tree's timeline, map and shoebox."""
    return _s().viewer_roles.get(family_id) in ("keeper", "editor")


def unplaced_members(family_id, exclude=()):
    """Members who aren't drawn on the tree yet, like an accepted invite, to place as a relative."""
    on_tree = tree_people(family_id)
    ids = [m["person"] for m in _s().members
           if m["family"] == family_id and m["person"] not in on_tree and m["person"] not in exclude]
    return [get_person(pid) for pid in ids]


def tree_and_members(family_id):
    """Everyone drawn on a tree, plus its members who aren't drawn yet."""
    return tree_people(family_id) | _s().members_of(family_id)


def can_see_story(story_id):
    """Stories stay with the tree they were shared in."""
    story = _s().stories.get(story_id)
    return bool(story) and story["family"] in _s().viewer_families


def can_see_media(path):
    """True if an uploaded file belongs to a story, person or archive record the viewer can see."""
    s = _s()
    if "media" not in s.cache:
        seen = set()
        for sid, story in s.stories.items():
            if can_see_story(sid):
                seen.update(p for p in (story.get("audio"), story.get("photo")) if p)
        seen.update(p["photo"] for pid, p in s.people.items() if p.get("photo") and can_see(pid))
        seen.update(r["image"] for rid, r in s.records.items() if r.get("image") and can_see_record(rid))
        s.cache["media"] = seen
    return path in s.cache["media"]


# ---------- People ----------

def get_person(person_id):
    """A person with their id and display names filled in, or None."""
    if person_id not in _s().people:
        return None
    p = dict(_s().people[person_id], id=person_id)
    p["name"] = f"{p['first']} {p['last']}"
    p["pronoun"] = {"f": "her", "m": "his"}.get(p["sex"], "their")
    p["object"] = {"f": "her", "m": "him"}.get(p["sex"], "them")
    return p


def parents_of(person_id):
    return _s().people[person_id].get("parents", [])


def all_children_of(person_id):
    kids = [pid for pid, p in _s().people.items() if person_id in p.get("parents", [])]
    return sorted(kids, key=lambda pid: _s().people[pid]["born"] or 9999)


def siblings_of(person_id):
    mine = set(parents_of(person_id))
    if not mine:
        return []
    return [pid for pid, p in _s().people.items()
            if pid != person_id and mine & set(p.get("parents", []))]


def spouse_of(person_id):
    return _s().people[person_id].get("spouse")


# ---------- Relationships ----------

# (male, female, neutral) - the neutral word is used when sex isn't set
WORDS = {
    "spouse": ("husband", "wife", "spouse"),
    "parent": ("father", "mother", "parent"),
    "child": ("son", "daughter", "child"),
    "sibling": ("brother", "sister", "sibling"),
    "half-sibling": ("half-brother", "half-sister", "half-sibling"),
    "aunt-uncle": ("uncle", "aunt", "aunt or uncle"),
    "niece-nephew": ("nephew", "niece", "niece or nephew"),
    "step-parent": ("stepfather", "stepmother", "stepparent"),
    "step-child": ("stepson", "stepdaughter", "stepchild"),
    "step-sibling": ("stepbrother", "stepsister", "stepsibling"),
    "parent-in-law": ("father-in-law", "mother-in-law", "parent-in-law"),
    "sibling-in-law": ("brother-in-law", "sister-in-law", "sibling-in-law"),
    "child-in-law": ("son-in-law", "daughter-in-law", "child-in-law"),
}

ORDINALS = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
TIMES = {1: "once", 2: "twice", 3: "three times"}

def _word(kind, person_id):
    male, female, neutral = WORDS[kind]
    return {"m": male, "f": female}.get(_s().people[person_id]["sex"], neutral)


def _side(parent_id):
    sex = _s().people[parent_id]["sex"]
    if sex in ("m", "f"):
        return "father's side" if sex == "m" else "mother's side"
    return f"{_s().people[parent_id]['first']}'s side"


def _ancestors(person_id):
    """{ancestor: how many generations up}, starting with the person themselves at 0."""
    if person_id not in _s().ancestors:
        found, level, generation = {}, [person_id], 0
        while level:
            for pid in level:
                found.setdefault(pid, generation)
            level = [p for pid in level for p in parents_of(pid) if p not in found]
            generation += 1
        _s().ancestors[person_id] = found
    return _s().ancestors[person_id]


def _blood(from_id, to_id):
    """How two people are related by blood: (generations up from from_id to the
    closest shared ancestor, generations down from there to to_id, side), or None."""
    mine, theirs = _ancestors(from_id), _ancestors(to_id)
    shared = mine.keys() & theirs.keys()
    if not shared:
        return None
    closest = min(shared, key=lambda a: (mine[a] + theirs[a], mine[a]))
    up, down = mine[closest], theirs[closest]

    # grandparents, aunts and cousins are on one parent's side
    side = None
    if up >= 2:
        for parent in parents_of(from_id):
            if _ancestors(parent).get(closest) == up - 1:
                side = _side(parent)
                break
    return up, down, side


def _generations(count, kind, person_id):
    """parent, grandparent, great-grandparent, great-great-grandparent... (or child)."""
    word = _word(kind, person_id)
    if count == 1:
        return word
    return "great-" * (count - 2) + "grand" + word


def _blood_word(from_id, to_id, up, down):
    if up == 0:
        return _generations(down, "child", to_id)
    if down == 0:
        return _generations(up, "parent", to_id)
    if up == 1 and down == 1:
        mine, theirs = set(parents_of(from_id)), set(parents_of(to_id))
        # half-siblings each have a parent the other doesn't
        return _word("half-sibling" if mine - theirs and theirs - mine else "sibling", to_id)
    if down == 1:
        return "great-" * (up - 2) + _word("aunt-uncle", to_id)
    if up == 1:
        return "great-" * (down - 2) + _word("niece-nephew", to_id)

    degree, removed = min(up, down) - 1, abs(up - down)
    word = "cousin" if degree == 1 else f"{ORDINALS.get(degree, f'{degree}th')} cousin"
    if removed:
        word += f" {TIMES.get(removed, f'{removed} times')} removed"
    return word


def relation(from_id, to_id):
    """What to_id is to from_id, e.g. ("grandmother", "father's side").

    The side is given for grandparents, aunts, uncles and cousins, the relatives
    who come through one parent. Anyone without a word of their own is described
    through the person in between, like "wife's cousin".
    """
    if from_id == to_id:
        return ("you", None)
    spouse = spouse_of(from_id)
    if spouse == to_id:
        return (_word("spouse", to_id), None)

    blood = _blood(from_id, to_id)
    if blood:
        up, down, side = blood
        return (_blood_word(from_id, to_id, up, down), side)

    # step-family: a parent's husband or wife, their children, and a husband or wife's children
    my_parents = parents_of(from_id)
    if any(spouse_of(p) == to_id for p in my_parents):
        return (_word("step-parent", to_id), None)
    if spouse and spouse in parents_of(to_id):
        return (_word("step-child", to_id), None)
    if any(spouse_of(p) and spouse_of(p) in parents_of(to_id) for p in my_parents):
        return (_word("step-sibling", to_id), None)

    # in-laws through my husband or wife
    if spouse:
        theirs = _blood(spouse, to_id)
        if theirs:
            up, down, _ = theirs
            if (up, down) == (1, 0):
                return (_word("parent-in-law", to_id), None)
            if (up, down) == (1, 1):
                return (_word("sibling-in-law", to_id), None)
            return (f"{_word('spouse', spouse)}'s {_blood_word(spouse, to_id, up, down)}", None)

    # in-laws through their husband or wife, who is my relative
    their_spouse = spouse_of(to_id)
    if their_spouse:
        mine = _blood(from_id, their_spouse)
        if mine:
            up, down, side = mine
            if (up, down) == (0, 1):
                return (_word("child-in-law", to_id), None)
            if (up, down) == (1, 1):
                return (_word("sibling-in-law", to_id), None)
            if down == 1 and up >= 2:
                # an aunt's husband is an uncle too
                return ("great-" * (up - 2) + _word("aunt-uncle", to_id), side)
            relative = _blood_word(from_id, their_spouse, up, down)
            return (f"{relative}'s {_word('spouse', to_id)}", None)

    return ("relative", None)


# how the invite form's choices fit the words relation() gives
INVITE_RELATIONSHIPS = {
    **{w: "grandparent" for w in ("grandfather", "grandmother", "grandparent",
                                  "great-grandfather", "great-grandmother", "great-grandparent")},
    **{w: "parent" for w in ("father", "mother", "parent")},
    **{w: "aunt-uncle" for w in ("uncle", "aunt", "aunt or uncle")},
    **{w: "sibling" for w in ("brother", "sister", "sibling")},
    "cousin": "cousin",
}


def relation_to_viewer(person_id):
    """'Your grandmother · father's side', 'Your sister' or 'This is you'."""
    word, side = relation(_s().viewer_id, person_id)
    if word == "you":
        return "This is you"
    label = f"Your {word}" if word != "relative" else "Your relative"
    return f"{label} · {side}" if side else label


# ---------- Stories ----------

VERBS = {"voice": "Told by", "text": "Written by", "photo": "Shared by", "record": "Narrated"}


def _build_story(story_id):
    s = dict(_s().stories[story_id], id=story_id)
    s["subjects"] = [get_person(pid) for pid in s["subjects"]]
    s["main"] = s["subjects"][0]
    s["teller"] = get_person(s["teller"]) if s["teller"] else None
    s["verb"] = VERBS[s["type"]]
    s["records"] = [dict(_s().records[rid], id=rid) for rid in s.get("records", [])]

    # "her daughter": how the teller is related to the main person
    s["teller_role"] = None
    if s["teller"] and s["teller"]["id"] != s["main"]["id"]:
        word, _ = relation(s["main"]["id"], s["teller"]["id"])
        if word != "relative":
            s["teller_role"] = f"{s['main']['pronoun']} {word}"

    # record stories have no teller: "Narrated from her birth record"
    if s["type"] == "record" and s["records"]:
        s["narrated"] = f"Narrated from {s['main']['pronoun']} {s['records'][0]['title'].lower()}"

    return s


def _story_index():
    """Every story the viewer can see, built once per request, newest first,
    with who each is about and who told it."""
    s = _s()
    if "stories" not in s.cache:
        ids = sorted(s.stories, key=lambda sid: s.stories[sid]["added"], reverse=True)
        ids = [sid for sid in ids if can_see_story(sid)]
        built = {sid: _build_story(sid) for sid in ids}
        about, told = {}, {}
        for position, sid in enumerate(ids):
            for person in built[sid]["subjects"]:
                about.setdefault(person["id"], []).append(position)
            if built[sid]["teller"]:
                told.setdefault(built[sid]["teller"]["id"], []).append(position)
        s.cache["stories"] = {"ids": ids, "built": built, "about": about, "told": told}
    return s.cache["stories"]


def _copies(index, positions):
    """Fresh copies, so a page can add to a story without changing it for the rest of the request."""
    return [dict(index["built"][index["ids"][i]]) for i in sorted(set(positions))]


def get_story(story_id):
    """A story with its people looked up and its byline worked out, or None."""
    if story_id not in _s().stories:
        return None
    index = _story_index()
    if story_id in index["built"]:
        return dict(index["built"][story_id])
    return _build_story(story_id)


def all_stories():
    """Every story the viewer can see, newest first."""
    index = _story_index()
    return _copies(index, range(len(index["ids"])))


STORY_TYPES = ["voice", "photo", "record", "text"]


def search_text(story):
    """What a story can be found by: its title, people, place and when it happened."""
    people = [p["name"] for p in story["subjects"]]
    if story["teller"]:
        people.append(story["teller"]["name"])
    place = _s().places.get(story.get("place"))
    words = [story["title"], *people, place["name"] if place else "",
             story.get("era") or "", str(story.get("year") or "")]
    return " ".join(w for w in words if w).lower()


def story_matches(story, story_type="", search=""):
    """True if the story is of that type and has every word searched for."""
    if story_type and story["type"] != story_type:
        return False
    text = search_text(story)
    return all(word in text for word in search.lower().split())


def other_versions(story_id):
    """The other tellings of the same story: the first one and every "Remember it differently?" reply."""
    first = _s().stories[story_id].get("reply_to") or story_id
    return [s for s in all_stories()
            if s["id"] != story_id and (s["id"] == first or s.get("reply_to") == first)]


def stories_about(*person_ids):
    index = _story_index()
    return _copies(index, [i for pid in person_ids for i in index["about"].get(pid, [])])


def stories_told_by(person_id):
    index = _story_index()
    return _copies(index, index["told"].get(person_id, []))


def storytellers():
    return set(_story_index()["told"])


# ---------- Relative profile ----------

def profile(person_id):
    person = get_person(person_id)
    if not person:
        return None

    stories = stories_about(person_id)
    tellers = {s["teller"]["id"] for s in stories if s["teller"]}
    voice_minutes = sum(s.get("minutes", 0) for s in stories if s["type"] == "voice")

    family = []
    if spouse_of(person_id):
        if can_see(spouse_of(person_id)):
            family.append((_word("spouse", spouse_of(person_id)).capitalize(), [get_person(spouse_of(person_id))]))
    for label, ids in [("Parents", parents_of(person_id)),
                       ("Brothers and sisters", siblings_of(person_id)),
                       ("Children", all_children_of(person_id)),
                       ("Grandchildren", [g for c in all_children_of(person_id) for g in all_children_of(c)])]:
        ids = [pid for pid in ids if can_see(pid)]
        if ids:
            family.append((label, [get_person(pid) for pid in ids]))

    # someone living on the tree who isn't on Branch Spoken yet can be invited
    invite = None
    members_here = {m["person"] for m in _s().members if m["family"] in families_with(person_id)}
    if person_id != _s().viewer_id and "died" not in _s().people[person_id] and person_id not in members_here:
        word, _ = relation(_s().viewer_id, person_id)
        invite = {"name": person["name"], "relationship": INVITE_RELATIONSHIPS.get(word, "other")}

    # suggest asking a living child (or the husband or wife) for a story
    ask = None
    for pid in all_children_of(person_id) + [spouse_of(person_id)]:
        if pid and pid != _s().viewer_id and can_see(pid) and "died" not in _s().people[pid]:
            asker = get_person(pid)
            word, _ = relation(person_id, pid)
            ask = {"person": asker, "text": f"{asker['first']} is {person['pronoun']} {word}. "
                                            f"Ask {asker['object']} for a story about {person['first']}?"}
            break

    return {
        "person": person,
        "relation": relation_to_viewer(person_id),
        "stories": stories,
        "teller_count": len(tellers),
        "voice_minutes": voice_minutes,
        "family": family,
        "ask": ask,
        "invite": invite,
        "can_edit": can_edit_person(person_id),
        "can_add": can_add_relatives(person_id),
        # which "+ relative" buttons make sense for this person
        "add_options": {
            "parent": len(parents_of(person_id)) < 2,
            "child": True,
            "spouse": not spouse_of(person_id),
            "sibling": bool(parents_of(person_id)),
        },
    }


# ---------- Family tree ----------
#
# Each family line starts at one person (a row in family_branches) and is drawn
# downward through their children. Where two lines meet, because someone from one
# line married someone from another, the couple gets their own section and their
# children are drawn there, so nobody appears twice.

def line_title(person_id):
    """'The Millers', 'The Sullivans', 'The Holmes'."""
    last = _s().people[person_id]["last"]
    return f"The {last}es" if last.endswith(("s", "x", "z", "ch", "sh")) else f"The {last}s"


def _descendants(person_id):
    """A person and everyone descended from them."""
    found, waiting = set(), [person_id]
    while waiting:
        pid = waiting.pop()
        if pid not in found:
            found.add(pid)
            waiting.extend(all_children_of(pid))
    return found


def _layout(family_id):
    """Who goes where on a family's tree, as person ids only.

    Returns (branches, meets, everyone drawn). A node is {"ids": [...], "children": [...]}.
    """
    if family_id not in _s().layouts:
        _s().layouts[family_id] = _work_out_layout(family_id)
    return _s().layouts[family_id]


def _work_out_layout(family_id):
    family = _s().families[family_id]
    roots = [b for b in family["branches"] if b["root"] in _s().people]
    lines = {b["root"]: _descendants(b["root"]) for b in roots}

    def lines_of(pid):
        return {root for root, people in lines.items() if pid in people}

    # couples whose two halves come from different lines
    couples = []
    if family.get("meet") and all(pid in _s().people for pid in family["meet"]):
        couples.append(tuple(family["meet"]))
    for people in lines.values():
        for pid in people:
            spouse = spouse_of(pid)
            if (spouse and spouse in _s().people and lines_of(spouse) and not lines_of(pid) & lines_of(spouse)
                    and {pid, spouse} not in [set(c) for c in couples]):
                couples.append((pid, spouse))
    # oldest generation first
    couples.sort(key=lambda c: min(_s().people[p]["born"] or 9999 for p in c))
    in_couple = {pid for c in couples for pid in c}
    drawn = set()

    def kids_of(ids):
        """Children to draw under these people. A meeting couple's children are drawn with that couple."""
        kids = []
        for pid in ids:
            for kid in all_children_of(pid):
                parents = set(parents_of(kid))
                belongs_elsewhere = any(parents == set(c) and set(c) != set(ids) for c in couples)
                if kid not in kids and kid not in drawn and not belongs_elsewhere:
                    kids.append(kid)
        return sorted(kids, key=lambda pid: _s().people[pid]["born"] or 9999)

    def build(pid):
        ids = [pid]
        spouse = spouse_of(pid)
        if spouse and spouse in _s().people and spouse not in drawn and pid not in in_couple:
            ids.append(spouse)
        drawn.update(ids)
        return {"ids": ids, "children": [build(kid) for kid in kids_of(ids) if kid not in drawn]}

    branches = []
    for b in roots:
        if b["root"] not in drawn:
            branches.append({"side": b["side"], "root_id": b["root"], "root": build(b["root"])})

    meets = []
    for couple in couples:
        drawn.update(couple)
        # the line each of them comes from, for "Where the Millers and Sullivans meet"
        came_from = [min(lines_of(pid), key=list(lines).index) if lines_of(pid) else pid for pid in couple]
        # someone whose parents already joined two lines, like a grandchild marrying in
        mixed = [len(lines_of(pid)) > 1 for pid in couple]
        node = {"ids": list(couple), "lines": came_from, "mixed": mixed, "children": []}
        node["children"] = [build(kid) for kid in kids_of(couple) if kid not in drawn]
        meets.append(node)

    # safety net: anyone joined to the tree who didn't fit above still gets drawn
    on_tree = set().union(*lines.values()) if lines else set()
    on_tree |= {spouse_of(pid) for pid in on_tree if spouse_of(pid) in _s().people}
    for pid in sorted(on_tree - drawn, key=lambda p: _s().people[p]["born"] or 9999):
        if pid not in drawn:
            branches.append({"side": _s().people[pid]["side"], "root_id": pid, "root": build(pid)})

    return branches, meets, drawn


def tree_people(family_id):
    """Everyone drawn on a family's tree."""
    return _layout(family_id)[2]


def _node(person_ids):
    people = [get_person(pid) for pid in person_ids]
    years = " · ".join(f"b. {p['born']}" for p in people if p["born"])
    return {
        "people": people,
        "years": years,
        "story_count": len({i for pid in person_ids for i in _story_index()["about"].get(pid, [])}),
        "is_viewer": _s().viewer_id in person_ids,
    }


def _decorate(node):
    """Fill a layout node in with names, years and story counts for the page."""
    full = _node(node["ids"])
    full["children"] = [_decorate(child) for child in node["children"]]
    return full


def family_tree(family_id):
    family = _s().families.get(family_id)
    if not family:
        return None

    branches, meets, people = _layout(family_id)
    married = family.get("married")
    meet_couple = set(family.get("meet") or [])

    sections = []
    for b in branches:
        sections.append({"side": b["side"], "title": line_title(b["root_id"]), "root": _decorate(b["root"])})

    joins = []
    for m in meets:
        couple = _decorate(m)
        if set(m["ids"]) == meet_couple and married:
            couple["years"] = f"married {married}"
        names = [line_title(pid).removeprefix("The ") for pid in m["lines"]]
        if m["mixed"] == [False, False]:
            title = f"Where the {' and '.join(dict.fromkeys(names))} meet"
        elif False in m["mixed"]:
            # one of them comes from a single line, which joins the family here
            title = f"Where the {names[m['mixed'].index(False)]} join in"
        else:
            title = f"Where {' and '.join(get_person(pid)['first'] for pid in m['ids'])} meet"
        joins.append({"couple": couple, "title": title})

    stories = [s for s in all_stories() if people & {p["id"] for p in s["subjects"]}]

    # each line's name sits above where it starts on the drawing
    drawing = tree_drawing(family_id)
    if drawing:
        spots = {n["unit"]: n for n in drawing["nodes"]}
        for section, unit in zip(sections, drawing["branch_units"]):
            section["left"], section["top"] = spots[unit]["left"], spots[unit]["top"]
        for node in drawing["nodes"]:
            if node["meet"]:
                node["join"] = joins[node["unit"]]

    return {
        "id": family_id,
        "name": family["name"],
        "branches": sections,
        "meets": joins,
        "drawing": drawing,
        "people_count": len(people),
        "story_count": len(stories),
        "latest": _latest_by_branch(stories, [b["root"] for b in branches] + meets),
    }


def _ids_under(node):
    return set(node["ids"]).union(*(_ids_under(child) for child in node["children"]))


def _latest_by_branch(stories, nodes, count=3):
    """The newest story from each branch of the tree, then the newest of the rest."""
    latest = []
    for node in nodes:
        branch = _ids_under(node)
        newest = next((s for s in stories if s not in latest and branch & {p["id"] for p in s["subjects"]}), None)
        if newest:
            latest.append(newest)
    latest = sorted(latest, key=lambda s: s["added"], reverse=True)[:count]
    latest += [s for s in stories if s not in latest][:count - len(latest)]
    return latest


# ---------- Drawing the tree ----------
#
# The layout above says who sits under whom. Here everyone gets one spot on a
# single connected drawing: a row for each generation, the family lines side by
# side, and the couple where two lines meet drawn once, between them. Spots are
# in drawing units, 100 to a person, and tree.html turns them into percentages.

PERSON = 100        # one person's width
GAP = 22            # space between neighbors
ROW = 190           # one generation, avatar top to avatar top
TOP = 64            # room above the oldest generation for the family names
AVATAR_MIDDLE = 30  # where a branch leaves a parent, behind their picture
LEAVES_MAX = 6      # leaves on one branch; more stories still count
BOND_LEAVES_MAX = 3 # leaves on a couple's line, for those with no branch leading to them


def _units(family_id):
    """The layout as one graph: a unit is a person or couple, drawn once.

    Returns (units, edges, branch_units). An edge is (parent unit, child unit,
    the person in the child unit it leads to)."""
    branches, meets, _ = _layout(family_id)
    units, edges, meet_of = [], [], {}
    for m in meets:
        units.append({"ids": list(m["ids"]), "meet": True})
        for pid in m["ids"]:
            meet_of[pid] = len(units) - 1

    def add(node, parent):
        ids = node["ids"]
        if len(ids) == 1 and ids[0] in meet_of:
            # someone who married into another line: their couple is drawn where the lines meet
            index = meet_of[ids[0]]
        else:
            units.append({"ids": list(ids), "meet": False})
            index = len(units) - 1
        if parent is not None:
            edges.append((parent, index, ids[0]))
        for child in node["children"]:
            add(child, index)
        return index

    branch_units = [add(b["root"], None) for b in branches]
    for m in meets:
        for child in m["children"]:
            add(child, meet_of[m["ids"][0]])
    return units, edges, branch_units


def _person_lines(family_id):
    """Which family line each person is drawn in: 'a', 'b' (alternating), or 'meet' for both."""
    branches = _layout(family_id)[0]
    lines = [(("a", "b")[i % 2], _descendants(b["root_id"])) for i, b in enumerate(branches)]

    def line_of(pid):
        found = {name for name, people in lines if pid in people}
        return found.pop() if len(found) == 1 else ("meet" if found else None)

    found = {}
    for pid in _s().people:
        found[pid] = line_of(pid)
    for pid, line in list(found.items()):
        if line is None:
            # married in: drawn in their husband's or wife's colors
            found[pid] = found.get(spouse_of(pid)) or "meet"
    return found


def _bezier(p0, p1, p2, p3, t):
    """A point on a curve and the direction it's heading, in degrees."""
    u = 1 - t
    x = u**3 * p0[0] + 3 * u**2 * t * p1[0] + 3 * u * t**2 * p2[0] + t**3 * p3[0]
    y = u**3 * p0[1] + 3 * u**2 * t * p1[1] + 3 * u * t**2 * p2[1] + t**3 * p3[1]
    dx = 3 * u**2 * (p1[0] - p0[0]) + 6 * u * t * (p2[0] - p1[0]) + 3 * t**2 * (p3[0] - p2[0])
    dy = 3 * u**2 * (p1[1] - p0[1]) + 6 * u * t * (p2[1] - p1[1]) + 3 * t**2 * (p3[1] - p2[1])
    return x, y, math.degrees(math.atan2(dy, dx))


def tree_drawing(family_id):
    """Where everyone goes on the tree page, and the branches between them."""
    units, edges, branch_units = _units(family_id)
    if not units:
        return None
    count = len(units)
    parents = [[] for _ in units]
    kids = [[] for _ in units]
    for parent, child, pid in edges:
        parents[child].append(parent)
        kids[parent].append((child, pid))

    # rows: children below their parents, and someone with no parents on the
    # tree (like an in-law's mother) one row above their children
    row = [0] * count
    for _ in range(count + 1):
        changed = False
        for parent, child, _pid in edges:
            if row[child] < row[parent] + 1:
                row[child], changed = row[parent] + 1, True
        for u in range(count):
            if not parents[u] and kids[u]:
                want = min(row[c] for c, _pid in kids[u]) - 1
                if want > row[u]:
                    row[u], changed = want, True
        if not changed:
            break

    # left to right: each family line in turn, children under their parents, and a
    # couple where two lines meet placed at the edge of the first line, beside the next
    x = [0.0] * count
    placed = set()
    edge_of_row = {}
    cursor = 0.0

    def width(u):
        return PERSON * len(units[u]["ids"])

    def spot(u, pid):
        return x[u] - width(u) / 2 + PERSON * (units[u]["ids"].index(pid) + 0.5)

    def place(u, via=None):
        nonlocal cursor
        placed.add(u)
        if via and units[u]["meet"]:
            # the partner whose line is drawn first sits on that side
            units[u]["ids"].remove(via)
            units[u]["ids"].insert(0, via)
        already = [k for k in kids[u] if k[0] in placed]
        joining = [k for k in kids[u] if k[0] not in placed and len(parents[k[0]]) > 1]
        rest = [k for k in kids[u] if k not in already and k not in joining]
        for child, pid in rest + joining:
            if child not in placed:
                place(child, pid)
        w = width(u)
        if kids[u]:
            spots = [spot(child, pid) for child, pid in kids[u]]
            centre = (min(spots) + max(spots)) / 2
        else:
            centre = cursor + w / 2
        centre = max(centre, edge_of_row.get(row[u], -math.inf) + GAP + w / 2)
        x[u] = centre
        edge_of_row[row[u]] = centre + w / 2
        cursor = max(cursor, centre + w / 2 + GAP)

    for u in branch_units + list(range(count)):
        if u not in placed and not parents[u]:
            place(u)
    for u in range(count):
        if u not in placed:
            place(u)

    left = min(x[u] - width(u) / 2 for u in range(count)) - GAP
    right = max(x[u] + width(u) / 2 for u in range(count)) + GAP
    rows = max(row) + 1
    drawing_width = right - left
    drawing_height = TOP + (rows - 1) * ROW + 150

    def at(u):
        return x[u] - left, TOP + row[u] * ROW

    line = _person_lines(family_id)
    about = _story_index()["about"]

    def stories_under(u, seen=None):
        seen = seen if seen is not None else set()
        if u in seen:
            return set()
        seen.add(u)
        found = {i for pid in units[u]["ids"] for i in about.get(pid, [])}
        for child, _pid in kids[u]:
            found |= stories_under(child, seen)
        return found

    limbs = []
    for parent, child, pid in edges:
        (px, py), (cx, cy) = at(parent), at(child)
        cx += spot(child, pid) - x[child]
        start, end = (px, py + AVATAR_MIDDLE), (cx, cy + 4)
        bend = (end[1] - start[1]) * 0.55
        c1, c2 = (start[0], start[1] + bend), (end[0], end[1] - bend)
        leaves = []
        n = min(len(about.get(pid, [])), LEAVES_MAX)
        for k in range(n):
            t = 0.55 if n == 1 else 0.32 + 0.5 * k / (n - 1)
            lx, ly, heading = _bezier(start, c1, c2, end, t)
            side = 1 if k % 2 == 0 else -1
            leaves.append({"x": round(lx, 1), "y": round(ly, 1), "angle": round(heading + side * 55)})
        thickness = 2.5 + min(math.sqrt(len(stories_under(child))) * 1.1, 4.5)
        limbs.append({
            "d": "M{:.1f} {:.1f}C{:.1f} {:.1f} {:.1f} {:.1f} {:.1f} {:.1f}".format(*start, *c1, *c2, *end),
            "line": line.get(pid, "meet"), "width": round(thickness, 1), "leaves": leaves,
        })

    # a couple is joined by a short line between their pictures. Someone with no
    # branch leading to them, like the oldest couple, grows their leaves there
    led_to = {pid for _parent, _child, pid in edges}
    bonds = []
    for u in range(count):
        ids = units[u]["ids"]
        if len(ids) == 2:
            ux, uy = at(u)
            y = uy + AVATAR_MIDDLE
            for side, pid in ((-1, ids[0]), (1, ids[1])):
                leaves = []
                n = 0 if pid in led_to else min(len(about.get(pid, [])), BOND_LEAVES_MAX)
                for k in range(n):
                    # between the pictures, pointing up and down in turn
                    lx = ux + side * (10 + 8 * k)
                    leaves.append({"x": round(lx, 1), "y": y, "angle": (-60 if k % 2 == 0 else 60) + (180 if side < 0 else 0)})
                bonds.append({"x1": round(ux + side * PERSON / 2, 1), "x2": round(ux, 1), "y": y,
                              "line": line.get(pid), "leaves": leaves})

    # a soft glow behind each family line, and where they meet
    glows = []
    for name in ("a", "b", "meet"):
        mine = [u for u in range(count) if line.get(units[u]["ids"][0]) == name]
        if mine:
            xs = [at(u)[0] for u in mine]
            ys = [at(u)[1] for u in mine]
            glows.append({"line": name, "cx": round((min(xs) + max(xs)) / 2), "cy": round((min(ys) + max(ys)) / 2 + 50),
                          "rx": round((max(xs) - min(xs)) / 2 + 130), "ry": round((max(ys) - min(ys)) / 2 + 120)})

    nodes = []
    for u in sorted(range(count), key=lambda u: (row[u], x[u])):
        ux, uy = at(u)
        people = []
        for pid in units[u]["ids"]:
            p = get_person(pid)
            born, died = p.get("born"), p.get("died")
            people.append(dict(
                p, line=line.get(pid), stories=len(about.get(pid, [])), is_viewer=pid == _s().viewer_id,
                initials=(p["first"][:1] + p["last"][:1]).upper(),
                years=f"{born}–{died}" if born and died else f"b. {born}" if born else (f"d. {died}" if died else "")))
        nodes.append({"unit": u, "people": people, "meet": units[u]["meet"],
                      "left": round(ux / drawing_width * 100, 3), "top": round(uy / drawing_height * 100, 3)})

    return {
        "width": round(drawing_width), "height": round(drawing_height),
        "slot": round(PERSON / drawing_width * 100, 3),
        "people_wide": round(drawing_width / PERSON, 2),
        "limbs": limbs, "bonds": bonds, "glows": glows, "nodes": nodes,
        "branch_units": branch_units,
    }


def people_only_in(family_ids, leaving=None):
    """Who would be in no tree at all if these trees were deleted and `leaving`
    gave up their memberships: the people to delete along with the trees.

    Looks at every tree on the site, not only the viewer's, so nobody who
    belongs to another family is deleted."""
    def everyone(family_id):
        found = set(tree_people(family_id))
        found |= {m["person"] for m in _s().members if m["family"] == family_id and m["person"] != leaving}
        return found

    with using(load(family_ids=db.all_family_ids())):
        going = set().union(*(everyone(f) for f in family_ids)) if family_ids else set()
        staying = set().union(*(everyone(f) for f in _s().families if f not in family_ids))
    if leaving:
        going.add(leaving)
    return going - staying


# ---------- Timeline ----------

def timeline():
    entries = []
    for pid in _s().people:
        if not can_see(pid) or not _s().people[pid]["born"]:
            continue
        p = get_person(pid)
        entries.append({
            "year": p["born"], "side": p["side"], "title": f"{p['first']} is born",
            "url_person": pid,
            "note": "That's you" if pid == _s().viewer_id else (p["birthplace"] or ""),
        })
    for event in _s().events:
        if event["family"] not in _s().viewer_families:
            continue
        entry = dict(event, can_edit=can_tend(event["family"]))
        if event.get("story") and can_see_story(event["story"]):
            story = get_story(event["story"])
            teller = story["teller"]["first"] if story["teller"] else "a record"
            entry["note"] = entry.get("note") or f"1 {story['type']} story · {teller}"
        else:
            entry.pop("story", None)
        entries.append(entry)

    # births and events in the same year: keep births first
    return sorted(entries, key=lambda e: (e["year"], "url_person" not in e))


def timeline_sides():
    """The two family lines the timeline puts in columns, like [("sullivan", "Sullivan"), ("miller", "Miller")],
    or [] when everyone shares the middle (a family that hasn't split into lines)."""
    if "sides" not in _s().cache:
        _s().cache["sides"] = _work_out_sides()
    return _s().cache["sides"]


def _work_out_sides():
    sides = {}
    for pid in _s().visible:
        side = _s().people[pid]["side"]
        if side != "both":
            sides.setdefault(side, []).append(_s().people[pid]["last"])
    if len(sides) != 2:
        return []
    # the left column is the line drawn second on the tree, as in the original design
    named = [(side, max(set(names), key=names.count)) for side, names in sides.items()]
    return sorted(named, key=lambda s: s[0], reverse=True)


def timeline_title():
    return "Two branches, one century" if timeline_sides() else "Your family through the years"


def side_class(side):
    """'a', 'b' or 'both': which color a family line is drawn in, whatever the family is called.
    The timeline's left column is 'a', so the timeline and map agree."""
    sides = [name for name, _ in timeline_sides()]
    return "ab"[sides.index(side)] if side in sides else "both"


def side_options():
    """The family lines something can belong to, for the timeline and map forms."""
    return [("both", "The whole family")] + [(side, f"The {name} side") for side, name in timeline_sides()]


# ---------- Map ----------

def places():
    result = []
    stories = all_stories()
    for place_id, place in _s().places.items():
        if place["family"] not in _s().viewer_families:
            continue
        count = len([s for s in stories if s.get("place") == place_id])
        result.append(dict(place, id=place_id, story_count=count, pinned=place["lat"] is not None,
                           can_edit=can_tend(place["family"])))
    return result


def get_place(place_id):
    place = _s().places.get(place_id)
    if not place or place["family"] not in _s().viewer_families:
        return None
    return dict(place, id=place_id)


def miles_between(a, b):
    """Distance over the earth's surface between two places with pins, in miles."""
    lat1, lng1, lat2, lng2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def journeys():
    result = []
    for j in _s().journeys:
        if j["family"] not in _s().viewer_families:
            continue
        start, end = _s().places[j["from"]], _s().places[j["to"]]
        pinned = start["lat"] is not None and end["lat"] is not None
        result.append(dict(
            j, story=get_story(j["story"]) if j["story"] and can_see_story(j["story"]) else None,
            start=dict(start, id=j["from"]), end=dict(end, id=j["to"]),
            miles=round(miles_between(start, end)) if pinned else None,
            can_edit=can_tend(j["family"])))
    return result


def get_journey(journey_id):
    return next((j for j in journeys() if j["id"] == journey_id), None)


def get_event(event_id):
    return next((dict(e) for e in _s().events if e["id"] == event_id and e["family"] in _s().viewer_families), None)


def map_summary():
    trips = journeys()
    miles = sum(j["miles"] or 0 for j in trips)
    # rounded, like the distances people remember: "about 4,600 miles"
    return {"homelands": len(places()), "journeys": len(trips),
            "miles": int(round(miles, -2)) if miles >= 1000 else int(round(miles))}


# ---------- Members and invites ----------

def _ago(when):
    """'just now', 'yesterday', '3 days ago', 'last week'..."""
    days = (datetime.now(timezone.utc) - when).days
    if days < 1:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 14:
        return "last week"
    return f"{days // 7} weeks ago"


def members(family_id):
    result = []
    for member in [m for m in _s().members if m["family"] == family_id]:
        person = get_person(member["person"])
        word, _ = relation(_s().viewer_id, person["id"])
        told = stories_told_by(person["id"])
        if member["role"] == "pending" and member.get("invited_at"):
            inviter = member.get("invited_by")
            by = "you" if inviter == _s().viewer_id else (_s().people[inviter]["first"] if inviter in _s().people else None)
            detail = f"invited {_ago(member['invited_at'])}" + (f" by {by}" if by else "")
        elif member.get("note"):
            detail = member["note"]
        else:
            detail = f"{len(told)} {'story' if len(told) == 1 else 'stories'}"
        result.append({
            "person": person,
            "role": member["role"],
            "relation": "You" if word == "you" else word.capitalize(),
            "detail": detail,
            "invited_by": member.get("invited_by"),
        })
    return result


def invite(family_id):
    """What the join page shows once an invite code is found, from a tree the viewer isn't in yet:
    who started it and how big it is, nothing more."""
    preview = FamilyState(db.load_family_data([family_id]), viewer_roles={family_id: "storyteller"})
    with using(preview):
        return _invite(family_id)


def _invite(family_id):
    family = _s().families[family_id]
    keeper = next((m["person"] for m in _s().members
                   if m["family"] == family_id and m["role"] == "keeper"), None)
    tree = family_tree(family_id)
    return {
        "family": family,
        "inviter": get_person(keeper) if keeper else None,
        "people_count": tree["people_count"],
        "story_count": tree["story_count"],
    }


# ---------- Archive ----------

def archive_items(family_id=None):
    """The shoebox: every tree the viewer is in, or just one."""
    return [dict(record, id=rid) for rid, record in _s().records.items()
            if record["family"] in _s().viewer_families and (family_id is None or record["family"] == family_id)]


def archive_counts():
    counts = {}
    for record in archive_items():
        counts[record["kind"]] = counts.get(record["kind"], 0) + 1
    return counts


def stories_in(family_id):
    """The stories shared in one tree, for linking timeline events and journeys to."""
    return [s for s in all_stories() if s["family"] == family_id]


def can_see_record(record_id):
    record = _s().records.get(record_id)
    return bool(record) and record["family"] in _s().viewer_families


def get_record(record_id):
    """A record with the stories that draw on it and its neighbours in the shoebox."""
    if not can_see_record(record_id):
        return None
    items = archive_items()
    position = next(i for i, item in enumerate(items) if item["id"] == record_id)
    return {
        "record": items[position],
        "stories": [s for s in all_stories() if record_id in [r["id"] for r in s["records"]]],
        "previous": items[position - 1] if len(items) > 1 else None,
        "next": items[(position + 1) % len(items)] if len(items) > 1 else None,
    }


def waiting_record():
    used = {r["id"] for s in all_stories() for r in s["records"]}
    for record in archive_items():
        if record.get("waiting") and record["id"] not in used:
            return record
    return None


# ---------- Recorder ----------

def storyteller_options():
    """Living relatives who could be recorded, closest first, then 'me'."""
    options = []
    for pid in _s().people:
        if pid == _s().viewer_id or not can_see(pid) or "died" in _s().people[pid]:
            continue
        person = get_person(pid)
        word, _ = relation(_s().viewer_id, pid)
        options.append({"person": person, "relation": word})
    order = ["grandfather", "grandmother", "father", "mother", "aunt", "uncle"]
    options.sort(key=lambda o: order.index(o["relation"]) if o["relation"] in order else len(order))
    return options


def questions(family_id=None):
    """The recorder's interview questions: the tree's own list, or the ones every tree starts with."""
    own = _s().family_questions.get(family_id)
    return [q["text"] for q in own] if own else _s().questions


def family_questions(family_id):
    """The questions as the Keeper edits them, with ids once the tree has its own list."""
    own = _s().family_questions.get(family_id)
    return own if own else [{"id": None, "text": text} for text in _s().questions]
