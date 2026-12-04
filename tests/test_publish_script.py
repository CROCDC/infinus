"""scripts/publish_guide.py against a real server: what an agent would run."""

from __future__ import annotations

import pathlib
import shutil
import sys
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from werkzeug.serving import make_server

from conftest import FIXTURE_GUIDES
from test_api import KEY, new_app

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "scripts"))

import publish_guide  # noqa: E402


@pytest.fixture()
def server(tmp_path: pathlib.Path, monkeypatch: Any) -> Iterator[tuple[str, Any]]:
    app = new_app(tmp_path / "guides", monkeypatch)
    httpd = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/", app
    finally:
        httpd.shutdown()
        thread.join(timeout=2)


def test_publishes_a_directory_then_sends_only_what_changed(
        server: tuple[str, Any], tmp_path: pathlib.Path, capsys: Any) -> None:
    url, app = server
    folder = pathlib.Path(shutil.copytree(FIXTURE_GUIDES / "demo", tmp_path / "demo"))

    summary = publish_guide.publish_directory(folder, url, KEY, part=3000)
    assert summary["slug"] == "demo" and summary["stops"] == 4
    assert capsys.readouterr().out.count("uploading") == 8
    with app.test_client() as client:
        assert client.get("/g/demo/largo/entrada").status_code == 200
        assert client.get("/g/demo/media/entrada.mp3").data == (
            folder / "media" / "entrada.mp3").read_bytes()

    (folder / "media" / "entrada.mp3").write_bytes(
        (folder / "media" / "torre-14.mp3").read_bytes())
    publish_guide.publish_directory(folder, url, KEY)
    assert capsys.readouterr().out == "uploading entrada.mp3\n"


def test_main_reads_the_key_from_the_environment(server: tuple[str, Any], monkeypatch: Any,
                                                 capsys: Any) -> None:
    url, _ = server
    monkeypatch.delenv("INFINUS_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="set INFINUS_API_KEY"):
        publish_guide.main([str(FIXTURE_GUIDES / "demo"), "--url", url])
    monkeypatch.setenv("INFINUS_API_KEY", KEY)
    publish_guide.main([str(FIXTURE_GUIDES / "demo"), "--url", url])
    assert "published Guía de prueba: http://127.0.0.1:" in capsys.readouterr().out


def test_a_wrong_key_or_a_broken_guide_stops_before_publishing(
        server: tuple[str, Any], tmp_path: pathlib.Path) -> None:
    url, _ = server
    with pytest.raises(SystemExit, match="401 missing or unknown API key"):
        publish_guide.publish_directory(FIXTURE_GUIDES / "demo", url, "wrong")
    folder = pathlib.Path(shutil.copytree(FIXTURE_GUIDES / "demo", tmp_path / "demo"))
    (folder / "guide.yaml").unlink()
    with pytest.raises(SystemExit, match="not published: demo/guide.yaml: missing"):
        publish_guide.publish_directory(folder, url, KEY)
