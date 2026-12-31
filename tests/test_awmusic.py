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


def test_share_list_grants_accepts_bare_list_and_dict_payloads(monkeypatch) -> None:
    import awmusic.client as mc

    sample = [
        {"slug": "s1", "filename": "a.mp3", "mode": "public", "size_bytes": 10, "view_count": 2}
    ]
    monkeypatch.setattr(
        mc, "_http_request", lambda *a, **kw: (200, {}, json.dumps(sample).encode())
    )
    grants = ShareClient("https://share.example/api/share", token="tok").list_grants()
    assert len(grants) == 1 and grants[0].slug == "s1"

    monkeypatch.setattr(
        mc, "_http_request",
        lambda *a, **kw: (200, {}, json.dumps({"items": sample}).encode()),
    )
    grants2 = ShareClient("https://share.example/api/share", token="tok").list_grants(mode="sso")
    assert grants2 == []


def test_download_audio_never_leaks_bearer_to_prefix_spoof_host(tmp_path, monkeypatch) -> None:
    import awmusic.client as mc

    seen_headers = []

    def fake_req(url, **kw):
        seen_headers.append((url, kw.get("headers")))
        return 200, {}, b"ID3audio"

    monkeypatch.setattr(mc, "_http_request", fake_req)
    client = MusicClient("https://music.example.com/api/music", token="secret-tok")

    client.download_audio(
        "https://music.example.com/api/music/sessions/1/audio/mp3", tmp_path / "a.mp3"
    )
    assert seen_headers[-1][1] == {"Authorization": "Bearer secret-tok"}

    client.download_audio("https://music.example.com.evil.test/api/music/x.mp3", tmp_path / "b.mp3")
    assert seen_headers[-1][1] is None

    # Session IDs with slashes must be percent-encoded (no path traversal)
    client.download_audio("../admin/secret", tmp_path / "c.mp3")
    assert "..%2Fadmin%2Fsecret" in seen_headers[-1][0]


def test_multipart_sanitizes_header_injection_and_revoke_quotes_slash(monkeypatch) -> None:
    import awmusic.client as mc

    body, _ = encode_multipart_form(
        {"title": "ok"},
        "file",
        'evil"\r\nX-Injected: yes\r\n.mp3',
        b"bytes",
    )
    assert b"\r\nX-Injected:" not in body

    seen_urls = []
    monkeypatch.setattr(
        mc, "_http_request", lambda url, **kw: (seen_urls.append(url) or (200, {}, b"{}"))
    )
    ShareClient("https://share.example/api/share", token="t").revoke("a/../../b")
    assert "a%2F..%2F..%2Fb" in seen_urls[0]


def test_compose_validation_and_invalid_json_raise_deck_error(monkeypatch) -> None:
    import awmusic.client as mc
    import pytest
    from awmusic import DeckError

    client = MusicClient("https://127.0.0.1:8786/api/music", token="t")
    with pytest.raises(DeckError, match="caption"):
        client.compose("   ")
    with pytest.raises(DeckError, match="duration"):
        client.compose("chill lofi", duration=0)
    with pytest.raises(DeckError, match="duration"):
        client.compose("chill lofi", duration=float("nan"))

    monkeypatch.setattr(mc, "_http_request", lambda *a, **kw: (200, {}, b"not-json"))
    with pytest.raises(DeckError, match="Invalid JSON"):
        client.health()


def test_play_rejects_flag_injection(capsys) -> None:
    rc = main(["play", "--", "--eval=bad"])
    assert rc == 1
    assert "Invalid track identifier" in capsys.readouterr().err

