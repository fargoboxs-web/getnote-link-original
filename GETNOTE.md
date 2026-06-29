# Get笔记 链接原文 CLI（getnote-original）

This harness turns Get笔记 link-original extraction into an agent-friendly CLI.

## Backend Map

- Official `getnote` CLI is used for stable public operations:
  - authentication status
  - recent note listing
- Get笔记 desktop local login state is used for the missing operation:
  - exact content from the app's `链接原文` tab via `/voicenotes/web/notes/{id}/original`

The harness does not print access tokens or refresh tokens.
It can store the desktop refresh token in macOS Keychain as a fallback.

## Commands

```bash
getnote-original status
getnote-original --json auth bootstrap
getnote-original --json auth recover
getnote-original recent --limit 5
getnote-original original qJLWdRpVy5KXgamP --format md
getnote-original export recent --limit 20 --output outputs/recent-originals.md
```

`recent` returns note metadata by default. Use `original` or `export recent`
for exact `链接原文` content.

Use `--json` before the command for machine-readable envelopes:

```bash
getnote-original --json export recent --limit 20 --format json --output outputs/recent-originals.json
```

## Known Limits

- The official `getnote` CLI must be installed for recent-note listing.
- Original extraction first tries local access, Local Storage refresh, Keychain refresh, then a background desktop wake.
- The Get笔记 desktop app must have a usable logged-in local state or a valid Keychain refresh fallback for original extraction.
- The `/original` endpoint is an internal desktop-web API and can change in future Get笔记 releases.
- The first harness focuses on link notes. Other note types may not expose `链接原文`.
