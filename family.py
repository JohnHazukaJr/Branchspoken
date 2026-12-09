"""Works out relationships, story counts and page data from the family data."""

import math
from datetime import datetime, timezone

from db import load_family_data

# Who is signed in, set by refresh() from the login session
VIEWER_ID = None

# Filled in from the database by refresh() at the start of every request
PEOPLE, FAMILIES, STORIES, RECORDS, PLACES = {}, {}, {}, {}, {}
JOURNEYS, EVENTS, MEMBERS, QUESTIONS = [], [], [], []
FAMILY_QUESTIONS = {}

# The trees the viewer belongs to, and everyone in them.
# Nobody outside these trees is shown to the viewer.
VIEWER_FAMILIES = []
VIEWER_ROLES = {}          # family_id -> the viewer's role in it
VISIBLE = set()

# each family's tree layout, worked out once per request (cleared by refresh)
_LAYOUTS = {}


def refresh(viewer_id=None):
    """Reload the family from the database so new stories show up right away."""
    globals().update(load_family_data())
    _LAYOUTS.clear()
    _ANCESTORS.clear()
    globals()["VIEWER_ID"] = viewer_id

    families = []
    for m in MEMBERS:
        if m["person"] == viewer_id and m["role"] != "pending" and m["family"] not in families:
            families.append(m["family"])
    visible = set()
    for family_id in families:
        visible |= tree_people(family_id)
        visible |= {m["person"] for m in MEMBERS if m["family"] == family_id}
    globals()["VIEWER_FAMILIES"] = families
    globals()["VIEWER_ROLES"] = {m["family"]: m["role"] for m in MEMBERS if m["person"] == viewer_id}
    globals()["VISIBLE"] = visible


def can_see(person_id):
    return person_id in VISIBLE


def families_with(person_id):
    """The viewer's trees that include this person, on the tree or as a member."""
    return [f for f in VIEWER_FAMILIES
            if person_id in tree_people(f) or person_id in {m["person"] for m in MEMBERS if m["family"] == f}]


def can_add_relatives(person_id):
    """Keepers and Editors can add relatives to anyone in their trees."""
    return any(VIEWER_ROLES.get(f) in ("keeper", "editor") for f in families_with(person_id))


def can_edit_person(person_id):
    """Keepers and Editors can edit anyone in their trees, everyone can edit themselves."""
    return person_id == VIEWER_ID or can_add_relatives(person_id)


def can_edit_story(story_id):
    """Whoever told the story, or a Keeper or Editor of a tree it's about."""
    story = STORIES.get(story_id)
    if not story or not can_see_story(story_id):
        return False
    if story["teller"] == VIEWER_ID:
        return True
    return can_tend(story["family"])


def can_tend(family_id):
    """Keepers and Editors look after a tree's timeline, map and shoebox."""
    return VIEWER_ROLES.get(family_id) in ("keeper", "editor")


def unplaced_members(family_id, exclude=()):
    """Members who aren't drawn on the tree yet, like an accepted invite, to place as a relative."""
    on_tree = tree_people(family_id)
    ids = [m["person"] for m in MEMBERS
           if m["family"] == family_id and m["person"] not in on_tree and m["person"] not in exclude]
    return [get_person(pid) for pid in ids]


def can_see_story(story_id):
    """Stories stay with the tree they were shared in."""
    story = STORIES.get(story_id)
    return bool(story) and story["family"] in VIEWER_FAMILIES


def can_see_media(path):
    """True if an uploaded file belongs to a story, person or archive record the viewer can see."""
    return (any(path in (s.get("audio"), s.get("photo")) and can_see_story(sid)
                for sid, s in STORIES.items())
            or any(p.get("photo") == path and can_see(pid) for pid, p in PEOPLE.items())
            or any(r.get("image") == path and can_see_record(rid) for rid, r in RECORDS.items()))


# ---------- People ----------

