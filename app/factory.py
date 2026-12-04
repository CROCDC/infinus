"""Flask application factory for Infinus."""

import hashlib
import mimetypes
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from flask import Flask, Response
from flask_compress import Compress
from werkzeug.middleware.proxy_fix import ProxyFix

from app.api import register_api
from app.content import GuideLibrary
from app.routes import register_routes

load_dotenv()

compress: Compress = Compress()

STATIC_CACHE_MAX_AGE = 60 * 60 * 24 * 365

#: Where the guides live unless GUIDES_DIR says otherwise. The tests point it
#: at their own dummy guide, so what ships here is only real content.
DEFAULT_GUIDES_DIR = Path(__file__).resolve().parent.parent / "content" / "guides"

# python:3.12-slim ships no mime.types, so without these the fonts, photos and
# audio go out as application/octet-stream, which some phones refuse to play.
for _type, _suffix in (("font/woff2", ".woff2"), ("image/webp", ".webp"),
                       ("audio/mpeg", ".mp3"), ("audio/mp4", ".m4a"),
                       ("audio/ogg", ".ogg"), ("audio/ogg", ".opus"),
                       ("audio/wav", ".wav")):
    mimetypes.add_type(_type, _suffix)


@lru_cache(maxsize=None)
def _asset_version(path: str) -> str | None:
    """Short content hash of a static file, or None when it does not exist."""
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()[:10]


def create_app() -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__, template_folder="templates", static_folder="static")

    # Behind nginx-proxy (one hop), same as the other sites on the Pi.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
    # Baked into the image by the pipeline; the Deploy workflow reads it back
    # from /health to know which commit production is serving.
    app.config["GIT_SHA"] = os.getenv("GIT_SHA", "unknown")
    # Link previews are fetched by other servers, which need absolute URLs;
    # taken from here rather than from the request, whose host and scheme
    # depend on what each proxy in front chose to forward.
    app.config["SITE_URL"] = os.getenv("SITE_URL", "https://infinus.nexttech.com.ar").rstrip("/")
    app.config["GUIDES_DIR"] = Path(os.getenv("GUIDES_DIR") or DEFAULT_GUIDES_DIR)
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = STATIC_CACHE_MAX_AGE
    # SHA-256 of each key the publishing API accepts; none means no one can
    # publish, which is what a fresh checkout and the tests start from.
    app.config["API_KEY_HASHES"] = os.getenv("API_KEY_HASHES", "")
    # Loaded once: a guide that does not validate stops the app from starting,
    # which the gate turns into a failed build instead of a broken page.
    app.extensions["guides"] = GuideLibrary(app.config["GUIDES_DIR"])

    # Static files are cached for a year, so their URLs carry a content hash:
    # without it a returning visitor keeps the stylesheet of the last deploy.
    @app.url_defaults
    def version_static(endpoint: str, values: dict[str, Any]) -> None:
        if endpoint != "static" or "filename" not in values:
            return
        # The stylesheet names the fonts by their bare path, so a versioned
        # preload would be a second URL and the browser would fetch each twice.
        if values["filename"].startswith("fonts/"):
            return
        version = _asset_version(os.path.join(app.static_folder or "", values["filename"]))
        if version:
            values["v"] = version

    @app.context_processor
    def site() -> dict[str, str]:
        return {"site_url": app.config["SITE_URL"]}

    @app.after_request
    def harden(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        # The locator is the one feature that needs a permission; nothing
        # else on the page, or framed in it, gets to ask for one.
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
        return response

    compress.init_app(app)
    register_routes(app)
    register_api(app)
    return app
