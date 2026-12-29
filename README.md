# awmusic

Sovereign audio deck & music generation brick for the Aither World (`aw*` family) — zero external dependencies (Python stdlib only).

## Install

```bash
pip install awmusic
awmusic --self-test
```

## Commands

```bash
# Check ACE Music V1 Flash / Iris readiness
awmusic health --json

# Browse built-in artifact.aitherium.com tracks + local GPU studio sessions
awmusic library

# Compose a new 45s track on your local GPU and save it
awmusic compose "Dark obsidian ambient techno, 118 BPM, instrumental" --duration 45 -o track.mp3

# Download a default or studio track
awmusic download acemusic-lofi-chillhop-45s -o lofi.mp3

# Publish & manage Public / Signed Link / Email+NDA / Private SSO shares
awmusic share publish lofi.mp3 --mode public --title "Lo-fi Chillhop"
awmusic share list --mode all
awmusic share revoke <slug>
```

## Web UI

Open the native **Aither Deck** OS window (with 3-mode Web Audio API visualizer + Share Vault controls) at `https://aitherium.com/?app=music`.
