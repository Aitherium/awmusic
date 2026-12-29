from __future__ import annotations

import json

from awmusic import (
    DEFAULT_LIBRARY,
    MusicClient,
    ShareClient,
    encode_multipart_form,
)
from awmusic.cli import main


def test_self_test_exits_zero() -> None:
    assert main(["--self-test"]) == 0


def test_default_library_has_live_artifact_urls() -> None:
    assert len(DEFAULT_LIBRARY) == 2
    ids = {t.id for t in DEFAULT_LIBRARY}
    assert "acemusic-lofi-chillhop-45s" in ids
    assert "acemusic-cybernetic-synthwave-45s" in ids
    for t in DEFAULT_LIBRARY:
        assert t.url.startswith("https://artifact.aitherium.com/acemusic-samples/")


def test_cli_library_default_only_json(capsys) -> None:
    rc = main(["library", "--default-only", "--json"])
    assert rc == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 2
    assert rows[0]["visibility"] == "public"


def test_multipart_encoding() -> None:
    body, ctype = encode_multipart_form(
        {"mode": "signed-link", "title": "Track 1"},
        "file",
        "demo.mp3",
        b"\xff\xfb\x90\x00",
    )
    assert "multipart/form-data; boundary=" in ctype
    assert b'name="mode"\r\n\r\nsigned-link' in body
    assert b'filename="demo.mp3"' in body
    assert b"\xff\xfb\x90\x00" in body


def test_client_url_normalization() -> None:
    d = MusicClient("https://127.0.0.1:8786/api/music///")
    assert d.base_url == "https://127.0.0.1:8786/api/music"
    s = ShareClient("https://share.aitherium.com/api/share/")
    assert s.base_url == "https://share.aitherium.com/api/share"
