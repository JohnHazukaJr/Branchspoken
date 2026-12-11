"""A new family's tree, grown the way real people grow it, in any order."""

import re

import pytest

from conftest import eyebrow, page, sent_invite, sign_in
from test_relatives import add, new_id


def drawn(client):
    """People drawn on the tree page, in order (a meeting couple appears twice)."""
    html = page(client.get("/tree")).split('class="latest"')[0]
    return re.findall(r'href="/relatives/([\w-]+)"', html)


def text(client, path):
    return page(client.get(path)).replace("&#39;", "'")


def headings(client):
    return re.findall(r'<h3 id="(?:branch|meet)-\d+">(.*?)</h3>', page(client.get("/tree")))


@pytest.fixture
def lunds(stranger):
    """Rosa's tree with parents and grandparents on both sides, added in a natural order."""
    ids = {"rosa": "rosa"}
    ids["mom"] = new_id(add(stranger, "rosa", "parent", first_name="Ingrid", last_name="Lund", sex="f", born="1970"))
    ids["dad"] = new_id(add(stranger, "rosa", "parent", first_name="Erik", last_name="Lund", sex="m", born="1968"))
    ids["grandma"] = new_id(add(stranger, ids["mom"], "parent", first_name="Astrid", last_name="Berg", sex="f"))
    ids["grandpa"] = new_id(add(stranger, ids["dad"], "parent", first_name="Olaf", last_name="Lund", sex="m"))
    return ids


def test_grandparents_on_both_sides_are_on_the_tree(stranger, lunds):
    assert eyebrow(stranger, lunds["grandma"]) == "Your grandmother · mother's side"
    assert eyebrow(stranger, lunds["grandpa"]) == "Your grandfather · father's side"
    assert set(lunds.values()) <= set(drawn(stranger))
    assert headings(stranger) == ["The Bergs", "The Lunds", "Where the Bergs and Lunds meet"]
    assert "5 people" in page(stranger.get("/tree"))


def test_the_order_relatives_are_added_in_doesnt_matter(stranger):
    dad = new_id(add(stranger, "rosa", "parent", first_name="Karl", last_name="Holm", sex="m"))
    add(stranger, dad, "parent", first_name="Sven", last_name="Holm", sex="m")
    mom = new_id(add(stranger, "rosa", "parent", first_name="Lena", last_name="Dahl", sex="f"))
    ole = new_id(add(stranger, mom, "parent", first_name="Ole", last_name="Dahl", sex="m"))
    assert eyebrow(stranger, ole) == "Your grandfather · mother's side"
    assert ole in drawn(stranger)


def test_in_laws_and_the_next_generation(stranger, lunds):
    tom = new_id(add(stranger, "rosa", "spouse", first_name="Tom", last_name="Berg", sex="m"))
    leo = new_id(add(stranger, "rosa", "child", first_name="Leo", last_name="Berg", sex="m", also_spouse="1"))
    greta = new_id(add(stranger, tom, "parent", first_name="Greta", last_name="Ek", sex="f"))

    assert eyebrow(stranger, greta) == "Your mother-in-law"
    assert eyebrow(stranger, leo) == "Your son"
    # Rosa sits where her parents' lines meet, and her own family is drawn below that
    people = drawn(stranger)
    assert {tom, leo, greta} <= set(people)
    assert people.count(leo) == 1
    assert headings(stranger)[-1] == "Where the Eks join in"


def test_inviting_someone_already_on_the_tree(stranger, client, lunds):
    sent = stranger.post("/family", data={"name": "Erik Lund", "relationship": "parent",
                                          "contact": "erik@example.com"})
    code, token, _ = sent_invite(stranger.get(sent.headers["Location"]))
    client.post("/join", data={"code": code, "invite": token, "first_name": "Erik", "last_name": "Lund",
                               "email": "erik@example.com", "password": "long-enough-1"})

    # Erik took his own place on the tree instead of arriving as a stranger
    assert eyebrow(client, lunds["dad"]) == "This is you"
    assert eyebrow(client, "rosa") == "Your child"
    assert eyebrow(client, lunds["grandpa"]) == "Your father"
    assert "erik-2" not in page(stranger.get("/family"))


