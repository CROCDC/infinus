"""Every route, happy and error paths, through the test client."""

from __future__ import annotations

import json
import pathlib
import re
from typing import Any

from flask import url_for

from app.routes import legs, locator_points, metres, numbers


def page(client: Any, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


def located(html: str) -> list[dict[str, Any]]:
    found = re.search(r'<script type="application/json" id="stops">(.*?)</script>', html, re.S)
    return json.loads(found.group(1))


def test_home_lists_every_guide(client: Any) -> None:
    html = page(client, "/")
    assert 'href="/g/demo/"' in html
    assert "Guía de prueba" in html
    assert "Mutianyu, China" in html
    assert "4 paradas · 2 recorridos" in html


def test_home_without_guides_says_so(client: Any, app_instance: Any, tmp_path: Any) -> None:
    from app.content import GuideLibrary

    library = app_instance.extensions["guides"]
    app_instance.extensions["guides"] = GuideLibrary(tmp_path)
    try:
        assert "Todavía no hay guías publicadas." in page(client, "/")
    finally:
        app_instance.extensions["guides"] = library


def test_guide_page_lists_each_route_in_order_with_its_stops(client: Any) -> None:
    html = page(client, "/g/demo/")
    assert '<html lang="es">' in html
    assert "--accent:#9c3b22" in html
    largo = html.index('id="largo"')
    corto = html.index('id="corto"')
    assert largo < corto
    stops = re.findall(r'class="stop-card" data-stop="([\w-]+)"', html)
    assert stops == ["entrada", "torre-6", "torre-14", "entrada", "mirador"]
    assert 'href="/g/demo/corto/entrada"' in html
    assert "hasta la próxima" in html
    assert "3 fotos" in html and "1 foto<" in html


def test_guide_page_draws_every_stop_and_route_on_the_plan(client: Any) -> None:
    html = page(client, "/g/demo/")
    assert len(re.findall(r'class="plan-stop" data-stop=', html)) == 4
    assert len(re.findall(r"<polyline ", html)) == 2
    assert re.search(r'data-projection="(-?[\d.]+ ){5}-?[\d.]+"', html)


def test_the_page_knows_every_stop_but_never_asks_where_you_are(client: Any) -> None:
    points = located(page(client, "/g/demo/"))
    assert [point["number"] for point in points] == [1, 2, 3, 4]
    assert {point["slug"] for point in points} == {"entrada", "torre-6", "torre-14", "mirador"}
    entrada = points[0]
    assert entrada["radius"] == 40
    assert entrada["url"] == "/g/demo/largo/entrada"


def test_on_a_route_the_stops_link_into_that_route(client: Any) -> None:
    points = {p["slug"]: p["url"] for p in located(page(client, "/g/demo/corto/mirador"))}
    assert points["entrada"] == "/g/demo/corto/entrada"
    assert points["torre-6"] == "/g/demo/largo/torre-6"


def test_a_stop_with_everything(client: Any) -> None:
    html = page(client, "/g/demo/largo/entrada")
    assert "Parada 1 de 3 · Recorrido largo" in html
    assert 'data-page-stop="entrada"' in html
    assert len(re.findall(r'<figure class="slide">', html)) == 3
    assert '<span data-count>1</span> / 3' in html
    assert "Generada para los tests" in html
    assert re.search(r'<audio controls preload="none" src="/g/demo/media/entrada.mp3\?v=\w+">',
                     html)
    assert html.count("<p>") >= 2 and "Un segundo párrafo" in html
    assert "También está en" in html and 'href="/g/demo/corto/entrada"' in html
    assert "Fin del recorrido" not in html
    assert 'href="/g/demo/largo/torre-6"' in html


def test_a_stop_heard_only(client: Any) -> None:
    html = page(client, "/g/demo/largo/torre-14")
    assert "Esta parada se escucha: no tiene texto." in html
    assert "<audio" in html
    assert "Fin del recorrido" in html
    assert "También está en" not in html


def test_a_stop_read_only_without_pictures(client: Any) -> None:
    html = page(client, "/g/demo/corto/mirador")
    assert "<audio" not in html
    assert 'class="gallery"' not in html
    assert 'class="step step-back" href="/g/demo/corto/entrada"' in html


def test_a_single_picture_has_no_counter(client: Any) -> None:
    html = page(client, "/g/demo/largo/torre-6")
    assert 'class="slide"' in html
    assert "data-count" not in html


def test_the_first_stop_has_nothing_before_it(client: Any) -> None:
    assert 'class="step step-none"' in page(client, "/g/demo/corto/entrada")


def test_link_previews_are_absolute(client: Any, app_instance: Any) -> None:
    site = app_instance.config["SITE_URL"]
    html = page(client, "/g/demo/corto/mirador")
    assert f'<link rel="canonical" href="{site}/g/demo/corto/mirador">' in html
    # Mirador has no picture of its own, so the guide's cover stands in.
    assert re.search(rf'<meta property="og:image" content="{site}/g/demo/media/entrada-1.webp',
                     html)
    assert 'property="og:image"' not in page(client, "/")


def test_unknown_guides_routes_and_stops_are_404(client: Any) -> None:
    for path in ("/g/nada/", "/g/demo/nada/entrada", "/g/demo/largo/nada",
                 "/g/demo/largo/mirador", "/g/nada/media/entrada-1.webp",
                 "/g/demo/media/nada.webp", "/g/demo/media/../guide.yaml",
                 "/g/demo/media/%2e%2e/guide.yaml"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "Fuera del mapa." in response.get_data(as_text=True)


def test_media_is_served_with_its_type_and_a_long_cache(client: Any) -> None:
    for name, kind in (("entrada-1.webp", "image/webp"), ("entrada.mp3", "audio/mpeg")):
        response = client.get(f"/g/demo/media/{name}")
        assert response.status_code == 200
        assert response.mimetype == kind
        assert "max-age=31536000" in response.headers["Cache-Control"]


def test_audio_can_be_sought(client: Any) -> None:
    response = client.get("/g/demo/media/entrada.mp3", headers={"Range": "bytes=100-199"})
    assert response.status_code == 206
    assert len(response.get_data()) == 100
    assert response.headers["Accept-Ranges"] == "bytes"


def test_every_media_url_the_pages_name_is_there(client: Any) -> None:
    urls: set[str] = set()
    for path in ("/", "/g/demo/", "/g/demo/largo/entrada", "/g/demo/largo/torre-6",
                 "/g/demo/largo/torre-14", "/g/demo/corto/mirador"):
        urls.update(re.findall(r'"(/g/demo/media/[\w.-]+\?v=\w+)"', page(client, path)))
    assert len(urls) == 8
    for url in urls:
        assert client.get(url).status_code == 200


def test_helpers(app_instance: Any) -> None:
    guide = app_instance.extensions["guides"].get("demo")
    assert numbers(guide) == {"entrada": 1, "torre-6": 2, "torre-14": 3, "mirador": 4}
    walked = legs(guide.route("largo"))
    assert len(walked) == 3 and walked[-1] is None and all(walked[:2])
    assert metres(4) == "0 m"
    assert metres(236) == "240 m"
    assert metres(1530) == "1,5 km"
    with app_instance.test_request_context():
        assert len(locator_points(guide)) == 4


def test_health_names_the_commit_and_is_never_cached(client: Any, app_instance: Any) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "commit": app_instance.config["GIT_SHA"],
                                   "guides": 1}
    assert response.headers["Cache-Control"] == "no-store"


def test_commit_comes_from_the_image(monkeypatch: Any) -> None:
    from app.factory import create_app

    monkeypatch.setenv("GIT_SHA", "abc123")
    assert create_app().config["GIT_SHA"] == "abc123"
    monkeypatch.delenv("GIT_SHA")
    assert create_app().config["GIT_SHA"] == "unknown"


def test_guides_come_from_content_unless_told_otherwise(monkeypatch: Any) -> None:
    from app.factory import DEFAULT_GUIDES_DIR, create_app

    monkeypatch.delenv("GUIDES_DIR")
    assert create_app().config["GUIDES_DIR"] == DEFAULT_GUIDES_DIR
    assert DEFAULT_GUIDES_DIR.is_dir()


def test_fonts_are_served_as_fonts(client: Any) -> None:
    response = client.get("/static/fonts/jost-latin-300-normal.woff2")
    assert response.mimetype == "font/woff2"


def test_nothing_a_visitor_can_read_carries_a_comment() -> None:
    served = pathlib.Path(__file__).parent.parent / "app"
    for path in [*served.glob("templates/*.html"), *served.glob("static/css/*.css"),
                 *served.glob("static/js/*.js"), *served.glob("static/img/*.svg")]:
        text = path.read_text(encoding="utf-8")
        assert "<!--" not in text and "/*" not in text and "{#" not in text, path.name
        if path.suffix == ".js":
            assert not [line for line in text.splitlines() if line.strip().startswith("//")]


def test_every_page_credits_next_tech(client: Any) -> None:
    for path in ("/", "/g/demo/", "/g/demo/largo/entrada", "/no-existe"):
        html = client.get(path).get_data(as_text=True)
        assert "<nexttech-footer></nexttech-footer>" in html
        assert 'src="https://nexttech.com.ar/static/js/nexttechFooter.js" defer' in html


def test_every_response_carries_the_hardening_headers(client: Any) -> None:
    for path in ("/", "/g/demo/", "/health", "/no-existe", "/static/css/style.css",
                 "/g/demo/media/entrada-1.webp"):
        headers = client.get(path).headers
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert headers["Permissions-Policy"].startswith("geolocation=(self)")


def test_favicon_is_the_svg_mark(client: Any) -> None:
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"
    assert b"<svg" in response.get_data()


def test_static_assets_are_served(client: Any) -> None:
    for path in ("/static/css/style.css", "/static/js/main.js"):
        assert client.get(path).status_code == 200


def test_only_existing_static_files_get_a_version(app_instance: Any) -> None:
    with app_instance.test_request_context():
        assert "?v=" in url_for("static", filename="css/style.css")
        assert "?v=" not in url_for("static", filename="css/missing.css")
        font = "fonts/jost-latin-300-normal.woff2"
        assert url_for("static", filename=font) == f"/static/{font}"
        assert url_for("health") == "/health"