def get_person(person_id):
    """A person with their id and display names filled in, or None."""
    if person_id not in PEOPLE:
        return None
    p = dict(PEOPLE[person_id], id=person_id)
    p["name"] = f"{p['first']} {p['last']}"
    p["pronoun"] = {"f": "her", "m": "his"}.get(p["sex"], "their")
    p["object"] = {"f": "her", "m": "him"}.get(p["sex"], "them")
    return p


def parents_of(person_id):
    return PEOPLE[person_id].get("parents", [])


def children_of(*parent_ids):
    """Children whose parents are exactly these people, oldest first."""
    wanted = set(parent_ids)
    kids = [pid for pid, p in PEOPLE.items() if set(p.get("parents", [])) == wanted]
    return sorted(kids, key=lambda pid: PEOPLE[pid]["born"] or 9999)


def all_children_of(person_id):
    kids = [pid for pid, p in PEOPLE.items() if person_id in p.get("parents", [])]
    return sorted(kids, key=lambda pid: PEOPLE[pid]["born"] or 9999)


def siblings_of(person_id):
    mine = set(parents_of(person_id))
    if not mine:
        return []
    return [pid for pid, p in PEOPLE.items()
            if pid != person_id and mine & set(p.get("parents", []))]


def spouse_of(person_id):
    return PEOPLE[person_id].get("spouse")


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

# each person's ancestors, worked out once per request (cleared by refresh)
_ANCESTORS = {}


def _word(kind, person_id):
    male, female, neutral = WORDS[kind]
    return {"m": male, "f": female}.get(PEOPLE[person_id]["sex"], neutral)


def _side(parent_id):
    sex = PEOPLE[parent_id]["sex"]
    if sex in ("m", "f"):
        return "father's side" if sex == "m" else "mother's side"
    return f"{PEOPLE[parent_id]['first']}'s side"


def _ancestors(person_id):
    """{ancestor: how many generations up}, starting with the person themselves at 0."""
    if person_id not in _ANCESTORS:
        found, level, generation = {}, [person_id], 0
        while level:
            for pid in level:
                found.setdefault(pid, generation)
            level = [p for pid in level for p in parents_of(pid) if p not in found]
            generation += 1
        _ANCESTORS[person_id] = found
    return _ANCESTORS[person_id]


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
    word, side = relation(VIEWER_ID, person_id)
    if word == "you":
        return "This is you"
    label = f"Your {word}" if word != "relative" else "Your relative"
    return f"{label} · {side}" if side else label


# ---------- Stories ----------

VERBS = {"voice": "Told by", "text": "Written by", "photo": "Shared by", "record": "Narrated"}


def get_story(story_id):
    """A story with its people looked up and its byline worked out, or None."""
    if story_id not in STORIES:
        return None
    s = dict(STORIES[story_id], id=story_id)
    s["subjects"] = [get_person(pid) for pid in s["subjects"]]
    s["main"] = s["subjects"][0]
    s["teller"] = get_person(s["teller"]) if s["teller"] else None
    s["verb"] = VERBS[s["type"]]
    s["records"] = [dict(RECORDS[rid], id=rid) for rid in s.get("records", [])]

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


def all_stories():
    """Every story the viewer can see, newest first."""
    ids = sorted(STORIES, key=lambda sid: STORIES[sid]["added"], reverse=True)
    return [get_story(sid) for sid in ids if can_see_story(sid)]


STORY_TYPES = ["voice", "photo", "record", "text"]


def search_text(story):
    """What a story can be found by: its title, people, place and when it happened."""
    people = [p["name"] for p in story["subjects"]]
    if story["teller"]:
        people.append(story["teller"]["name"])
    place = PLACES.get(story.get("place"))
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
    first = STORIES[story_id].get("reply_to") or story_id
    return [s for s in all_stories()
            if s["id"] != story_id and (s["id"] == first or s.get("reply_to") == first)]


def stories_about(*person_ids):
    wanted = set(person_ids)
    return [s for s in all_stories() if wanted & {p["id"] for p in s["subjects"]}]


