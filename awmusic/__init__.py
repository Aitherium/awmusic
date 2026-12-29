"""awmusic — sovereign audio deck, local music generation, and artifact sharing brick.

Zero external dependencies (Python stdlib only). Speaks to:
  - Iris music router (`https://127.0.0.1:8786/api/music`) or local `acemusic` (`http://127.0.0.1:23765`)
  - Default public CDN library (`https://artifact.aitherium.com/acemusic-samples/*`)
  - Share Vault (`https://share.aitherium.com/api/share`) for Public, Signed Link, Email+NDA, and Private SSO grants
"""

from .client import (
    DEFAULT_LIBRARY,
    DEFAULT_MUSIC_URL,
    DEFAULT_SHARE_URL,
    VALID_MODES,
    DeckError,
    DeckTrack,
    MusicClient,
    ShareClient,
    ShareGrant,
    encode_multipart_form,
)

__version__ = "0.1.0"
__all__ = [
    "__version__",
    "DEFAULT_LIBRARY",
    "DEFAULT_MUSIC_URL",
    "DEFAULT_SHARE_URL",
    "VALID_MODES",
    "MusicClient",
    "DeckError",
    "DeckTrack",
    "ShareClient",
    "ShareGrant",
    "encode_multipart_form",
]
