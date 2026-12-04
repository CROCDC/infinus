"""The publishing API: keys, documents, media in parts, and what a visitor then sees."""

from __future__ import annotations

import hashlib
import io
import pathlib
from collections.abc import Iterator
from typing import Any

import pytest

from app.api import key_hashes
from app.publish import MAX_MEDIA_BYTES, check_media_name
from conftest import FIXTURE_GUIDES

KEY = "a-test-key-nobody-uses"
AUTH = {"Authorization": f"Bearer {KEY}"}
MEDIA = FIXTURE_GUIDES / "demo" / "media"


def new_app(root: pathlib.Path, monkeypatch: Any) -> Any:
    from app.factory import create_app

    monkeypatch.setenv("GUIDES_DIR", str(root))
    monkeypatch.setenv("API_KEY_HASHES", f" {hashlib.sha256(KEY.encode()).hexdigest().upper()} ,,")
    app = create_app()
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def root(tmp_path: pathlib.Path) -> pathlib.Path:
    return tmp_path / "guides"


@pytest.fixture()
def api(root: pathlib.Path, monkeypatch: Any) -> Iterator[Any]:
    with new_app(root, monkeypatch).test_client() as client:
        yield client


def upload(api: Any, name: str, slug: str = "muralla") -> Any:
    return api.put(f"/api/v1/guides/{slug}/media/{name}", data=(MEDIA / name).read_bytes(),
                   headers=AUTH)


def guide_document() -> dict[str, Any]:
    return {
        "title": "La Muralla",
        "subtitle": "Tramo de prueba",
        "place": "Beijing, China",
        "language": "es",
        "accent": "#2f5d6e",
        "summary": "Publicada por la API.",
        "routes": [{"slug": "principal", "title": "Recorrido principal",
                    "summary": "", "stops": ["puerta", "torre"]}],
        "stops": [
            {"slug": "puerta", "title": "La puerta", "lat": 40.4319, "lon": 116.5638,
             "radius": 40, "text": "Primer párrafo.\n\nSegundo párrafo.",
             "audio": "entrada.mp3",
             "images": [{"src": "entrada-1.webp", "alt": "Una imagen", "caption": "Pie",
                         "credit": "Tests"}, "media/entrada-2.webp"]},
            {"slug": "torre", "title": "La torre", "lat": 40.4342, "lon": 116.5665,
             "text": "Solo texto."},
        ],
    }


def published(api: Any) -> Any:
    for name in ("entrada.mp3", "entrada-1.webp", "entrada-2.webp"):
        assert upload(api, name).status_code == 201
    return api.put("/api/v1/guides/muralla", json=guide_document(), headers=AUTH)


