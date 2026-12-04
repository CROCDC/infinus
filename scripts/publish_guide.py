"""Publish a guide directory to a running Infinus through its API.

    INFINUS_API_KEY=inf_... python3 scripts/publish_guide.py path/to/muralla \\
        [--url https://infinus.nexttech.com.ar]

The directory is the format in docs/CONTENT.md. It is checked here with the
same loader the server uses, so a mistake is reported before anything is sent.
Media whose SHA-256 the server already holds are skipped, and the rest go in
parts small enough for the reverse proxy in front. Standard library only, apart
from what the app itself needs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.content import ContentError, load_guide  # noqa: E402
from app.publish import document  # noqa: E402

#: Under nginx's default 1 MB request limit, with room for headers.
PART_BYTES = 512 * 1024

#: Cloudflare, in front of the site, refuses urllib's own User-Agent outright
#: (error 1010) before the request ever reaches the app.
USER_AGENT = "infinus-publish/1.0"


def call(method: str, url: str, key: str, body: bytes | None = None,
         headers: dict[str, str] | None = None) -> Any:
    request = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {key}", "User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{method} {url}: {error.code} {_reason(error)}") from None


def _reason(error: urllib.error.HTTPError) -> str:
    # The app always answers JSON; a proxy in front of it answers HTML or text.
    body = error.read()
    try:
        return str(json.loads(body)["error"])
    except (ValueError, KeyError, TypeError):
        return body.decode("utf-8", "replace").strip()[:200] or str(error.reason)


def send_file(base: str, key: str, slug: str, path: Path, part: int) -> None:
    data = path.read_bytes()
    url = f"{base}/api/v1/guides/{slug}/media/{path.name}"
    for start in range(0, len(data), part):
        chunk = data[start:start + part]
        end = start + len(chunk) - 1
        call("PUT", url, key, chunk, {"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                      "Content-Type": "application/octet-stream"})


def publish_directory(folder: Path, base: str, key: str, part: int = PART_BYTES) -> Any:
    """Upload what changed, then publish; returns the server's summary."""
    try:
        guide = load_guide(folder)
    except ContentError as error:
        raise SystemExit(f"not published: {error}") from None
    doc = document(guide)
    base = base.rstrip("/")

    held = call("GET", f"{base}/api/v1/guides/{guide.slug}/media", key)
    known = {item["name"]: item["sha256"] for item in held["live"] + held["staged"]}
    named = {stop["audio"] for stop in doc["stops"] if stop["audio"]}
    named |= {image["src"] for stop in doc["stops"] for image in stop["images"]}
    for name in sorted(named):
        path = folder / "media" / name
        if known.get(name) != hashlib.sha256(path.read_bytes()).hexdigest():
            print(f"uploading {path.name}")
            send_file(base, key, guide.slug, path, part)

    return call("PUT", f"{base}/api/v1/guides/{guide.slug}", key, json.dumps(doc).encode(),
                {"Content-Type": "application/json"})


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--url", default="https://infinus.nexttech.com.ar")
    options = parser.parse_args(argv)
    key = os.environ.get("INFINUS_API_KEY", "")
    if not key:
        raise SystemExit("set INFINUS_API_KEY")
    summary = publish_directory(options.folder, options.url, key)
    print(f"published {summary['title']}: {summary['url']}")


if __name__ == "__main__":
    main()
