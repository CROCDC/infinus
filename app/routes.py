"""All routes for Infinus."""

from __future__ import annotations

from typing import Any

from flask import (Flask, Response, abort, current_app, jsonify, render_template, request,
                   send_from_directory, url_for)

from app.content import Guide, GuideLibrary, Media, Route, Stop, distance_m, stamp
from app.maps import plan


def library() -> GuideLibrary:
    """The guides as last published, whichever worker published them."""
    current: GuideLibrary = current_app.extensions["guides"]
    if stamp(current.root) != current.stamp:
        current = current_app.extensions["guides"] = GuideLibrary(current.root)
    return current


def find_guide(slug: str) -> Guide:
    guide = library().get(slug)
    if guide is None:
        abort(404)
    return guide


def media_url(guide: Guide, media: Media) -> str:
    """Media URL carrying the file's hash, so a year of caching stays correct."""
    return url_for("media", guide=guide.slug, filename=media.path, v=media.version)


def numbers(guide: Guide) -> dict[str, int]:
    """Each stop's number in the guide: the order in which the routes reach it.

    One number per stop rather than per route, as on a hop-on hop-off line: a
    stop shared by two routes is the same stop on the map and on the sign.
    """
    order: dict[str, int] = {}
    for route in guide.routes:
        for stop in route.stops:
            order.setdefault(stop.slug, len(order) + 1)
    return order


def legs(route: Route) -> list[float | None]:
    """Metres from each stop to the next one on the route, None after the last."""
    pairs = zip(route.stops, route.stops[1:])
    walked: list[float | None] = [distance_m(a.lat, a.lon, b.lat, b.lon) for a, b in pairs]
    return walked + [None]


def metres(value: float) -> str:
    """Distance as a walker reads it: tens of metres, then kilometres."""
    if value < 1000:
        return f"{round(value / 10) * 10:.0f} m"
    return f"{value / 1000:.1f} km".replace(".", ",")


def locator_points(guide: Guide, prefer: Route | None = None) -> list[dict[str, Any]]:
    """What the page needs to place the visitor; it never sends a position back.

    Each stop links into the route the visitor is on when it has the stop, so
    following the GPS does not switch them to another route.
    """
    order = numbers(guide)
    points = []
    for stop in guide.stops.values():
        routes = guide.routes_through(stop)
        route = prefer if prefer in routes else routes[0]
        points.append({
            "slug": stop.slug,
            "title": stop.title,
            "number": order[stop.slug],
            "lat": stop.lat,
            "lon": stop.lon,
            "radius": stop.radius,
            "url": url_for("stop", guide=guide.slug, route=route.slug, stop=stop.slug),
        })
    return sorted(points, key=lambda point: point["number"])


def register_routes(app: Flask) -> None:
    """Attach every route to the app."""
    app.jinja_env.globals["media_url"] = media_url
    app.jinja_env.filters["metres"] = metres

    @app.get("/")
    def index() -> str:
        return render_template("index.html", guides=list(library()), numbers=numbers)

    @app.get("/g/<guide>/")
    def guide(guide: str) -> str:
        found = find_guide(guide)
        return render_template("guide.html", guide=found, plan=plan(found),
                               numbers=numbers(found), legs=legs,
                               points=locator_points(found))

    @app.get("/g/<guide>/<route>/<stop>")
    def stop(guide: str, route: str, stop: str) -> str:
        found = find_guide(guide)
        on = found.route(route)
        here: Stop | None = found.stops.get(stop)
        if on is None or here is None or here not in on.stops:
            abort(404)
        before, after = on.neighbours(here)
        others = [other for other in found.routes_through(here) if other is not on]
        return render_template("stop.html", guide=found, route=on, stop=here,
                               before=before, after=after, others=others,
                               numbers=numbers(found), points=locator_points(found, on))

    @app.get("/g/<guide>/media/<path:filename>")
    def media(guide: str, filename: str) -> Response:
        # send_from_directory refuses paths that leave media/ and answers
        # Range requests, which is what lets an audio player seek.
        return send_from_directory(find_guide(guide).root / "media", filename,
                                   max_age=app.config["SEND_FILE_MAX_AGE_DEFAULT"])

    @app.get("/health")
    def health() -> Response:
        response = jsonify(status="ok", commit=app.config["GIT_SHA"], guides=len(library()))
        # The Deploy workflow polls this through Cloudflare: a cached answer
        # would name the previous commit for as long as it lived.
        response.headers["Cache-Control"] = "no-store"
        return response

    # Browsers ask for this path whatever the page declares; without the
    # route each visit would render the whole 404 page for it.
    @app.get("/favicon.ico")
    def favicon() -> Response:
        return send_from_directory(app.static_folder or "", "img/favicon.svg",
                                   mimetype="image/svg+xml")

    @app.errorhandler(404)
    def not_found(_: Exception) -> tuple[str | Response, int]:
        if request.path.startswith("/api/"):
            return jsonify(error="no such API endpoint: see docs/API.md"), 404
        return render_template("404.html"), 404
