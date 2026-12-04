"""Guides as content on disk: the model, the loader and its validation.

A guide is a directory, so a new place is a pull request with text and media
and no code. Everything is checked when it is loaded, which happens once at
startup and again in the gate: a guide that would break a page fails the build
instead of the visit.

    <guide>/guide.yaml        the guide and its routes
    <guide>/stops/<stop>.md   one stop: YAML front matter, then its text
    <guide>/media/            images and audio the stops name
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, UnidentifiedImageError

#: Lower case, digits and hyphens: these end up in URLs and file names.
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

#: Metres. Wide enough for a phone's usual error in the open, narrow enough
#: that two towers on the same wall are told apart.
DEFAULT_RADIUS = 35.0

#: A route slug sits where the media URLs start, so the two cannot share it.
RESERVED_SLUGS = {"media"}

AUDIO_TYPES = {".mp3", ".m4a", ".ogg", ".opus", ".wav"}
IMAGE_TYPES = {".webp", ".jpg", ".jpeg", ".png"}

#: EXIF orientations that turn a picture a quarter: a phone photo shot upright
#: is stored on its side with one of these, and browsers draw it turned.
_QUARTER_TURNS = {5, 6, 7, 8}

log = logging.getLogger(__name__)

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)


class ContentError(ValueError):
    """A guide on disk that cannot be served, and why."""


@dataclass(frozen=True)
class Media:
    """A file under a guide's media/ directory."""

    path: str
    version: str


@dataclass(frozen=True)
class Picture:
    """One image of a stop, with what the page needs to lay it out early."""

    media: Media
    alt: str
    caption: str
    credit: str
    width: int
    height: int


@dataclass(frozen=True)
class Stop:
    """A place on the ground with something to read, to hear, or both."""

    slug: str
    title: str
    lat: float
    lon: float
    radius: float
    paragraphs: tuple[str, ...]
    audio: Media | None
    pictures: tuple[Picture, ...]

    @property
    def cover(self) -> Picture | None:
        return self.pictures[0] if self.pictures else None


@dataclass(frozen=True)
class Route:
    """An ordered walk through some of the guide's stops."""

    slug: str
    title: str
    summary: str
    stops: tuple[Stop, ...]

    def position(self, stop: Stop) -> int:
        """1-based number of the stop on this route."""
        return self.stops.index(stop) + 1

    def neighbours(self, stop: Stop) -> tuple[Stop | None, Stop | None]:
        """The stops before and after this one, if any."""
        index = self.stops.index(stop)
        before = self.stops[index - 1] if index else None
        after = self.stops[index + 1] if index + 1 < len(self.stops) else None
        return before, after


@dataclass(frozen=True)
class Guide:
    """A place, its routes and every stop they visit."""

    slug: str
    title: str
    subtitle: str
    place: str
    summary: str
    language: str
    accent: str
    routes: tuple[Route, ...]
    stops: dict[str, Stop]
    root: Path = field(compare=False)

    @property
    def cover(self) -> Picture | None:
        """The first picture a visitor walking the routes in order would see."""
        for route in self.routes:
            for stop in route.stops:
                if stop.cover:
                    return stop.cover
        return None

    def route(self, slug: str) -> Route | None:
        return next((route for route in self.routes if route.slug == slug), None)

    def routes_through(self, stop: Stop) -> list[Route]:
        return [route for route in self.routes if stop in route.stops]


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres (haversine), the same sum the page does."""
    rad = math.radians
    dlat, dlon = rad(lat2 - lat1), rad(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(dlon / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(a))


#: Rewritten by every publish. Each gunicorn worker holds its own library, so
#: this file is how a publish answered by one worker reaches the other.
STAMP = ".published"


def stamp(root: Path) -> str:
    """The guides directory's last publish, or "" before the first."""
    try:
        return (root / STAMP).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


