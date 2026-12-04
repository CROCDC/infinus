"""Publishing guides through the API: a JSON document in, a guide directory out.

The API writes the same files a person would (guide.yaml, stops/*.md, media/)
and checks them with the same loader, so there is one guide format and one set
of rules whichever way a guide arrives.

Nothing half-written is ever served. A guide is built in a work directory,
loaded there, and only then swapped in for the live one; media arrive first in
a staging directory and move into the guide when a publish names them. Both
live under names starting with a dot, which the library never reads.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import re
import shutil
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import yaml
from PIL import Image, UnidentifiedImageError

from app.content import (AUDIO_TYPES, IMAGE_TYPES, SLUG, STAMP, ContentError, Guide,
                         load_guide)

#: Lower case, so a name reads the same on every filesystem the volume meets.
MEDIA_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\.[a-z0-9]+$")

#: Whole file, across every part of an upload. A long audio track at a voice
#: bitrate is a few tens of megabytes; this leaves room without inviting video.
MAX_MEDIA_BYTES = 200 * 1024 * 1024

GUIDE_FIELDS = {"title", "subtitle", "place", "language", "accent", "summary", "routes", "stops"}
ROUTE_FIELDS = {"slug", "title", "summary", "stops"}
STOP_FIELDS = {"slug", "title", "lat", "lon", "radius", "text", "audio", "images"}
IMAGE_FIELDS = {"src", "alt", "caption", "credit"}

_RANGE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")


class UploadConflict(ValueError):
    """A part that does not continue the upload where it stands."""

    def __init__(self, message: str, received: int) -> None:
        super().__init__(message)
        self.received = received


def staging(root: Path, slug: str) -> Path:
    return root / ".staging" / slug


@contextmanager
def _locked(root: Path) -> Iterator[None]:
    # Two gunicorn workers may answer two publishes at once; the swap and the
    # staging clean-up must not interleave.
    root.mkdir(parents=True, exist_ok=True)
    with open(root / ".lock", "w", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _place(source: Path, target: Path) -> None:
    # A link, not a copy: a guide's audio can run to hundreds of megabytes on
    # the Pi's SD card, and copying it on every publish outlasted a gunicorn
    # worker's timeout halfway through a swap. Staging and guides share the
    # volume, so the link is the norm and the copy only a fallback.
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def check_slug(value: str, what: str) -> str:
    if not SLUG.match(value):
        raise ContentError(f"{what} '{value}' is not a slug (a-z, 0-9, hyphens)")
    return value


def check_media_name(value: Any) -> str:
    if not isinstance(value, str):
        raise ContentError(f"media name {value!r} must be a string")
    name = value.strip().removeprefix("media/")
    if not MEDIA_NAME.match(name):
        raise ContentError(f"media name '{value}' must be lower case letters, digits, "
                           f"hyphens or underscores, then an extension")
    if Path(name).suffix not in IMAGE_TYPES | AUDIO_TYPES:
        kinds = ", ".join(sorted(IMAGE_TYPES | AUDIO_TYPES))
        raise ContentError(f"media name '{value}' must end in one of {kinds}")
    return name


def _describe(path: Path) -> dict[str, Any]:
    return {"name": path.name, "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def media_listing(root: Path, slug: str) -> dict[str, list[dict[str, Any]]]:
    """What a publish of this guide could name: files already live, and staged ones."""
    check_slug(slug, "guide")
    listing: dict[str, list[dict[str, Any]]] = {}
    for key, folder in (("live", root / slug / "media"), ("staged", staging(root, slug))):
        files = sorted(folder.glob("*")) if folder.is_dir() else []
        listing[key] = [_describe(path) for path in files if MEDIA_NAME.match(path.name)]
    return listing


def receive_media(root: Path, slug: str, name: str, body: bytes,
                  content_range: str | None) -> dict[str, Any]:
    """Stage one media file, whole or one part at a time.

    Parts exist because the reverse proxy in front refuses large bodies:
    each part carries ``Content-Range: bytes start-end/total`` and must start
    where the last one ended, so an interrupted upload resumes from the size
    the error reports.
    """
    check_slug(slug, "guide")
    name = check_media_name(name)
    folder = staging(root, slug)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    part = folder / f".{name}.part"

    if content_range is None:
        start, end, total = 0, len(body) - 1, len(body)
    else:
        found = _RANGE.match(content_range.strip())
        if not found:
            raise ContentError("Content-Range must look like 'bytes 0-524287/1048576'")
        start, end, total = (int(value) for value in found.groups())
        if end < start or end >= total or end - start + 1 != len(body):
            raise ContentError(f"Content-Range {content_range} does not match a body of "
                               f"{len(body)} bytes")
    if not body:
        raise ContentError("empty body")
    if total > MAX_MEDIA_BYTES:
        raise ContentError(f"files are limited to {MAX_MEDIA_BYTES} bytes")

    received = part.stat().st_size if part.exists() else 0
    if start not in (0, received):
        raise UploadConflict(f"this upload has {received} bytes; send the part that "
                             f"starts there", received)
    with open(part, "wb" if start == 0 else "ab") as handle:
        handle.write(body)
    received = start + len(body)

    if received < total:
        return {"name": name, "received": received, "total": total, "complete": False}

    if target.suffix in IMAGE_TYPES:
        try:
            with Image.open(part) as image:
                image.verify()
        except (UnidentifiedImageError, OSError) as error:
            part.unlink()
            raise ContentError(f"{name} is not a readable image") from error
    os.replace(part, target)
    return {**_describe(target), "complete": True}


def document(guide: Guide) -> dict[str, Any]:
    """A live guide as the JSON a publish takes, so GET, edit, PUT round-trips."""
    return {
        "title": guide.title,
        "subtitle": guide.subtitle,
        "place": guide.place,
        "language": guide.language,
        "accent": guide.accent,
        "summary": guide.summary,
        "routes": [{"slug": route.slug, "title": route.title, "summary": route.summary,
                    "stops": [stop.slug for stop in route.stops]} for route in guide.routes],
        "stops": [{
            "slug": stop.slug,
            "title": stop.title,
            "lat": stop.lat,
            "lon": stop.lon,
            "radius": stop.radius,
            "text": "\n\n".join(stop.paragraphs),
            "audio": stop.audio.path if stop.audio else None,
            "images": [{"src": picture.media.path, "alt": picture.alt,
                        "caption": picture.caption, "credit": picture.credit}
                       for picture in stop.pictures],
        } for stop in guide.stops.values()],
    }


def _fields(value: Any, allowed: set[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContentError(f"{where}: expected an object")
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ContentError(f"{where}: unknown field '{unknown[0]}' "
                           f"(allowed: {', '.join(sorted(allowed))})")
    return value


def _named_media(stop: dict[str, Any], where: str) -> list[str]:
    names = []
    if stop.get("audio") is not None:
        names.append(check_media_name(stop["audio"]))
    images = stop.get("images") or []
    if not isinstance(images, list):
        raise ContentError(f"{where}: images must be a list")
    for number, image in enumerate(images, 1):
        if isinstance(image, dict):
            _fields(image, IMAGE_FIELDS, f"{where} image {number}")
            image = image.get("src")
        names.append(check_media_name(image))
    return names


def _write(build: Path, doc: dict[str, Any]) -> list[str]:
    """Lay the document out as files; returns the media it names."""
    manifest = {key: doc[key] for key in ("title", "subtitle", "place", "language", "accent",
                                          "summary", "routes") if key in doc}
    routes = doc.get("routes")
    for number, route in enumerate(routes if isinstance(routes, list) else [], 1):
        _fields(route, ROUTE_FIELDS, f"route {number}")
    (build / "guide.yaml").write_text(
        yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")

    stops = doc.get("stops")
    if not isinstance(stops, list) or not stops:
        raise ContentError("stops: needs at least one stop")
    (build / "stops").mkdir()
    media: list[str] = []
    for number, stop in enumerate(stops, 1):
        where = f"stop {number}"
        stop = _fields(stop, STOP_FIELDS, where)
        slug = stop.get("slug")
        if not isinstance(slug, str):
            raise ContentError(f"{where}: needs a slug")
        check_slug(slug, where)
        path = build / "stops" / f"{slug}.md"
        if path.exists():
            raise ContentError(f"{where}: slug '{slug}' is used twice")
        text = stop.get("text") or ""
        if not isinstance(text, str):
            raise ContentError(f"{where}: text must be a string")
        media += _named_media(stop, where)
        meta = {key: value for key, value in stop.items() if key not in ("slug", "text")}
        path.write_text("---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
                        + "---\n" + text.strip() + "\n", encoding="utf-8")
    return media


def publish(root: Path, slug: str, doc: Any) -> tuple[Guide, bool]:
    """Build, check and swap in a guide; returns it and whether it is new."""
    check_slug(slug, "guide")
    doc = _fields(doc, GUIDE_FIELDS, "guide")
    with _locked(root):
        work = root / ".work" / uuid.uuid4().hex
        build = work / slug
        (build / "media").mkdir(parents=True)
        live = root / slug
        staged = staging(root, slug)
        try:
            media = sorted(set(_write(build, doc)))
            for name in media:
                source = staged / name if (staged / name).is_file() else live / "media" / name
                if not source.is_file():
                    raise ContentError(f"media '{name}' is neither uploaded nor live: "
                                       f"PUT it to /api/v1/guides/{slug}/media/{name} first")
                _place(source, build / "media" / name)
            load_guide(build)

            created = not live.exists()
            if not created:
                os.rename(live, work / "previous")
            os.rename(build, live)
            for name in media:
                (staged / name).unlink(missing_ok=True)
            (root / STAMP).write_text(uuid.uuid4().hex, encoding="utf-8")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return load_guide(live), created


def unpublish(root: Path, slug: str) -> bool:
    """Take a guide and its staged media off; False if there was no such guide."""
    check_slug(slug, "guide")
    with _locked(root):
        live = root / slug
        if not live.is_dir():
            return False
        work = root / ".work" / uuid.uuid4().hex
        work.mkdir(parents=True)
        os.rename(live, work / slug)
        shutil.rmtree(work)
        shutil.rmtree(staging(root, slug), ignore_errors=True)
        (root / STAMP).write_text(uuid.uuid4().hex, encoding="utf-8")
    return True
