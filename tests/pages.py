"""Shared page list + viewport matrix for the responsive layer."""

from __future__ import annotations

#: One page of each kind, and one stop of each kind: text, audio and three
#: pictures; audio only; text only with no picture.
PUBLIC_PAGES: list[str] = [
    "/",
    "/g/demo/",
    "/g/demo/largo/entrada",
    "/g/demo/largo/torre-14",
    "/g/demo/corto/mirador",
    "/no-existe",
]

# Same matrix as Kailua and Lucila so every site is judged on the same screens.
VIEWPORTS: list[tuple[str, int, int]] = [
    ("mobile-375", 375, 667),
    ("mobile-414", 414, 896),
    ("tablet-768", 768, 1024),
    ("tablet-1024", 1024, 768),
    ("desktop-1280", 1280, 720),
]


def page_slug(path: str) -> str:
    """Filename-safe name for a path: ``/`` is ``home``."""
    return path.strip("/").replace("/", "-") or "home"
