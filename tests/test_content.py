"""The guide format: what loads, and every way a guide is refused."""

from __future__ import annotations

import pathlib
import shutil
from collections.abc import Callable

import pytest

from app.content import (DEFAULT_RADIUS, ContentError, GuideLibrary, distance_m,
                         load_guide)
from app.factory import DEFAULT_GUIDES_DIR
from app.maps import MAX_ASPECT, MIN_ASPECT, PAD, WIDTH, plan
from conftest import FIXTURE_GUIDES

DEMO = FIXTURE_GUIDES / "demo"


@pytest.fixture()
def demo(tmp_path: pathlib.Path) -> pathlib.Path:
    """A copy of the dummy guide, to break one thing at a time."""
    return pathlib.Path(shutil.copytree(DEMO, tmp_path / "demo"))


def edit(path: pathlib.Path, change: Callable[[str], str]) -> None:
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")


def refused(root: pathlib.Path, reason: str) -> None:
    with pytest.raises(ContentError, match=reason):
        load_guide(root)


def test_the_shipped_guides_load() -> None:
    # The gate's guard on content: a guide that would break a page is a
    # failed build, not a failed visit.
    library = GuideLibrary(DEFAULT_GUIDES_DIR)
    for guide in library:
        assert guide.routes


def test_the_dummy_guide_reads_as_written() -> None:
    guide = load_guide(DEMO)
    assert guide.title == "Guía de prueba"
    assert guide.accent == "#9c3b22"
    assert guide.language == "es"
    assert [route.slug for route in guide.routes] == ["largo", "corto"]
    assert [stop.slug for stop in guide.route("largo").stops] == ["entrada", "torre-6", "torre-14"]
    assert guide.route("nada") is None

    entrada = guide.stops["entrada"]
    assert entrada.radius == 40
    assert len(entrada.paragraphs) == 2
    assert entrada.audio.path == "entrada.mp3"
    assert len(entrada.audio.version) == 10
    assert [picture.media.path for picture in entrada.pictures] == [
        "entrada-1.webp", "entrada-2.webp", "entrada-3.webp"]
    first, vertical, bare = entrada.pictures
    assert (first.width, first.height) == (1200, 800)
    assert (vertical.width, vertical.height) == (800, 1000)
    assert first.credit and not vertical.credit
    assert bare.alt == bare.caption == ""
    assert guide.cover == first

    assert guide.stops["torre-6"].radius == DEFAULT_RADIUS
    assert guide.stops["torre-14"].paragraphs == ()
    assert guide.stops["mirador"].audio is None
    assert guide.stops["mirador"].cover is None
    assert [route.slug for route in guide.routes_through(entrada)] == ["largo", "corto"]


def test_a_route_knows_its_order() -> None:
    route = load_guide(DEMO).route("largo")
    entrada, torre6, torre14 = route.stops
    assert route.position(torre14) == 3
    assert route.neighbours(entrada) == (None, torre6)
    assert route.neighbours(torre6) == (entrada, torre14)
    assert route.neighbours(torre14) == (torre6, None)


def test_a_guide_without_pictures_has_no_cover(demo: pathlib.Path) -> None:
    for path in (demo / "stops").glob("*.md"):
        edit(path, lambda text: text.replace("images:", "unused:"))
    assert load_guide(demo).cover is None


def test_the_library_skips_stray_files_and_finds_by_slug(tmp_path: pathlib.Path) -> None:
    shutil.copytree(DEMO, tmp_path / "demo")
    (tmp_path / "README.md").write_text("not a guide", encoding="utf-8")
    library = GuideLibrary(tmp_path)
    assert len(library) == 1
    assert library.get("demo").slug == "demo"
    assert library.get("otra") is None
    assert len(GuideLibrary(tmp_path / "missing")) == 0


def test_distance_is_in_metres() -> None:
    # A thousandth of a degree of latitude is about 111 metres anywhere.
    assert distance_m(40.0, 116.0, 40.001, 116.0) == pytest.approx(111.2, abs=0.2)
    assert distance_m(40.0, 116.0, 40.0, 116.0) == 0


