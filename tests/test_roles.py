"""Keepers changing members' roles on the Family page."""

from conftest import page


def test_keepers_can_make_someone_an_editor(thomas, daniel):
    assert 'id="role-daniel"' in page(thomas.get("/family"))
    assert daniel.get("/relatives/ruth/add").status_code == 403

    response = thomas.post("/family/members/daniel/role", data={"role": "editor"})
    assert response.status_code == 302
    assert daniel.get("/relatives/ruth/add").status_code == 200

    thomas.post("/family/members/daniel/role", data={"role": "storyteller"})
    assert daniel.get("/relatives/ruth/add").status_code == 403


def test_only_keepers_change_roles(daniel):
    assert 'id="role-' not in page(daniel.get("/family"))
    assert daniel.post("/family/members/daniel/role", data={"role": "editor"}).status_code == 403
    assert daniel.post("/family/members/emily/role", data={"role": "storyteller"}).status_code == 403


def test_some_roles_cant_be_changed_here(thomas):
    # their own role, a pending invite, or a role that isn't on offer
    assert thomas.post("/family/members/thomas/role", data={"role": "storyteller"}).status_code == 403
    assert thomas.post("/family/members/claire/role", data={"role": "editor"}).status_code == 404
    assert thomas.post("/family/members/emily/role", data={"role": "keeper"}).status_code == 404
    assert thomas.post("/family/members/nobody/role", data={"role": "editor"}).status_code == 404