def test_without_a_known_key_nothing_answers(api: Any, client: Any) -> None:
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {KEY}"},
                    {"Authorization": "Bearer "}):
        response = api.get("/api/v1/guides", headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"].startswith("Bearer")
        assert "API key" in response.get_json()["error"]
    # The test app has no hashes configured: no key opens it.
    assert client.get("/api/v1/guides", headers=AUTH).status_code == 401


def test_key_hashes_are_read_leniently() -> None:
    assert key_hashes(" AB ,cd,, ") == ["ab", "cd"]
    assert key_hashes("") == []


def test_publish_then_read_back_then_republish(api: Any, root: pathlib.Path) -> None:
    assert api.get("/api/v1/guides", headers=AUTH).get_json() == {"guides": [], "broken": {}}

    response = published(api)
    assert response.status_code == 201
    assert response.get_json() == {"slug": "muralla", "title": "La Muralla",
                                   "url": "http://localhost/g/muralla/",
                                   "routes": 1, "stops": 2}

    listed = api.get("/api/v1/guides", headers=AUTH).get_json()["guides"]
    assert [guide["slug"] for guide in listed] == ["muralla"]

    back = api.get("/api/v1/guides/muralla", headers=AUTH).get_json()
    expected = guide_document()
    expected["stops"][0]["images"][1] = {"src": "entrada-2.webp", "alt": "", "caption": "",
                                         "credit": ""}
    expected["stops"][0]["radius"] = 40.0
    expected["stops"][1].update(radius=35.0, audio=None, images=[])
    expected["stops"] = sorted(expected["stops"], key=lambda stop: stop["slug"])
    assert back == expected

    media = api.get("/api/v1/guides/muralla/media", headers=AUTH).get_json()
    assert media["staged"] == []
    assert [item["name"] for item in media["live"]] == [
        "entrada-1.webp", "entrada-2.webp", "entrada.mp3"]
    assert media["live"][2]["sha256"] == hashlib.sha256(
        (MEDIA / "entrada.mp3").read_bytes()).hexdigest()

    # Republishing what was read needs no upload: the live media carry over.
    back["title"] = "La Gran Muralla"
    response = api.put("/api/v1/guides/muralla", json=back, headers=AUTH)
    assert response.status_code == 200
    assert response.get_json()["title"] == "La Gran Muralla"
    assert not [path for path in (root / ".work").iterdir()]


def test_a_published_guide_is_served_to_visitors(api: Any) -> None:
    published(api)
    html = api.get("/g/muralla/").get_data(as_text=True)
    assert "La Muralla" in html and "--accent:#2f5d6e" in html
    stop = api.get("/g/muralla/principal/puerta").get_data(as_text=True)
    assert "Segundo párrafo." in stop
    assert api.get("/g/muralla/media/entrada.mp3").status_code == 200


def test_another_worker_sees_the_publish(api: Any, root: pathlib.Path,
                                         monkeypatch: Any) -> None:
    other = new_app(root, monkeypatch).test_client()
    assert other.get("/g/muralla/").status_code == 404
    published(api)
    assert other.get("/g/muralla/").status_code == 200
    assert api.delete("/api/v1/guides/muralla", headers=AUTH).status_code == 204
    assert other.get("/g/muralla/").status_code == 404


def test_a_refused_update_leaves_the_live_guide_alone(api: Any) -> None:
    published(api)
    broken = guide_document()
    broken["stops"][1]["lat"] = 123
    response = api.put("/api/v1/guides/muralla", json=broken, headers=AUTH)
    assert response.status_code == 422
    assert "lat/lon out of range" in response.get_json()["error"]
    assert "La torre" in api.get("/g/muralla/principal/torre").get_data(as_text=True)


def test_media_must_be_uploaded_before_it_is_named(api: Any, root: pathlib.Path) -> None:
    response = api.put("/api/v1/guides/muralla", json=guide_document(), headers=AUTH)
    assert response.status_code == 422
    assert "PUT it to /api/v1/guides/muralla/media/" in response.get_json()["error"]
    assert not (root / "muralla").exists()


def test_delete(api: Any) -> None:
    published(api)
    upload(api, "torre-6.webp")
    assert api.delete("/api/v1/guides/muralla", headers=AUTH).status_code == 204
    assert api.get("/g/muralla/").status_code == 404
    assert api.get("/api/v1/guides/muralla/media", headers=AUTH).get_json() == {
        "live": [], "staged": []}
    response = api.delete("/api/v1/guides/muralla", headers=AUTH)
    assert response.status_code == 404
    assert api.get("/api/v1/guides/muralla", headers=AUTH).status_code == 404


def edited(change: Any) -> dict[str, Any]:
    doc = guide_document()
    change(doc)
    return doc


@pytest.mark.parametrize("doc,reason", [
    (["a", "list"], "guide: expected an object"),
    (edited(lambda d: d.update(author="x")), "unknown field 'author'"),
    (edited(lambda d: d["routes"][0].update(colour="red")), "route 1: unknown field 'colour'"),
    (edited(lambda d: d.update(routes="principal")), "needs at least one route"),
    (edited(lambda d: d.pop("stops")), "stops: needs at least one stop"),
    (edited(lambda d: d["stops"][1].update(notes="x")), "stop 2: unknown field 'notes'"),
    (edited(lambda d: d["stops"][1].pop("slug")), "stop 2: needs a slug"),
    (edited(lambda d: d["stops"][1].update(slug="../x")), "stop 2 '../x' is not a slug"),
    (edited(lambda d: d["stops"][1].update(slug="puerta")), "slug 'puerta' is used twice"),
    (edited(lambda d: d["stops"][1].update(text=["x"])), "stop 2: text must be a string"),
    (edited(lambda d: d["stops"][1].update(images="a.webp")), "stop 2: images must be a list"),
    (edited(lambda d: d["stops"][1].update(images=[{"src": "a.webp", "size": 3}])),
     "stop 2 image 1: unknown field 'size'"),
    (edited(lambda d: d["stops"][1].update(audio="../../etc/passwd.mp3")),
     "must be lower case letters"),
    (edited(lambda d: d["stops"][1].update(audio=7)), "media name 7 must be a string"),
])
def test_a_malformed_document_is_refused(api: Any, doc: Any, reason: str) -> None:
    for name in ("entrada.mp3", "entrada-1.webp", "entrada-2.webp"):
        upload(api, name)
    response = api.put("/api/v1/guides/muralla", json=doc, headers=AUTH)
    assert response.status_code == 422
    assert reason in response.get_json()["error"]


def test_the_body_must_be_json(api: Any) -> None:
    response = api.put("/api/v1/guides/muralla", data="title: x", headers=AUTH)
    assert response.status_code == 400


def test_slugs_in_the_path_are_checked(api: Any) -> None:
    for path in ("/api/v1/guides/Muralla", "/api/v1/guides/a..b/media",
                 "/api/v1/guides/a_b/media/x.webp"):
        method = api.put if path.endswith(("Muralla", ".webp")) else api.get
        response = method(path, json={}, headers=AUTH)
        assert response.status_code == 422, path
        assert "is not a slug" in response.get_json()["error"]


def test_media_names_are_checked() -> None:
    assert check_media_name(" media/foto-1.webp ") == "foto-1.webp"
    for name, reason in (("Foto.webp", "lower case"), ("foto.gif", "must end in one of"),
                         (".hidden.mp3", "lower case"), ("foto", "lower case")):
        with pytest.raises(ValueError, match=reason):
            check_media_name(name)


def test_a_large_file_arrives_in_parts_and_resumes(api: Any) -> None:
    data = (MEDIA / "entrada.mp3").read_bytes()
    url = "/api/v1/guides/muralla/media/largo.mp3"
    total = len(data)

    def part(start: int, end: int) -> Any:
        return api.put(url, data=data[start:end + 1], headers={
            **AUTH, "Content-Range": f"bytes {start}-{end}/{total}"})

    first = part(0, 2999)
    assert first.status_code == 202
    assert first.get_json() == {"name": "largo.mp3", "received": 3000, "total": total,
                                "complete": False}
    # A part sent twice, or one that skips ahead, says where to carry on from.
    for start, end in ((0 + 1000, 3999), (4000, 5999)):
        conflict = part(start, end)
        assert conflict.status_code == 409
        assert conflict.get_json()["received"] == 3000
    # Nothing is listed until the last part lands.
    listing = api.get("/api/v1/guides/muralla/media", headers=AUTH).get_json()
    assert listing["staged"] == []

    assert part(3000, 5999).status_code == 202
    done = part(6000, total - 1)
    assert done.status_code == 201
    assert done.get_json()["sha256"] == hashlib.sha256(data).hexdigest()
    assert done.get_json()["complete"] is True

    # Starting over from zero is always allowed.
    assert part(0, 2999).status_code == 202


@pytest.mark.parametrize("headers,body,reason", [
    ({"Content-Range": "0-9/10"}, b"0123456789", "must look like"),
    ({"Content-Range": "bytes 0-9/10"}, b"01234", "does not match a body of 5 bytes"),
    ({"Content-Range": "bytes 5-2/10"}, b"0123", "does not match"),
    ({"Content-Range": "bytes 0-9/5"}, b"0123456789", "does not match"),
    ({"Content-Range": f"bytes 0-1/{MAX_MEDIA_BYTES + 1}"}, b"01", "files are limited"),
    ({}, b"", "empty body"),
])
def test_a_malformed_upload_is_refused(api: Any, headers: dict[str, str], body: bytes,
                                       reason: str) -> None:
    response = api.put("/api/v1/guides/muralla/media/a.mp3", data=body,
                       headers={**AUTH, **headers})
    assert response.status_code == 422
    assert reason in response.get_json()["error"]


def test_an_image_that_is_not_one_is_refused_and_forgotten(api: Any) -> None:
    response = api.put("/api/v1/guides/muralla/media/falsa.webp", data=b"not an image",
                       headers=AUTH)
    assert response.status_code == 422
    assert "not a readable image" in response.get_json()["error"]
    listing = api.get("/api/v1/guides/muralla/media", headers=AUTH).get_json()
    assert listing["staged"] == []


def test_a_png_image_is_accepted(api: Any) -> None:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "PNG")
    response = api.put("/api/v1/guides/muralla/media/a.png", data=buffer.getvalue(),
                       headers=AUTH)
    assert response.status_code == 201


