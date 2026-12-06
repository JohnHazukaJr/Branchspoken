"""Adding to the shoebox and filtering it."""

import io
import re

from conftest import form_error, page

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def scan(client, **fields):
    data = {"title": "Grandpa's pocket watch", "kind": "photo", "year": "c. 1940", "people": "Walter",
            "image": (io.BytesIO(PNG), "watch.png")}
    data.update(fields)
    return client.post("/archive/scan", data=data, content_type="multipart/form-data")


def test_adding_to_the_shoebox(daniel, stranger):
    response = scan(daniel)
    assert response.headers["Location"] == "/records/grandpa-s-pocket-watch"

    record = page(daniel.get("/records/grandpa-s-pocket-watch"))
    assert "Grandpa&#39;s pocket watch" in record and "c. 1940" in record
    image = re.search(r'src="(/media/[^"]+)"', record).group(1)
    assert daniel.get(image).status_code == 200

    # newest first in the shoebox, and private to the family
    archive = page(daniel.get("/archive"))
    assert re.search(r'<ul class="archive-grid">\s*<li>.*?Grandpa&#39;s pocket watch', archive, re.DOTALL)
    assert stranger.get("/records/grandpa-s-pocket-watch").status_code == 404
    assert stranger.get(image).status_code == 404


def test_the_shoebox_needs_a_picture_and_a_title(daniel):
    assert "Take a photo" in form_error(scan(daniel, image=(io.BytesIO(b""), "")))
    assert "title" in form_error(scan(daniel, title=""))
    assert "Choose what it is" in form_error(scan(daniel, kind="painting"))
    assert "isn't an image" in form_error(scan(daniel, image=(io.BytesIO(b"not a picture"), "x.png")))


def test_filtering_the_shoebox(daniel):
    html = page(daniel.get("/archive?type=letter"))
    assert re.search(r'type=letter"\s*aria-current="page"', html)
    shown = re.findall(r'<li>\s*<figure>.*?<figcaption>(\w+)</figcaption>', html, re.DOTALL)
    assert shown and set(shown) == {"Letter"}
    assert "<li hidden>" in html
