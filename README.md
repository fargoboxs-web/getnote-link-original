# getnote-link-original

A small Python CLI (command: `getnote-original`) that fetches the **verbatim 链接原文**
(the original linked-source text) of your Get笔记 / 得到大脑 link-notes — the one thing the
official [`@getnote/cli`](https://github.com/iswalle/getnote-cli) doesn't expose.

The official CLI returns a note's AI-organized summary. But the **exact original text** behind a
link lives only behind the desktop app's internal `/original` endpoint, which needs a desktop
**login-state token**. This tool recovers that token from your own logged-in macOS desktop app
and calls that endpoint — so an agent can pull clean source text to classify, reuse, or distill.

> 一个补官方 `@getnote/cli` 缺口的小 CLI：取出得到大脑链接笔记的**逐字「链接原文」**（官方 CLI 只给
> AI 整理后的摘要）。原文接口要桌面端登录态 token，本工具从你本机已登录的桌面 app 里恢复这个 token 再调用。

## What it's for

It's the **collection layer** of a personal "采集 → 知识库 → 复用" pipeline: grab the verbatim
source of a clipped article / 小红书 / 抖音 note, then hand it to Codex / Claude for
classification, reuse, or skill distillation. The design bet is **build-vs-buy**: let a GetNote
membership do the heavy "scrape + parse", and only build the one piece the official API can't give
you — the link original.

## How the token recovery works

Fetching 链接原文 needs a desktop access token. The CLI tries four sources in order, returning on
the first hit, and **never prints or logs tokens** (`redact_secrets` strips JWTs/refresh tokens
from all output):

1. **Local access token** — scan the desktop app's LevelDB for a valid, unexpired JWT.
2. **Local Storage refresh token** — exchange it for a fresh access token.
3. **macOS Keychain refresh token** — a persisted fallback (seed it via `auth bootstrap`).
4. **Background-wake the desktop app** — relaunch it quietly and poll for a new token.

## Install

```bash
pip install git+https://github.com/fargoboxs-web/getnote-link-original.git
# or, from a clone:
pip install -e .
```

Requires: Python ≥ 3.10 · `click` · the **Get笔记 desktop app, logged in** · **macOS** (uses
Keychain + the app's local storage).

## Usage

```bash
getnote-original status                                   # check official-CLI auth + original-access readiness
getnote-original --json auth recover                      # run the full token-recovery chain
getnote-original recent --limit 5                         # list recent link notes (via the official CLI)
getnote-original original <note-id-or-getnote-url> --format md
getnote-original export recent --limit 20 -o out.md       # batch-export recent originals
```

All commands accept `--json` for a machine-readable envelope `{ok, command, data, error}` — built
for agent automation. There's also a bundled agent skill in [`skills/getnote-original/`](skills/getnote-original/).

## Responsible use

- **Unofficial / community tool.** Not affiliated with or endorsed by Get笔记 (得到). It relies on
  the desktop app's **internal** API, which may change or break in future releases.
- **Your own account only.** It reads *your* local login state to fetch *your* notes' originals.
  Respect Get笔记's Terms of Service; this is for personal knowledge management and agent
  workflows, not bulk extraction or redistribution.
- **Token safety.** Access/refresh tokens stay in-process; they are never printed, logged, or
  written to output files, and are redacted from error messages.
- **macOS only.** The LevelDB + Keychain + app-wake paths are macOS-specific.

## Tests

`getnote_original/tests/test_core.py` is fully offline (synthetic tokens, mocked backend):

```bash
pytest getnote_original/tests/test_core.py -q
```

`test_full_e2e.py` exercises the live desktop path and **requires a logged-in Get笔记 desktop app**
— it's expected to fail without one.

## Credits

- Fills a gap left by the official [`@getnote/cli`](https://github.com/iswalle/getnote-cli) (MIT).
- The package layout was originally prototyped as an adapter inside the
  [CLI-Anything](https://github.com/HKUDS/CLI-Anything) harness (Apache-2.0); this repo is a
  standalone extraction of the author's own adapter code, decoupled from that harness.

## License

MIT — see [LICENSE](LICENSE).