def stories_told_by(person_id):
    return [s for s in all_stories() if s["teller"] and s["teller"]["id"] == person_id]


def storytellers():
    return {s["teller"]["id"] for s in all_stories() if s["teller"]}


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
    members_here = {m["person"] for m in MEMBERS if m["family"] in families_with(person_id)}
    if person_id != VIEWER_ID and "died" not in PEOPLE[person_id] and person_id not in members_here:
        word, _ = relation(VIEWER_ID, person_id)
        invite = {"name": person["name"], "relationship": INVITE_RELATIONSHIPS.get(word, "other")}

    # suggest asking a living child (or the husband or wife) for a story
    ask = None
    for pid in all_children_of(person_id) + [spouse_of(person_id)]:
        if pid and pid != VIEWER_ID and can_see(pid) and "died" not in PEOPLE[pid]:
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
    last = PEOPLE[person_id]["last"]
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
    if family_id not in _LAYOUTS:
        _LAYOUTS[family_id] = _work_out_layout(family_id)
    return _LAYOUTS[family_id]


def _work_out_layout(family_id):
    family = FAMILIES[family_id]
    roots = [b for b in family["branches"] if b["root"] in PEOPLE]
    lines = {b["root"]: _descendants(b["root"]) for b in roots}

    def lines_of(pid):
        return {root for root, people in lines.items() if pid in people}

    # couples whose two halves come from different lines
    couples = []
    if family.get("meet") and all(pid in PEOPLE for pid in family["meet"]):
        couples.append(tuple(family["meet"]))
    for people in lines.values():
        for pid in people:
            spouse = spouse_of(pid)
            if (spouse and spouse in PEOPLE and lines_of(spouse) and not lines_of(pid) & lines_of(spouse)
                    and {pid, spouse} not in [set(c) for c in couples]):
                couples.append((pid, spouse))
    # oldest generation first
    couples.sort(key=lambda c: min(PEOPLE[p]["born"] or 9999 for p in c))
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
        return sorted(kids, key=lambda pid: PEOPLE[pid]["born"] or 9999)

    def build(pid):
        ids = [pid]
        spouse = spouse_of(pid)
        if spouse and spouse in PEOPLE and spouse not in drawn and pid not in in_couple:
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
    on_tree |= {spouse_of(pid) for pid in on_tree if spouse_of(pid) in PEOPLE}
    for pid in sorted(on_tree - drawn, key=lambda p: PEOPLE[p]["born"] or 9999):
        if pid not in drawn:
            branches.append({"side": PEOPLE[pid]["side"], "root_id": pid, "root": build(pid)})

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
        "story_count": len(stories_about(*person_ids)),
        "is_viewer": VIEWER_ID in person_ids,
    }


def _decorate(node):
    """Fill a layout node in with names, years and story counts for the page."""
    full = _node(node["ids"])
    full["children"] = [_decorate(child) for child in node["children"]]
    return full


def family_tree(family_id):
    family = FAMILIES.get(family_id)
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

    return {
        "id": family_id,
        "name": family["name"],
        "branches": sections,
        "meets": joins,
        "people_count": len(people),
        "story_count": len(stories),
        "latest": stories[:3],
    }


def people_only_in(family_ids, leaving=None):
    """Who would be in no tree at all if these trees were deleted and `leaving`
    gave up their memberships: the people to delete along with the trees."""
    def everyone(family_id):
        found = set(tree_people(family_id))
        found |= {m["person"] for m in MEMBERS if m["family"] == family_id and m["person"] != leaving}
        return found

    going = set().union(*(everyone(f) for f in family_ids)) if family_ids else set()
    staying = set().union(*(everyone(f) for f in FAMILIES if f not in family_ids))
    if leaving:
        going.add(leaving)
    return going - staying


# ---------- Timeline ----------

