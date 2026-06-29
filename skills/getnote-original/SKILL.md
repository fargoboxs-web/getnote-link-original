---
name: getnote-original
description: Use when an agent needs to list Get笔记 notes or export the exact content shown in Get笔记's 链接原文 tab, especially for recent link notes.
---

# Get笔记 链接原文（getnote-original）

Use `getnote-original` when the user asks to retrieve Get笔记 link originals rather than the AI-organized note content returned by the official `getnote` CLI.

## Commands

```bash
getnote-original status
getnote-original --json auth recover
getnote-original recent --limit 5
getnote-original original <note-id-or-getnote-url> --format md
getnote-original export recent --limit 20 --output outputs/recent-originals.md
```

For automation, put `--json` before the subcommand:

```bash
getnote-original --json export recent --limit 20 --format json --output outputs/recent-originals.json
```

## Backend Notes

- `recent` uses the official Get笔记 CLI.
- `recent` returns metadata by default. Do not treat the official CLI's `content` as 链接原文.
- `original` and `export recent` use the desktop app's local logged-in state and the internal `/original` endpoint.
- Run `auth recover` before asking the user to re-login; it tries Local Storage, Keychain, and a background desktop wake.
- Do not print tokens or credentials.
- If `status` reports the desktop state is unavailable, ask the user to open and log in to Get笔记 desktop.
