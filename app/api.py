"""The publishing API: what an agent with a key uses to write guides.

Keys are never stored, only their SHA-256: API_KEY_HASHES holds one or more,
comma separated, so a hash can sit in a public compose file and a key can be
retired by removing its line. ``make api-key`` makes a new pair.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from flask import Blueprint, Flask, Response, current_app, jsonify, request, url_for
from werkzeug.exceptions import HTTPException

from app.content import ContentError
from app.publish import (UploadConflict, document, media_listing, publish, receive_media,
                         unpublish)
from app.routes import library

api = Blueprint("api", __name__, url_prefix="/api/v1")

#: Per request, so one part of a large upload; whole files go in parts.
MAX_REQUEST_BYTES = 32 * 1024 * 1024


def key_hashes(value: str) -> list[str]:
    """The configured hashes, tolerant of spaces, case and empty entries."""
    return [entry.strip().lower() for entry in value.split(",") if entry.strip()]


def problem(status: int, message: str, **extra: Any) -> tuple[Response, int]:
    return jsonify(error=message, **extra), status


def _root() -> Any:
    return current_app.config["GUIDES_DIR"]


@api.before_request
def authorise() -> tuple[Response, int] | None:
    header = request.headers.get("Authorization", "")
    key = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else ""
    digest = hashlib.sha256(key.encode()).hexdigest()
    allowed = current_app.config["API_KEY_HASHES"]
    # Every configured hash is compared, matched or not, so the time taken
    # says nothing about which one came close.
    matches = [hmac.compare_digest(digest, known) for known in allowed]
    if key and any(matches):
        return None
    response, status = problem(401, "missing or unknown API key: send Authorization: Bearer <key>")
    response.headers["WWW-Authenticate"] = 'Bearer realm="infinus"'
    return response, status


@api.errorhandler(ContentError)
def refused(error: ContentError) -> tuple[Response, int]:
    return problem(422, str(error))


@api.errorhandler(UploadConflict)
def out_of_order(error: UploadConflict) -> tuple[Response, int]:
    return problem(409, str(error), received=error.received)


def _summary(guide: Any) -> dict[str, Any]:
    return {"slug": guide.slug, "title": guide.title,
            "url": url_for("guide", guide=guide.slug, _external=True),
            "routes": len(guide.routes), "stops": len(guide.stops)}


@api.get("/guides")
def list_guides() -> Response:
    # Guides on disk that do not load are not served; naming them here is how
    # whoever publishes finds out.
    shelf = library()
    return jsonify(guides=[_summary(guide) for guide in shelf], broken=shelf.broken)


@api.get("/guides/<slug>")
def read_guide(slug: str) -> Response | tuple[Response, int]:
    guide = library().get(slug)
    if guide is None:
        return problem(404, f"no guide '{slug}'")
    return jsonify(document(guide))


@api.put("/guides/<slug>")
def write_guide(slug: str) -> tuple[Response, int]:
    doc = request.get_json(silent=True)
    if doc is None:
        return problem(400, "send the guide as a JSON object with Content-Type: application/json")
    guide, created = publish(_root(), slug, doc)
    return jsonify(_summary(guide)), 201 if created else 200


@api.delete("/guides/<slug>")
def delete_guide(slug: str) -> Response | tuple[Response, int]:
    if not unpublish(_root(), slug):
        return problem(404, f"no guide '{slug}'")
    return Response(status=204)


@api.get("/guides/<slug>/media")
def list_media(slug: str) -> Response:
    return jsonify(media_listing(_root(), slug))


@api.put("/guides/<slug>/media/<name>")
def upload_media(slug: str, name: str) -> tuple[Response, int]:
    received = receive_media(_root(), slug, name, request.get_data(),
                             request.headers.get("Content-Range"))
    return jsonify(received), 201 if received["complete"] else 202


def register_api(app: Flask) -> None:
    """Attach the API and make its errors JSON, including the ones routing raises."""
    app.config["API_KEY_HASHES"] = key_hashes(app.config["API_KEY_HASHES"])
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
    app.register_blueprint(api)

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> Any:
        if request.path.startswith(api.url_prefix or ""):
            return problem(error.code or 500, error.description or error.name)
        return error