def test_api_errors_are_json(api: Any, client: Any) -> None:
    missing = api.get("/api/v1/nada", headers=AUTH)
    assert missing.status_code == 404
    assert "docs/API.md" in missing.get_json()["error"]
    wrong = api.post("/api/v1/guides", headers=AUTH)
    assert wrong.status_code == 405
    assert wrong.get_json()["error"]
    # Elsewhere errors stay pages.
    assert client.post("/").status_code == 405
    assert client.post("/").mimetype == "text/html"


def test_a_request_too_large_is_refused_in_json(api: Any) -> None:
    api.application.config["MAX_CONTENT_LENGTH"] = 10
    response = api.put("/api/v1/guides/muralla/media/a.mp3", data=b"x" * 100, headers=AUTH)
    assert response.status_code == 413
    assert response.get_json()["error"]


def test_media_is_copied_where_it_cannot_be_linked(api: Any, monkeypatch: Any) -> None:
    import os

    def refuse(*_: Any) -> None:
        raise OSError("cross-device link")

    monkeypatch.setattr(os, "link", refuse)
    assert published(api).status_code == 201
    assert api.get("/g/muralla/media/entrada.mp3").data == (MEDIA / "entrada.mp3").read_bytes()


def test_nulls_from_an_agent_mean_the_defaults(api: Any) -> None:
    doc = guide_document()
    doc["stops"][1].update(radius=None, images=None, audio=None)
    for name in ("entrada.mp3", "entrada-1.webp", "entrada-2.webp"):
        upload(api, name)
    assert api.put("/api/v1/guides/muralla", json=doc, headers=AUTH).status_code == 201
    torre = api.get("/api/v1/guides/muralla", headers=AUTH).get_json()["stops"][1]
    assert (torre["radius"], torre["images"], torre["audio"]) == (35.0, [], None)