def timeline():
    entries = []
    for pid in PEOPLE:
        if not can_see(pid) or not PEOPLE[pid]["born"]:
            continue
        p = get_person(pid)
        entries.append({
            "year": p["born"], "side": p["side"], "title": f"{p['first']} is born",
            "url_person": pid,
            "note": "That's you" if pid == VIEWER_ID else (p["birthplace"] or ""),
        })
    for event in EVENTS:
        if event["family"] not in VIEWER_FAMILIES:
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
    sides = {}
    for pid in VISIBLE:
        side = PEOPLE[pid]["side"]
        if side != "both":
            sides.setdefault(side, []).append(PEOPLE[pid]["last"])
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
    for place_id, place in PLACES.items():
        if place["family"] not in VIEWER_FAMILIES:
            continue
        count = len([s for s in stories if s.get("place") == place_id])
        result.append(dict(place, id=place_id, story_count=count, pinned=place["lat"] is not None,
                           can_edit=can_tend(place["family"])))
    return result


def get_place(place_id):
    place = PLACES.get(place_id)
    if not place or place["family"] not in VIEWER_FAMILIES:
        return None
    return dict(place, id=place_id)


def miles_between(a, b):
    """Distance over the earth's surface between two places with pins, in miles."""
    lat1, lng1, lat2, lng2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def journeys():
    result = []
    for j in JOURNEYS:
        if j["family"] not in VIEWER_FAMILIES:
            continue
        start, end = PLACES[j["from"]], PLACES[j["to"]]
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
    return next((dict(e) for e in EVENTS if e["id"] == event_id and e["family"] in VIEWER_FAMILIES), None)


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
    for member in [m for m in MEMBERS if m["family"] == family_id]:
        person = get_person(member["person"])
        word, _ = relation(VIEWER_ID, person["id"])
        told = stories_told_by(person["id"])
        if member["role"] == "pending" and member.get("invited_at"):
            inviter = member.get("invited_by")
            by = "you" if inviter == VIEWER_ID else (PEOPLE[inviter]["first"] if inviter in PEOPLE else None)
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
    """What the join page shows once an invite code is found."""
    family = FAMILIES[family_id]
    keeper = next((m["person"] for m in MEMBERS
                   if m["family"] == family_id and m["role"] == "keeper"), None)
    tree = family_tree(family_id)
    return {
        "family": family,
        "inviter": get_person(keeper) if keeper else None,
        "people_count": tree["people_count"],
        "story_count": tree["story_count"],
    }


# ---------- Archive ----------

def archive_items():
    return [dict(record, id=rid) for rid, record in RECORDS.items()
            if record["family"] in VIEWER_FAMILIES]


def archive_counts():
    counts = {}
    for record in archive_items():
        counts[record["kind"]] = counts.get(record["kind"], 0) + 1
    return counts


def stories_in(family_id):
    """The stories shared in one tree, for linking timeline events and journeys to."""
    return [s for s in all_stories() if s["family"] == family_id]


def can_see_record(record_id):
    record = RECORDS.get(record_id)
    return bool(record) and record["family"] in VIEWER_FAMILIES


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
    for pid in PEOPLE:
        if pid == VIEWER_ID or not can_see(pid) or "died" in PEOPLE[pid]:
            continue
        person = get_person(pid)
        word, _ = relation(VIEWER_ID, pid)
        options.append({"person": person, "relation": word})
    order = ["grandfather", "grandmother", "father", "mother", "aunt", "uncle"]
    options.sort(key=lambda o: order.index(o["relation"]) if o["relation"] in order else len(order))
    return options


def questions(family_id=None):
    """The recorder's interview questions: the tree's own list, or the ones every tree starts with."""
    own = FAMILY_QUESTIONS.get(family_id)
    return [q["text"] for q in own] if own else QUESTIONS


def family_questions(family_id):
    """The questions as the Keeper edits them, with ids once the tree has its own list."""
    own = FAMILY_QUESTIONS.get(family_id)
    return own if own else [{"id": None, "text": text} for text in QUESTIONS]