def test_profiles_offer_to_invite_living_relatives(stranger, lunds):
    html = text(stranger, f"/relatives/{lunds['dad']}")
    assert "Erik isn't on Branch Spoken yet" in html
    form = page(stranger.get("/family?name=Erik+Lund&relationship=parent"))
    assert 'value="Erik Lund"' in form and '<option value="parent" selected>' in form
    assert "isn't on Branch Spoken yet" not in text(stranger, "/relatives/rosa")


def test_joining_a_second_tree_with_the_same_account(stranger, daniel):
    # Rosa already put Daniel on her tree as her husband
    placeholder = new_id(add(stranger, "rosa", "spouse", first_name="Daniel", last_name="Miller", sex="m"))
    sent = stranger.post("/family", data={"name": "Daniel Miller", "relationship": "other",
                                          "contact": "daniel@example.com"})
    code, token, link = sent_invite(stranger.get(sent.headers["Location"]))

    joining = page(daniel.get(link))
    assert "Join The Lund Family as Daniel Miller" in joining and "saved a spot for Daniel Miller" in joining
    assert daniel.post("/join", data={"code": code, "invite": token}).headers["Location"] == "/tree"

    # one Daniel, in both trees, married to Rosa, still Thomas's son
    assert stranger.get(f"/relatives/{placeholder}").status_code == 404
    assert eyebrow(stranger, "daniel") == "Your husband"
    assert eyebrow(daniel, "rosa") == "Your spouse"   # Rosa didn't say which words to use
    assert eyebrow(daniel, "thomas") == "Your father"
    assert "The Lund Family" in page(daniel.get("/tree"))
    assert "already in" in page(daniel.post("/join", data={"code": code}))


def test_signing_in_from_an_invite_comes_back_to_it(client):
    html = page(client.get("/join?code=MILLER-K7QF-29XD"))
    assert 'href="/login?next=/join?code%3DMILLER-K7QF-29XD"' in html


def test_people_waiting_to_be_placed(stranger, app):
    code = re.search(r"LUND-[A-Z0-9]{4}-[A-Z0-9]{4}", page(stranger.get("/family"))).group(0)
    bo = app.test_client()
    bo.post("/join", data={"code": code, "first_name": "Bo", "last_name": "Lund",
                           "email": "bo@example.com", "password": "long-enough-1"})
    assert "You're in The Lund Family, but not on the tree yet" in text(bo, "/tree")
    assert "Bo joined, but isn't on the tree yet" in text(stranger, "/tree")

    add(stranger, "rosa", "spouse", existing="bo")
    assert "Bo joined" not in page(stranger.get("/tree"))
    assert eyebrow(bo, "rosa") in ("Your wife", "Your spouse")


def test_a_new_familys_timeline(stranger, lunds):
    html = page(stranger.get("/timeline"))
    assert "Your family through the years" in html
    assert "Sullivan" not in html and "Miller" not in html and "1994" not in html


def test_the_sample_family_keeps_its_two_lines(daniel):
    assert headings(daniel) == ["The Millers", "The Sullivans", "Where the Millers and Sullivans meet"]
    timeline = page(daniel.get("/timeline"))
    assert "Two branches, one century" in timeline and 'href="#married-1994"' in timeline


def test_new_people_choose_the_words_family_uses(app):
    c = app.test_client()
    c.post("/signup", data={"first_name": "Hanna", "last_name": "Nyberg", "birth_year": "1990", "sex": "f",
                            "email": "hanna@example.com", "password": "long-enough-1", "tree_name": "Nybergs"})
    kid = new_id(add(c, "hanna", "child", first_name="Alva", last_name="Nyberg", sex="f"))
    assert '<option value="f" selected>' in page(c.get("/relatives/hanna/edit"))
    assert eyebrow(c, kid) == "Your daughter"


def test_removing_someone_who_links_a_line(stranger, lunds):
    # Olaf is only on the tree as Erik's father
    reason = text(stranger, f"/relatives/{lunds['dad']}/remove")
    assert "Olaf is on the tree through Erik. Remove Olaf first." in reason

    # removing from the top down works, and nobody is left floating
    stranger.post(f"/relatives/{lunds['grandpa']}/remove")
    assert stranger.get(f"/relatives/{lunds['grandpa']}").status_code == 404
    assert eyebrow(stranger, lunds["dad"]) == "Your father"
    assert set(drawn(stranger)) == {"rosa", lunds["mom"], lunds["dad"], lunds["grandma"]}
    # Erik married into the Bergs' line, so his own line ended with Olaf
    assert headings(stranger) == ["The Bergs"]