class GuideLibrary:
    """Every guide under a directory, loaded and checked once.

    The pages only ask it for guides by slug, so a database or an editor can
    take its place later without a template noticing. Directories whose name
    starts with a dot are the publishing API's workspace, never guides.

    A guide that does not load is left out and logged rather than raised: the
    API never swaps in a broken guide, so one on disk means something outside
    it went wrong, and the other guides should stay up while it is looked at.
    The gate loads content/ with load_guide itself, which does raise.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.stamp = stamp(root)
        self.broken: dict[str, str] = {}
        self._guides: dict[str, Guide] = {}
        if root.is_dir():
            for path in sorted(root.iterdir()):
                if path.is_dir() and not path.name.startswith("."):
                    try:
                        guide = load_guide(path)
                    except ContentError as error:
                        log.error("guide %s left out: %s", path.name, error)
                        self.broken[path.name] = str(error)
                        continue
                    self._guides[guide.slug] = guide

    def __iter__(self) -> Any:
        return iter(self._guides.values())

    def __len__(self) -> int:
        return len(self._guides)

    def get(self, slug: str) -> Guide | None:
        return self._guides.get(slug)


def load_guide(root: Path) -> Guide:
    """Read and check one guide directory."""
    slug = _slug(root.name, f"{root.name}/")
    manifest = root / "guide.yaml"
    if not manifest.is_file():
        raise ContentError(f"{slug}/guide.yaml: missing")
    data = _mapping(_yaml(manifest.read_text(encoding="utf-8"), manifest), f"{slug}/guide.yaml")
    where = f"{slug}/guide.yaml"

    stops = _load_stops(root, slug)
    routes: list[Route] = []
    seen: set[str] = set()
    used: set[str] = set()
    raw_routes = data.get("routes")
    if not isinstance(raw_routes, list) or not raw_routes:
        raise ContentError(f"{where}: needs at least one route")
    for number, raw in enumerate(raw_routes, 1):
        here = f"{where} route {number}"
        raw = _mapping(raw, here)
        route_slug = _slug(raw.get("slug"), here)
        if route_slug in RESERVED_SLUGS:
            raise ContentError(f"{here}: '{route_slug}' is reserved")
        if route_slug in seen:
            raise ContentError(f"{here}: slug '{route_slug}' is used twice")
        seen.add(route_slug)
        names = raw.get("stops")
        if not isinstance(names, list) or not names:
            raise ContentError(f"{here}: needs at least one stop")
        if len(set(names)) != len(names):
            raise ContentError(f"{here}: a stop is listed twice")
        missing = [name for name in names if name not in stops]
        if missing:
            raise ContentError(f"{here}: no stops/{missing[0]}.md")
        used.update(names)
        routes.append(Route(
            slug=route_slug,
            title=_text(raw.get("title"), f"{here} title"),
            summary=_optional_text(raw.get("summary"), f"{here} summary"),
            stops=tuple(stops[name] for name in names),
        ))

    orphans = sorted(set(stops) - used)
    if orphans:
        raise ContentError(f"{slug}/stops/{orphans[0]}.md: on no route")

    accent = data.get("accent", "#9c3b22")
    if not isinstance(accent, str) or not COLOR.match(accent):
        raise ContentError(f"{where}: accent must look like #9c3b22")

    return Guide(
        slug=slug,
        title=_text(data.get("title"), f"{where} title"),
        subtitle=_optional_text(data.get("subtitle"), f"{where} subtitle"),
        place=_optional_text(data.get("place"), f"{where} place"),
        summary=_optional_text(data.get("summary"), f"{where} summary"),
        language=_text(data.get("language", "es"), f"{where} language"),
        accent=accent,
        routes=tuple(routes),
        stops=stops,
        root=root,
    )


def _load_stops(root: Path, guide: str) -> dict[str, Stop]:
    folder = root / "stops"
    paths = sorted(folder.glob("*.md")) if folder.is_dir() else []
    if not paths:
        raise ContentError(f"{guide}/stops/: no stops")
    return {stop.slug: stop for stop in (_load_stop(root, guide, path) for path in paths)}


def _load_stop(root: Path, guide: str, path: Path) -> Stop:
    where = f"{guide}/stops/{path.name}"
    slug = _slug(path.stem, where)
    found = _FRONT_MATTER.match(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    if not found:
        raise ContentError(f"{where}: must start with front matter between --- lines")
    meta = _mapping(_yaml(found.group(1), path), where)
    paragraphs = tuple(" ".join(block.split()) for block in found.group(2).split("\n\n")
                       if block.strip())

    audio = None
    if meta.get("audio") is not None:
        audio = _media(root, guide, meta["audio"], AUDIO_TYPES, f"{where} audio")
    if not paragraphs and audio is None:
        raise ContentError(f"{where}: has neither text nor audio")

    raw_images = meta.get("images") or []
    if not isinstance(raw_images, list):
        raise ContentError(f"{where}: images must be a list")
    pictures = tuple(_picture(root, guide, raw, f"{where} image {number}")
                     for number, raw in enumerate(raw_images, 1))

    radius = meta.get("radius")
    radius = _number(DEFAULT_RADIUS if radius is None else radius, f"{where} radius")
    if radius <= 0:
        raise ContentError(f"{where}: radius must be above zero")
    lat = _number(meta.get("lat"), f"{where} lat")
    lon = _number(meta.get("lon"), f"{where} lon")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ContentError(f"{where}: lat/lon out of range")

    return Stop(
        slug=slug,
        title=_text(meta.get("title"), f"{where} title"),
        lat=lat,
        lon=lon,
        radius=radius,
        paragraphs=paragraphs,
        audio=audio,
        pictures=pictures,
    )


def _picture(root: Path, guide: str, raw: Any, where: str) -> Picture:
    if isinstance(raw, str):
        raw = {"src": raw}
    raw = _mapping(raw, where)
    media = _media(root, guide, raw.get("src"), IMAGE_TYPES, where)
    try:
        with Image.open(root / "media" / media.path) as image:
            width, height = image.size
            if image.getexif().get(0x0112) in _QUARTER_TURNS:
                width, height = height, width
    except UnidentifiedImageError as error:
        raise ContentError(f"{where}: media/{media.path} is not an image") from error
    return Picture(
        media=media,
        alt=_optional_text(raw.get("alt"), f"{where} alt"),
        caption=_optional_text(raw.get("caption"), f"{where} caption"),
        credit=_optional_text(raw.get("credit"), f"{where} credit"),
        width=width,
        height=height,
    )


def _media(root: Path, guide: str, name: Any, kinds: set[str], where: str) -> Media:
    if not isinstance(name, str) or not name.strip():
        raise ContentError(f"{where}: needs a file under media/")
    name = name.strip().removeprefix("media/")
    folder = (root / "media").resolve()
    path = (folder / name).resolve()
    if not path.is_relative_to(folder):
        raise ContentError(f"{where}: {name} is outside media/")
    if path.suffix.lower() not in kinds:
        raise ContentError(f"{where}: {name} must be one of {', '.join(sorted(kinds))}")
    if not path.is_file():
        raise ContentError(f"{where}: no {guide}/media/{name}")
    version = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
    return Media(path=path.relative_to(folder).as_posix(), version=version)


def _yaml(text: str, path: Path) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ContentError(f"{path.parent.name}/{path.name}: not valid YAML ({error})") from error


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContentError(f"{where}: expected a mapping of fields")
    return value


def _slug(value: Any, where: str) -> str:
    if not isinstance(value, str) or not SLUG.match(value):
        raise ContentError(f"{where}: '{value}' is not a slug (a-z, 0-9, hyphens)")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContentError(f"{where}: missing")
    return value.strip()


def _optional_text(value: Any, where: str) -> str:
    return "" if value is None or value == "" else _text(value, where)


def _number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContentError(f"{where}: must be a number")
    return float(value)