def test_the_plan_fits_every_stop_inside_its_margins() -> None:
    guide = load_guide(DEMO)
    drawn = plan(guide)
    assert drawn.width == WIDTH
    assert MIN_ASPECT * WIDTH <= drawn.height <= MAX_ASPECT * WIDTH
    for x, y in drawn.points.values():
        assert PAD - 0.1 <= x <= WIDTH - PAD + 0.1
        assert PAD - 0.1 <= y <= drawn.height - PAD + 0.1
    assert drawn.lines["corto"] == " ".join(
        f"{x},{y}" for x, y in (drawn.points["entrada"], drawn.points["mirador"]))
    # North is up and east is right.
    assert drawn.points["torre-14"][0] > drawn.points["entrada"][0]
    assert drawn.points["torre-14"][1] < drawn.points["entrada"][1]
    assert len(drawn.projection.split()) == 6


def test_a_single_stop_is_drawn_in_the_middle(demo: pathlib.Path) -> None:
    edit(demo / "guide.yaml", lambda text: text.split("routes:")[0]
         + "routes:\n  - slug: uno\n    title: Uno\n    stops: [mirador]\n")
    for name in ("entrada", "torre-6", "torre-14"):
        (demo / "stops" / f"{name}.md").unlink()
    drawn = plan(load_guide(demo))
    assert drawn.points["mirador"] == (WIDTH / 2, drawn.height / 2)


@pytest.mark.parametrize("name", ["Demo", "demo_1", "-demo"])
def test_a_guide_directory_must_be_a_slug(tmp_path: pathlib.Path, name: str) -> None:
    root = shutil.copytree(DEMO, tmp_path / name)
    refused(root, "is not a slug")


def test_a_guide_needs_its_manifest(demo: pathlib.Path) -> None:
    (demo / "guide.yaml").unlink()
    refused(demo, "guide.yaml: missing")


def test_the_manifest_must_be_yaml(demo: pathlib.Path) -> None:
    (demo / "guide.yaml").write_text("title: [unclosed", encoding="utf-8")
    refused(demo, "not valid YAML")


