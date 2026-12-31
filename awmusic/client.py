"""Stdlib-only HTTP clients for Aither Deck (`awmusic`).

Zero imports from AitherOS `lib.*` or `services.*` (aw-family client-not-monolith law).
"""
from __future__ import annotations

import dataclasses
import json
import mimetypes
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_MUSIC_URL = "https://127.0.0.1:8786/api/music"
DEFAULT_SHARE_URL = "https://share.aitherium.com/api/share"
VALID_MODES = ("public", "signed-link", "email-gate", "sso")


class DeckError(RuntimeError):
    """Raised when an upstream music or Share Vault call fails."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


@dataclasses.dataclass(frozen=True)
class DeckTrack:
    id: str
    title: str
    artist: str
    url: str
    duration_seconds: float
    source: str = "default"
    visibility: str = "public"
    bpm: Optional[int] = None
    keyscale: Optional[str] = None
    format: str = "mp3"

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass(frozen=True)
class ShareGrant:
    slug: str
    filename: str
    mode: str
    size_bytes: int
    view_count: int
    url: str
    title: Optional[str] = None
    expires_at: Optional[str] = None
    revoked: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


DEFAULT_LIBRARY: Tuple[DeckTrack, ...] = (
    DeckTrack(
        id="acemusic-lofi-chillhop-45s",
        title="Lo-fi Chillhop",
        artist="ACE Music V1 Flash",
        url="https://artifact.aitherium.com/acemusic-samples/lofi-chillhop-45s.mp3",
        duration_seconds=45.0,
        source="default",
        visibility="public",
        bpm=83,
        keyscale="A minor",
        format="mp3",
    ),
    DeckTrack(
        id="acemusic-cybernetic-synthwave-45s",
        title="Cybernetic Synthwave",
        artist="ACE Music V1 Flash",
        url="https://artifact.aitherium.com/acemusic-samples/cybernetic-synthwave-45s.mp3",
        duration_seconds=45.0,
        source="default",
        visibility="public",
        bpm=120,
        keyscale="D major",
        format="mp3",
    ),
)


def _load_bearer_token(explicit: Optional[str] = None) -> Optional[str]:
    if explicit:
        return explicit.strip()
    for env_key in (
        "AWMUSIC_TOKEN",
        "AITHER_AUTH_TOKEN",
        "AITHER_ACCESS_TOKEN",
        "AITHER_API_KEY",
        "AITHER_TOKEN",
        "AITHER_BEARER",
    ):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    session_bearer = Path.home() / ".aither" / "session-bearer"
    if session_bearer.is_file():
        try:
            tok = session_bearer.read_text(encoding="utf-8").strip()
            if tok:
                return tok
        except OSError:
            pass
    auth_path = Path.home() / ".aither" / "auth.json"
    if auth_path.is_file():
        try:
            data = json.loads(auth_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key in ("access_token", "token", "bearer"):
                    if isinstance(data.get(key), str) and data[key].strip():
                        return data[key].strip()
        except (OSError, ValueError):
            pass
    return None


def _ssl_context(url: str, insecure: bool = False) -> Optional[ssl.SSLContext]:
    if not url.lower().startswith("https://"):
        return None
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if insecure or host in {"127.0.0.1", "localhost", "::1"} or host.startswith("10.89."):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    return ssl.create_default_context()


def _sanitize_header_param(value: str) -> str:
    """Strip CR/LF and escape quotes/backslashes for RFC 7578 header params."""
    cleaned = str(value).replace("\r", "").replace("\n", "")
    return cleaned.replace("\\", "\\\\").replace('"', '\\"')


def _same_origin_prefix(url: str, base_url: str) -> bool:
    """True only when ``url`` targets the exact same host/port/prefix as ``base_url``."""
    u = urllib.parse.urlsplit(url)
    b = urllib.parse.urlsplit(base_url)
    if (u.scheme.lower(), (u.hostname or "").lower(), u.port) != (
        b.scheme.lower(),
        (b.hostname or "").lower(),
        b.port,
    ):
        return False
    bpath = b.path.rstrip("/")
    upath = u.path
    return not bpath or upath == bpath or upath.startswith(bpath + "/")


def _decode_json(raw: bytes, url: str) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DeckError(f"Invalid JSON response from {url}: {exc}") from exc


def encode_multipart_form(
    fields: Dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: Optional[str] = None,
) -> Tuple[bytes, str]:
    """Build a standard RFC 7578 multipart/form-data payload using stdlib only."""
    boundary = f"----awmusic-{uuid.uuid4().hex}"
    safe_filename = _sanitize_header_param(Path(filename).name or filename)
    safe_field = _sanitize_header_param(file_field)
    ctype = (content_type or mimetypes.guess_type(safe_filename)[0] or "application/octet-stream")
    ctype = ctype.replace("\r", "").replace("\n", "")
    parts: List[bytes] = []
    for key, value in fields.items():
        safe_key = _sanitize_header_param(key)
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{safe_key}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{safe_field}"; filename="{safe_filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _http_request(
    url: str,
    *,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[bytes] = None,
    timeout: float = 30.0,
    insecure: bool = False,
) -> Tuple[int, Dict[str, str], bytes]:
    req_headers = {"User-Agent": "awmusic/0.1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    ctx = _ssl_context(url, insecure=insecure)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise DeckError(f"HTTP {exc.code} from {url}: {detail}", status=exc.code) from exc
    except TimeoutError as exc:
        raise DeckError(f"Request timed out for {url}: {exc}") from exc
    except urllib.error.URLError as exc:
        raise DeckError(f"Connection failed for {url}: {exc.reason}") from exc
    except OSError as exc:
        raise DeckError(f"Network error for {url}: {exc}") from exc


class MusicClient:
    """Client for Aither Deck music generation & session endpoints (Iris or raw acemusic)."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        token: Optional[str] = None,
        insecure: bool = False,
    ) -> None:
        raw = (
            base_url
            or os.environ.get("AWMUSIC_URL")
            or os.environ.get("AITHER_MUSIC_URL")
            or DEFAULT_MUSIC_URL
        ).rstrip("/")
        self.base_url = raw
        self.token = _load_bearer_token(token)
        self.insecure = insecure

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        h: Dict[str, str] = {}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if extra:
            h.update(extra)
        return h

    def health(self) -> Dict[str, Any]:
        url = f"{self.base_url}/health"
        _, _, raw = _http_request(
            url,
            headers=self._headers(),
            timeout=10.0,
            insecure=self.insecure,
        )
        data = _decode_json(raw, url)
        if not isinstance(data, dict):
            raise DeckError(f"Unexpected health payload from {url}")
        return data

    def list_sessions(self, *, query: str = "", sort: str = "newest") -> List[DeckTrack]:
        qs = urllib.parse.urlencode({"q": query, "sort": sort})
        url = f"{self.base_url}/sessions?{qs}"
        _, _, raw = _http_request(
            url,
            headers=self._headers(),
            timeout=15.0,
            insecure=self.insecure,
        )
        data = _decode_json(raw, url)
        rows = data.get("sessions") if isinstance(data, dict) else []
        out: List[DeckTrack] = []
        for r in rows or []:
            if not isinstance(r, dict) or not r.get("id"):
                continue
            sid = str(r["id"])
            out.append(
                DeckTrack(
                    id=sid,
                    title=str(r.get("title") or "Untitled Track"),
                    artist="ACE Music V1 Flash · Studio",
                    url=f"{self.base_url}/sessions/{urllib.parse.quote(sid, safe='')}/audio/mp3",
                    duration_seconds=float(r.get("seconds") or 0.0),
                    source="studio",
                    visibility="sso",
                    format="mp3",
                )
            )
        return out

    def library(self, *, include_studio: bool = True) -> List[DeckTrack]:
        tracks = list(DEFAULT_LIBRARY)
        if include_studio:
            try:
                tracks.extend(self.list_sessions())
            except DeckError:
                pass
        return tracks

    def compose(
        self,
        caption: str,
        *,
        lyrics: str = "",
        duration: float = 45.0,
        seed: Optional[int] = None,
        abc: bool = False,
        wait: bool = True,
        timeout_seconds: float = 240.0,
        audio_format: str = "mp3",
    ) -> Dict[str, Any]:
        import math

        clean_caption = str(caption or "").strip()
        if not clean_caption:
            raise DeckError("caption must be non-empty")
        dur = float(duration)
        if not math.isfinite(dur) or dur <= 0:
            raise DeckError(f"duration must be a positive finite number, got {duration!r}")
        payload: Dict[str, Any] = {
            "caption": clean_caption,
            "lyrics": lyrics,
            "duration": dur,
            "abc": abc,
            "wait": wait,
            "timeout_seconds": timeout_seconds,
            "format": audio_format,
        }
        if seed is not None:
            payload["seed"] = seed
        body = json.dumps(payload).encode("utf-8")
        url = f"{self.base_url}/generate"
        _, _, raw = _http_request(
            url,
            method="POST",
            headers=self._headers({"Content-Type": "application/json"}),
            body=body,
            timeout=max(timeout_seconds + 30.0, 60.0),
            insecure=self.insecure,
        )
        data = _decode_json(raw, url)
        if not isinstance(data, dict):
            raise DeckError(f"Unexpected compose payload from {url}")
        return data

    def download_audio(
        self,
        track_id_or_url: str,
        dest: Path,
        *,
        audio_format: str = "mp3",
    ) -> Path:
        url = track_id_or_url
        if not url.startswith(("http://", "https://")):
            default_match = next((t for t in DEFAULT_LIBRARY if t.id == track_id_or_url), None)
            if default_match:
                url = default_match.url
            else:
                safe_id = urllib.parse.quote(track_id_or_url, safe="")
                safe_fmt = urllib.parse.quote(audio_format, safe="")
                url = f"{self.base_url}/sessions/{safe_id}/audio/{safe_fmt}"
        _, _, data = _http_request(
            url,
            headers=self._headers() if _same_origin_prefix(url, self.base_url) else None,
            timeout=60.0,
            insecure=self.insecure,
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest


class ShareClient:
    """Client for Share Vault (`https://share.aitherium.com/api/share`)."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        *,
        token: Optional[str] = None,
    ) -> None:
        self.base_url = (
            base_url or os.environ.get("AWMUSIC_SHARE_URL") or DEFAULT_SHARE_URL
        ).rstrip("/")
        self.token = _load_bearer_token(token)

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        h: Dict[str, str] = {}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        if extra:
            h.update(extra)
        return h

    def list_grants(self, *, mode: Optional[str] = None) -> List[ShareGrant]:
        _, _, raw = _http_request(self.base_url, headers=self._headers(), timeout=15.0)
        data = _decode_json(raw, self.base_url)
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("items") or data.get("grants") or []
        else:
            rows = []
        out: List[ShareGrant] = []
        for r in rows:
            if not isinstance(r, dict) or not r.get("slug"):
                continue
            row_mode = str(r.get("mode") or "sso")
            if mode and mode != "all" and row_mode != mode:
                continue
            out.append(
                ShareGrant(
                    slug=str(r["slug"]),
                    filename=str(r.get("filename") or ""),
                    mode=row_mode,
                    size_bytes=int(r.get("size_bytes") or 0),
                    view_count=int(r.get("view_count") or 0),
                    url=str(r.get("url") or f"https://share.aitherium.com/s/{r['slug']}"),
                    title=r.get("title"),
                    expires_at=r.get("expires_at"),
                    revoked=bool(r.get("revoked")),
                )
            )
        return out

    def publish(
        self,
        file_path: Path,
        *,
        mode: str = "public",
        title: Optional[str] = None,
        slug: Optional[str] = None,
        ttl: Optional[str] = None,
        nda_required: bool = False,
    ) -> Dict[str, Any]:
        if mode not in VALID_MODES:
            raise DeckError(f"Invalid share mode {mode!r}; choose from {', '.join(VALID_MODES)}")
        if not file_path.is_file():
            raise DeckError(f"File not found: {file_path}")
        fields: Dict[str, str] = {"mode": mode}
        if title:
            fields["title"] = title
        if slug:
            fields["slug"] = slug
        if ttl:
            fields["ttl"] = ttl
        if nda_required:
            fields["nda_required"] = "true"
        body, content_type = encode_multipart_form(
            fields,
            "file",
            file_path.name,
            file_path.read_bytes(),
        )
        _, _, raw = _http_request(
            self.base_url,
            method="POST",
            headers=self._headers({"Content-Type": content_type}),
            body=body,
            timeout=60.0,
        )
        data = _decode_json(raw, self.base_url)
        if not isinstance(data, dict):
            raise DeckError(f"Unexpected publish payload from {self.base_url}")
        return data

    def revoke(self, slug: str) -> Dict[str, Any]:
        url = f"{self.base_url}/{urllib.parse.quote(slug, safe='')}"
        _, _, raw = _http_request(
            url,
            method="DELETE",
            headers=self._headers(),
            timeout=15.0,
        )
        if not raw:
            return {"ok": True, "slug": slug}
        data = _decode_json(raw, url)
        return data if isinstance(data, dict) else {"ok": True, "slug": slug}