def test_text_from_an_agent_cannot_inject_markup(api: Any) -> None:
    hostile = '</script><script>alert(1)</script><img src=x onerror=alert(2)>'
    doc = guide_document()
    doc["title"] = hostile
    doc["stops"][1].update(title=hostile, text=hostile)
    for name in ("entrada.mp3", "entrada-1.webp", "entrada-2.webp"):
        upload(api, name)
    assert api.put("/api/v1/guides/muralla", json=doc, headers=AUTH).status_code == 201
    for path in ("/", "/g/muralla/", "/g/muralla/principal/torre"):
        html = api.get(path).get_data(as_text=True)
        assert "<script>alert" not in html and "<img src=x" not in html, path
        assert html.count("</script>") == html.count("<script")


def test_a_guide_name_in_chinese_and_a_long_word_publish(api: Any) -> None:
    doc = guide_document()
    doc["title"] = "长城 · Mutianyu"
    doc["stops"][1]["title"] = "Torre" + "x" * 80
    for name in ("entrada.mp3", "entrada-1.webp", "entrada-2.webp"):
        upload(api, name)
    assert api.put("/api/v1/guides/muralla", json=doc, headers=AUTH).status_code == 201
    assert "长城 · Mutianyu" in api.get("/g/muralla/").get_data(as_text=True)
