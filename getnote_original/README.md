# getnote-original

Agent-friendly CLI for Get笔记 link-original extraction.

## Install

```bash
cd getnote/agent-harness
pip install -e .
```

## Usage

Check readiness:

```bash
getnote-original status
```

Bootstrap and recover the Keychain fallback used for `链接原文` access:

```bash
getnote-original --json auth bootstrap
getnote-original --json auth recover
```

List recent link notes through the official Get笔记 CLI:

```bash
getnote-original recent --limit 5
```

`recent` defaults to metadata only. Add `--include-ai-content` only when you
need the official CLI's AI-organized note body.

Fetch one note's exact `链接原文` content:

```bash
getnote-original original qJLWdRpVy5KXgamP --format md
```

Export recent link originals:

```bash
getnote-original export recent --limit 20 --output outputs/recent-originals.md
```

Machine-readable output:

```bash
getnote-original --json export recent --limit 20 --format json --output outputs/recent-originals.json
```

## Agent Contract

- Prefer `--json` for automation.
- Use `status` or `auth recover` before asking the user to re-login.
- The command never prints Get笔记 access tokens or refresh tokens.
- `auth bootstrap` stores the desktop refresh token in macOS Keychain as a fallback.
- Batch export keeps going if one note fails and reports failures per row.
