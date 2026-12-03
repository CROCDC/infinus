"""A guide's stops drawn as a plain SVG plan.

Drawn here rather than on a tile map: tiles are a third-party request that
fails often where guides are used (the Great Wall is behind China's firewall),
and they would change under the visual baseline without a commit. The page
places the visitor with the same projection, which it reads from the SVG.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.content import Guide

WIDTH = 1000.0
PAD = 70.0
#: Degrees. Keeps a guide of one stop, or of stops on one meridian, from
#: dividing by a span of zero, and from zooming a few metres to the full width.
MIN_SPAN = 0.0015
#: Height as a share of the width, so a wall running north-south does not
#: become a ribbon and one running east-west does not become a hair.
MIN_ASPECT, MAX_ASPECT = 0.5, 1.1


@dataclass(frozen=True)
class Plan:
    """Where each stop and route lands, and how to land the visitor there too."""

    width: float
    height: float
    points: dict[str, tuple[float, float]]
    lines: dict[str, str]
    projection: str


def plan(guide: Guide) -> Plan:
    """Project every stop with an equirectangular fit centred on the guide."""
    stops = list(guide.stops.values())
    lats = [stop.lat for stop in stops]
    lons = [stop.lon for stop in stops]
    mid_lat = (min(lats) + max(lats)) / 2
    shrink = math.cos(math.radians(mid_lat))

    span_x = max((max(lons) - min(lons)) * shrink, MIN_SPAN)
    span_y = max(max(lats) - min(lats), MIN_SPAN)
    aspect = min(max(span_y / span_x, MIN_ASPECT), MAX_ASPECT)
    height = round(WIDTH * aspect, 1)

    scale = min((WIDTH - 2 * PAD) / span_x, (height - 2 * PAD) / span_y)
    centre_lon = (min(lons) + max(lons)) / 2
    centre_lat = (min(lats) + max(lats)) / 2
    kx, ky = scale * shrink, scale

    def project(lat: float, lon: float) -> tuple[float, float]:
        return (round(WIDTH / 2 + (lon - centre_lon) * kx, 1),
                round(height / 2 - (lat - centre_lat) * ky, 1))

    points = {stop.slug: project(stop.lat, stop.lon) for stop in stops}
    lines = {route.slug: " ".join(f"{x},{y}" for x, y in (points[s.slug] for s in route.stops))
             for route in guide.routes}
    projection = " ".join(f"{value:.6f}" for value in
                          (centre_lat, centre_lon, kx, ky, WIDTH / 2, height / 2))
    return Plan(width=WIDTH, height=height, points=points, lines=lines, projection=projection)