def test_the_manifest_must_be_a_mapping(demo: pathlib.Path) -> None:
    (demo / "guide.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    refused(demo, "expected a mapping")


@pytest.mark.parametrize("change,reason", [
    (lambda t: t.replace("title: Guía de prueba", "title: ''"), "title: missing"),
    (lambda t: t.replace("title: Guía de prueba", "title: 3"), "title: missing"),
    (lambda t: t.replace('accent: "#9c3b22"', "accent: red"), "accent must look like"),
    (lambda t: t.replace("subtitle: Muralla de mentira", "subtitle: ' '"), "subtitle: missing"),
    (lambda t: t.split("routes:")[0], "needs at least one route"),
    (lambda t: t.split("routes:")[0] + "routes: []\n", "needs at least one route"),
    (lambda t: t.split("routes:")[0] + "routes: [largo]\n", "route 1: expected a mapping"),
    (lambda t: t.replace("slug: corto", "slug: Corto"), "route 2: 'Corto' is not a slug"),
    (lambda t: t.replace("slug: corto", "slug: media"), "'media' is reserved"),
    (lambda t: t.replace("slug: corto", "slug: largo"), "'largo' is used twice"),
    (lambda t: t.replace("stops: [entrada, mirador]", "stops: []"), "needs at least one stop"),
    (lambda t: t.replace("[entrada, mirador]", "[mirador, mirador]"), "a stop is listed twice"),
    (lambda t: t.replace("[entrada, mirador]", "[entrada, mirador, faro]"), "no stops/faro.md"),
    (lambda t: t.replace("[entrada, mirador]", "[entrada]"), "mirador.md: on no route"),
    (lambda t: t.replace("    title: Recorrido corto\n", ""), "route 2 title: missing"),
])
def test_a_broken_manifest_is_refused(demo: pathlib.Path, change: Callable[[str], str],
                                      reason: str) -> None:
    edit(demo / "guide.yaml", change)
    refused(demo, reason)


def test_a_guide_needs_stops(demo: pathlib.Path) -> None:
    shutil.rmtree(demo / "stops")
    refused(demo, "no stops")


def test_a_stop_file_must_be_a_slug(demo: pathlib.Path) -> None:
    (demo / "stops" / "mirador.md").rename(demo / "stops" / "Mirador.md")
    refused(demo, "'Mirador' is not a slug")


@pytest.mark.parametrize("stop,change,reason", [
    ("mirador", lambda t: t.replace("---\n", "", 1), "must start with front matter"),
    ("mirador", lambda t: t.replace("title: El mirador", "title: [x"), "not valid YAML"),
    ("mirador", lambda t: t.replace("Texto de prueba del mirador, que no tiene imágenes ni audio.",
                                    ""), "has neither text nor audio"),
    ("mirador", lambda t: t.replace("lat: 40.43050", "lat: norte"), "lat: must be a number"),
    ("mirador", lambda t: t.replace("lat: 40.43050", "lat: true"), "lat: must be a number"),
    ("mirador", lambda t: t.replace("lat: 40.43050", "lat: 95"), "lat/lon out of range"),
    ("mirador", lambda t: t.replace("lon: 116.56150", "lon: -181"), "lat/lon out of range"),
    ("mirador", lambda t: t.replace("lat: 40.43050", "lat: 40.4305\nradius: 0"),
     "radius must be above zero"),
    ("mirador", lambda t: t.replace("lat: 40.43050", "lat: 40.4305\nimages: x.webp"),
     "images must be a list"),
    ("torre-14", lambda t: t.replace("audio: torre-14.mp3", "audio: falta.mp3"),
     "no demo/media/falta.mp3"),
    ("torre-14", lambda t: t.replace("audio: torre-14.mp3", "audio: torre-14-1.webp"),
     "must be one of .m4a"),
    ("torre-14", lambda t: t.replace("audio: torre-14.mp3", "audio: ''"),
     "needs a file under media/"),
    ("torre-14", lambda t: t.replace("audio: torre-14.mp3", "audio: ../guide.yaml"),
     "outside media/"),
    ("torre-6", lambda t: t.replace("src: torre-6.webp", "src: torre-14.mp3"),
     "must be one of .jpeg"),
    ("torre-6", lambda t: t.replace("  - src: torre-6.webp", "  - [torre-6.webp]")
     .replace("    alt: Rectángulo claro sobre fondo ocre\n", ""), "image 1: expected a mapping"),
    ("torre-6", lambda t: t.replace("alt: Rectángulo claro sobre fondo ocre", "alt: 7"),
     "image 1 alt: missing"),
])
def test_a_broken_stop_is_refused(demo: pathlib.Path, stop: str, change: Callable[[str], str],
                                  reason: str) -> None:
    edit(demo / "stops" / f"{stop}.md", change)
    refused(demo, reason)


def test_a_picture_must_be_an_image(demo: pathlib.Path) -> None:
    (demo / "media" / "torre-6.webp").write_bytes(b"not really a picture")
    refused(demo, "media/torre-6.webp is not an image")


def test_media_may_be_named_with_its_folder(demo: pathlib.Path) -> None:
    edit(demo / "stops" / "torre-6.md",
         lambda text: text.replace("src: torre-6.webp", "src: media/torre-6.webp"))
    assert load_guide(demo).stops["torre-6"].cover.media.path == "torre-6.webp"


def test_windows_line_endings_are_read(demo: pathlib.Path) -> None:
    path = demo / "stops" / "mirador.md"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert load_guide(demo).stops["mirador"].title == "El mirador"


def test_a_broken_guide_is_left_out_not_fatal(tmp_path: pathlib.Path) -> None:
    shutil.copytree(DEMO, tmp_path / "demo")
    broken = pathlib.Path(shutil.copytree(DEMO, tmp_path / "otra"))
    (broken / "guide.yaml").unlink()
    library = GuideLibrary(tmp_path)
    assert [guide.slug for guide in library] == ["demo"]
    assert library.broken == {"otra": "otra/guide.yaml: missing"}


def test_null_radius_and_images_mean_the_defaults(demo: pathlib.Path) -> None:
    edit(demo / "stops" / "mirador.md",
         lambda text: text.replace("lon: 116.56150", "lon: 116.56150\nradius: null\nimages: null"))
    mirador = load_guide(demo).stops["mirador"]
    assert mirador.radius == DEFAULT_RADIUS
    assert mirador.pictures == ()


def test_a_phone_photo_turned_by_exif_is_measured_as_seen(demo: pathlib.Path) -> None:
    from PIL import Image

    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (400, 300)).save(demo / "media" / "girada.jpg", exif=exif)
    edit(demo / "stops" / "mirador.md",
         lambda text: text.replace("lon: 116.56150", "lon: 116.56150\nimages: [girada.jpg]"))
    picture = load_guide(demo).stops["mirador"].cover
    assert (picture.width, picture.height) == (300, 400)
