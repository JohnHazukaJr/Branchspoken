"""Adding relatives to the tree and editing people's details."""

from conftest import eyebrow, form_error, page


def add(client, anchor, relation, **fields):
    return client.post(f"/relatives/{anchor}/add", data=dict({"as": relation}, **fields),
                       content_type="multipart/form-data")


def new_id(response):
    return response.headers["Location"].rsplit("/", 1)[-1]


def test_a_new_family_grows_its_tree(stranger):
    mom = new_id(add(stranger, "rosa", "parent", first_name="Ingrid", last_name="Lund", sex="f", born="1970"))
    dad = new_id(add(stranger, "rosa", "parent", first_name="Erik", last_name="Lund", sex="m", born="1968"))
    brother = new_id(add(stranger, "rosa", "sibling", first_name="Nils", last_name="Lund", sex="m"))
    grandma = new_id(add(stranger, mom, "parent", first_name="Astrid", last_name="Berg", sex="f"))

    assert eyebrow(stranger, mom) == "Your mother"
    assert eyebrow(stranger, dad) == "Your father"
    assert eyebrow(stranger, brother) == "Your brother"
    assert eyebrow(stranger, grandma) == "Your grandmother · mother's side"
    # the two parents became a couple, and the tree now starts at the grandmother
    assert "Husband" in page(stranger.get(f"/relatives/{mom}"))
    tree = page(stranger.get("/tree"))
    assert "5 people" in tree and "Astrid" in tree


def test_relatives_that_dont_make_sense_are_refused(stranger):
    add(stranger, "rosa", "parent", first_name="Ingrid", last_name="Lund")
    add(stranger, "rosa", "parent", first_name="Erik", last_name="Lund")
    assert "two parents" in form_error(add(stranger, "rosa", "parent", first_name="X", last_name="Y"))
    assert "husband or wife" in form_error(add(stranger, "ingrid", "spouse", first_name="X", last_name="Y"))
    assert "Add a parent" in form_error(add(stranger, "ingrid", "sibling", first_name="X", last_name="Y"))


def test_bad_details_are_refused(stranger):
    assert "first and last name" in form_error(add(stranger, "rosa", "child", last_name="Lund"))
    assert "can't be before" in form_error(add(stranger, "rosa", "child", first_name="A", last_name="B",
                                               born="2020", died="2010"))
    assert "should be a year" in form_error(add(stranger, "rosa", "child", first_name="A", last_name="B",
                                                born="soon"))


def test_keepers_add_to_the_sample_family(thomas):
    gary = new_id(add(thomas, "carol", "spouse", first_name="Gary", last_name="Lund", sex="m"))
    jacob = new_id(add(thomas, "carol", "child", first_name="Jacob", last_name="Lund", sex="m",
                       born="1987", also_spouse="1"))
    assert eyebrow(thomas, gary) == "Your brother-in-law"
    assert eyebrow(thomas, jacob) == "Your nephew"
    assert "Jacob" in page(thomas.get("/tree"))


def test_placing_someone_already_in_the_family(thomas, daniel):
    daniel.post("/family", data={"name": "Rose Miller", "relationship": "other", "contact": "rose@example.com"})
    assert eyebrow(daniel, "rose") == "Your relative"

    add(thomas, "walter", "parent", first_name="August", last_name="Miller", sex="m")
    add(thomas, "walter", "sibling", existing="rose")
    assert eyebrow(daniel, "rose") == "Your great-aunt or uncle · father's side"


def test_editing_details(thomas):
    response = thomas.post("/relatives/ruth/edit", data={
        "first_name": "Ruth", "last_name": "Miller", "sex": "f", "born": "1931",
        "birthplace": "Peoria, Illinois", "died": "2019", "deathplace": "Minneapolis, Minnesota"})
    assert response.headers["Location"] == "/relatives/ruth"
    assert "Peoria, Illinois" in page(thomas.get("/relatives/ruth"))


def test_storytellers_can_only_edit_themselves(daniel):
    assert daniel.get("/relatives/daniel/edit").status_code == 200
    assert daniel.get("/relatives/ruth/edit").status_code == 403
    assert daniel.get("/relatives/ruth/add").status_code == 403
    assert daniel.post("/relatives/ruth/edit", data={"first_name": "Hacked", "last_name": "X"}).status_code == 403
    assert "add-relatives" not in page(daniel.get("/relatives/ruth"))
