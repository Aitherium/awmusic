"""CLI entrypoint for `awmusic`."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional

from . import __version__
from .client import (
    DEFAULT_LIBRARY,
    VALID_MODES,
    DeckError,
    MusicClient,
    ShareClient,
    encode_multipart_form,
)


def _emit(data: Any, as_json: bool, fallback_lines: List[str]) -> None:
    if as_json:
        print(json.dumps(data, indent=2))
    else:
        for line in fallback_lines:
            print(line)


def _self_test() -> int:
    assert len(DEFAULT_LIBRARY) >= 2, "default library must include preloaded tracks"
    for t in DEFAULT_LIBRARY:
        assert t.url.startswith("https://artifact.aitherium.com/"), f"unexpected default url: {t.url}"
    body, ctype = encode_multipart_form(
        {"mode": "public", "title": "Self Test"},
        "file",
        "tone.mp3",
        b"ID3test",
    )
    assert ctype.startswith("multipart/form-data; boundary=----awmusic-")
    assert b'name="mode"' in body and b"ID3test" in body
    c = MusicClient("https://127.0.0.1:8786/api/music/")
    assert c.base_url == "https://127.0.0.1:8786/api/music"
    print(f"awmusic {__version__}: self-test OK ({len(DEFAULT_LIBRARY)} default tracks verified)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Emit machine-readable JSON")

    p = argparse.ArgumentParser(
        prog="awmusic",
        parents=[common],
        description="Aither Deck CLI — local music generation, library playback & artifact sharing.",
    )
    p.add_argument("--version", action="version", version=f"awmusic {__version__}")
    p.add_argument("--self-test", action="store_true", help="Run offline deterministic self-test and exit")
    p.add_argument("--url", help="Override Iris/music base URL (default: $AWMUSIC_URL or https://127.0.0.1:8786/api/music)")
    p.add_argument("--token", help="Bearer token override (default: $AWMUSIC_TOKEN / ~/.aither/auth.json)")

    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("health", parents=[common], help="Check ACE Music V1 Flash / Iris music readiness")

    lib_p = sub.add_parser("library", parents=[common], help="List default CDN tracks + local studio sessions")
    lib_p.add_argument("--default-only", action="store_true", help="List only built-in artifact.aitherium.com tracks")

    comp_p = sub.add_parser("compose", parents=[common], help="Generate a new track via ACE Music V1 Flash")
    comp_p.add_argument("caption", help="Style/prompt description")
    comp_p.add_argument("--lyrics", default="", help="Optional lyrics text")
    comp_p.add_argument("--duration", type=float, default=45.0, help="Target duration in seconds (default: 45)")
    comp_p.add_argument("--seed", type=int, default=None, help="Optional integer seed")
    comp_p.add_argument("--abc", action="store_true", help="Write ABC score before audio")
    comp_p.add_argument("--format", dest="fmt", choices=("mp3", "flac", "wav"), default="mp3")
    comp_p.add_argument("-o", "--out", type=Path, default=None, help="Download generated track to path")

    dl_p = sub.add_parser("download", parents=[common], help="Download a track from the default library or studio")
    dl_p.add_argument("track", help="Track ID, session ID, or URL")
    dl_p.add_argument("-o", "--out", type=Path, required=True, help="Output file path")
    dl_p.add_argument("--format", dest="fmt", choices=("mp3", "flac", "wav"), default="mp3")

    play_p = sub.add_parser("play", parents=[common], help="Play a track locally (mpv/ffplay/afplay) or print stream URL")
    play_p.add_argument("track", help="Track ID, session ID, or URL")

    share_p = sub.add_parser("share", parents=[common], help="Browse, publish, and revoke Share Vault artifacts")
    share_sub = share_p.add_subparsers(dest="share_cmd", required=True)

    sl_p = share_sub.add_parser("list", parents=[common], help="List Share Vault artifact grants")
    sl_p.add_argument("--mode", choices=("all", *VALID_MODES), default="all")

    sp_p = share_sub.add_parser("publish", parents=[common], help="Publish an artifact to Share Vault (Public/Signed/Email+NDA/SSO)")
    sp_p.add_argument("file", type=Path, help="Local file to publish")
    sp_p.add_argument("--mode", choices=VALID_MODES, default="public")
    sp_p.add_argument("--title", default=None)
    sp_p.add_argument("--slug", default=None)
    sp_p.add_argument("--ttl", default=None, help="Optional TTL (24h, 7d, 14d, 30d)")
    sp_p.add_argument("--nda", action="store_true", help="Require clickwrap NDA (email-gate)")

    sr_p = share_sub.add_parser("revoke", parents=[common], help="Revoke a Share Vault grant by slug")
    sr_p.add_argument("slug", help="Grant slug to revoke")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "json", False))

    if args.self_test:
        return _self_test()
    if not args.cmd:
        parser.print_help()
        return 0

    deck = MusicClient(args.url, token=args.token)
    try:
        if args.cmd == "health":
            info = deck.health()
            _emit(
                info,
                as_json,
                [
                    f"status: {info.get('status')} (ok={info.get('ok')})",
                    f"engine: {info.get('engine')} · {info.get('lm_backend')}/{info.get('flash_precision')} · {info.get('audio_device')}",
                ],
            )
            return 0 if info.get("ok") else 1

        if args.cmd == "library":
            tracks = deck.library(include_studio=not args.default_only)
            _emit(
                [t.to_dict() for t in tracks],
                as_json,
                [
                    f"{t.id:36s} | {t.duration_seconds:5.1f}s | {t.visibility:11s} | {t.title} ({t.url})"
                    for t in tracks
                ],
            )
            return 0

        if args.cmd == "compose":
            res = deck.compose(
                args.caption,
                lyrics=args.lyrics,
                duration=args.duration,
                seed=args.seed,
                abc=args.abc,
                wait=True,
                audio_format=args.fmt,
            )
            saved: Optional[str] = None
            if args.out and res.get("session_id"):
                saved = str(deck.download_audio(str(res["session_id"]), args.out, audio_format=args.fmt))
                res["saved_to"] = saved
            _emit(
                res,
                as_json,
                [
                    f"session: {res.get('session_id')} ({res.get('status')})",
                    f"ttfa: {res.get('ttfa_seconds')}s · elapsed: {res.get('elapsed_seconds')}s",
                    *(["saved: " + saved] if saved else []),
                ],
            )
            return 0 if res.get("ok") else 1

        if args.cmd == "download":
            saved = deck.download_audio(args.track, args.out, audio_format=args.fmt)
            _emit({"ok": True, "path": str(saved), "bytes": saved.stat().st_size}, as_json, [f"saved {saved} ({saved.stat().st_size} bytes)"])
            return 0

        if args.cmd == "play":
            import urllib.parse

            target = next((t.url for t in DEFAULT_LIBRARY if t.id == args.track), args.track)
            if not target.startswith(("http://", "https://")):
                if target.startswith("-"):
                    raise DeckError(f"Invalid track identifier: {target!r}")
                target = f"{deck.base_url}/sessions/{urllib.parse.quote(target, safe='')}/audio/mp3"
            for player, player_args in (
                ("mpv", ["--no-video", "--", target]),
                ("vlc", ["--play-and-exit", "--", target]),
                ("ffplay", ["-nodisp", "-autoexit", "-i", target]),
                ("afplay", [target]),
            ):
                if shutil.which(player):
                    return subprocess.call([player, *player_args])
            print(f"No local audio player (mpv/ffplay/afplay) found. Stream URL:\n{target}")
            return 0

        if args.cmd == "share":
            share = ShareClient(token=args.token)
            if args.share_cmd == "list":
                grants = share.list_grants(mode=args.mode)
                _emit(
                    [g.to_dict() for g in grants],
                    as_json,
                    [
                        f"{g.slug:28s} | {g.mode:11s} | {g.view_count:4d} views | {g.url}"
                        for g in grants
                    ]
                    or ["No Share Vault grants found."],
                )
                return 0
            if args.share_cmd == "publish":
                res = share.publish(
                    args.file,
                    mode=args.mode,
                    title=args.title,
                    slug=args.slug,
                    ttl=args.ttl,
                    nda_required=args.nda,
                )
                _emit(res, as_json, [f"published ({args.mode}): {res.get('signed_url') or res.get('url')}"])
                return 0
            if args.share_cmd == "revoke":
                res = share.revoke(args.slug)
                _emit(res, as_json, [f"revoked: {args.slug}"])
                return 0

    except DeckError as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc), "status": exc.status}))
        else:
            print(f"awmusic: {exc}", file=sys.stderr)
        return 1

    return 0
