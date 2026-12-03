"""Shared fixtures: app, HTTP client, live server, Playwright.

Import note: ``tests/`` is NOT a package, so sibling modules import by bare name.
"""

from __future__ import annotations

import os
import pathlib
import socket
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, BrowserContext, sync_playwright
from werkzeug.serving import make_server

#: The dummy guide: placeholder text, generated pictures and two short tones.
FIXTURE_GUIDES = pathlib.Path(__file__).parent / "fixtures" / "guides"

#: How long a browser call may take. Playwright's thirty seconds is a fact
#: about a laptop: the pipeline runs this suite again on the ARM64 Pi, where
#: the first full-page screenshot of the home page alone ran past it.
BROWSER_TIMEOUT_MS = float(os.environ.get("INFINUS_BROWSER_TIMEOUT_MS", 180000))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def app_instance() -> Any:
    # What ships under content/ changes with every guide written; the pages
    # and their screenshots are judged against a guide that does not.
    os.environ["GUIDES_DIR"] = str(FIXTURE_GUIDES)
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def client(app_instance: Any) -> Iterator[Any]:
    with app_instance.test_client() as test_client:
        yield test_client


@pytest.fixture(scope="session")
def live_server(app_instance: Any) -> Iterator[str]:
    """A real HTTP server: the test client serves no assets and runs no JS."""
    port = _free_port()
    server = make_server("127.0.0.1", port, app_instance, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=2)


@pytest.fixture(scope="session")
def browser_instance() -> Iterator[Browser]:
    # Firefox, as in Kailua and Lucila: the committed baselines are rendered with it.
    with sync_playwright() as playwright:
        browser = playwright.firefox.launch()
        opener = browser.new_context

        # Set where contexts are opened, so no test has to remember it.
        def new_context(**kwargs: Any) -> BrowserContext:
            context = opener(**kwargs)
            context.set_default_timeout(BROWSER_TIMEOUT_MS)
            return context

        browser.new_context = new_context           # type: ignore[method-assign]
        try:
            yield browser
        finally:
            browser.close()
