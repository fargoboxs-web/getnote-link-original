from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path
from typing import Any

import click

from getnote_original.utils import getnote_backend as backend


_json_output = False
_repl_mode = False


def main() -> None:
    cli.main()


def envelope(ok: bool, command: str, data: Any = None, error: Exception | None = None) -> dict[str, Any]:
    return {
        "ok": ok,
        "command": command,
        "data": data,
        "error": None
        if error is None
        else {
            "type": type(error).__name__,
            "message": str(error),
        },
    }


def emit(data: Any, *, command: str, message: str = "") -> None:
    if _json_output:
        click.echo(json.dumps(envelope(True, command, data=data), ensure_ascii=False, indent=2))
        return
    if message:
        click.echo(message)
    if data is None:
        return
    if isinstance(data, str):
        click.echo(data)
    else:
        click.echo(json.dumps(data, ensure_ascii=False, indent=2))


def emit_error(error: Exception, *, command: str) -> None:
    if _json_output:
        click.echo(json.dumps(envelope(False, command, error=error), ensure_ascii=False))
    else:
        click.echo(f"Error: {error}", err=True)


def handle_errors(command: str):
    def decorator(func):
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                emit_error(exc, command=command)
                if not _repl_mode:
                    raise click.exceptions.Exit(1)

        wrapper.__name__ = func.__name__
        wrapper.__doc__ = func.__doc__
        return wrapper

    return decorator


@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, help="Output machine-readable JSON envelopes.")
@click.pass_context
def cli(ctx: click.Context, use_json: bool) -> None:
    """Fetch the verbatim 链接原文 (original linked source) of Get笔记 link-notes — the piece the official getnote CLI does not expose."""
    global _json_output
    _json_output = use_json
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


@cli.command()
@handle_errors("status")
def status() -> None:
    """Check official CLI auth and desktop original-access readiness."""
    data = {
        "official_cli": backend.official_auth_status(),
        "desktop_original_access": backend.desktop_auth_status(),
    }
    emit(data, command="status")


@cli.group()
def auth() -> None:
    """Repair Get笔记 original-access credentials."""


@auth.command("bootstrap")
@handle_errors("auth.bootstrap")
def auth_bootstrap() -> None:
    """Store the current desktop refresh token in macOS Keychain."""
    emit(backend.bootstrap_keychain_refresh_token(), command="auth.bootstrap")


@auth.command("recover")
@handle_errors("auth.recover")
def auth_recover() -> None:
    """Run the full original-access recovery chain without exporting notes."""
    emit(backend.recover_original_access(), command="auth.recover")


@cli.command()
@click.option("--limit", type=click.IntRange(1, 200), default=20, show_default=True, help="Number of recent notes to list.")
@click.option("--links-only/--all-types", default=True, show_default=True, help="Only return link notes by default.")
@click.option("--include-ai-content", is_flag=True, help="Include the official CLI's AI-organized content field.")
@handle_errors("recent")
def recent(limit: int, links_only: bool, include_ai_content: bool) -> None:
    """List recent Get笔记 notes using the official getnote CLI."""
    notes = backend.list_recent_notes(limit, links_only=links_only)
    if not include_ai_content:
        notes = [compact_note(note) for note in notes]
    emit(notes[:limit], command="recent")


@cli.command()
@click.argument("note_id_or_url")
@click.option("--format", "fmt", type=click.Choice(["text", "md", "json"]), default="text", show_default=True)
@click.option("--output", "-o", "output_path", type=click.Path(path_type=Path), help="Optional file path to write.")
@handle_errors("original")
def original(note_id_or_url: str, fmt: str, output_path: Path | None) -> None:
    """Fetch the exact content from the Get笔记 '链接原文' tab."""
    result = backend.fetch_original(note_id_or_url)
    rendered = render_original(result, fmt)
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")
        emit({"path": str(output_path), "note_id": result.note_id, "title": result.title}, command="original")
        return
    if _json_output:
        emit(result.raw, command="original")
    else:
        click.echo(rendered)


@cli.group(name="export")
def export_group() -> None:
    """Export Get笔记 content to local files."""


@export_group.command("recent")
@click.option("--limit", type=click.IntRange(1, 500), default=20, show_default=True, help="Number of recent notes to export.")
@click.option("--format", "fmt", type=click.Choice(["md", "json"]), default="md", show_default=True)
@click.option("--output", "-o", "output_path", type=click.Path(path_type=Path), required=True, help="Output file path.")
@click.option("--links-only/--all-types", default=True, show_default=True, help="Only export link notes by default.")
@handle_errors("export.recent")
def export_recent(limit: int, fmt: str, output_path: Path, links_only: bool) -> None:
    """Export recent notes with their exact '链接原文' content."""
    rows = backend.export_recent_originals(limit=limit, links_only=links_only)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        output_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        output_path.write_text(render_recent_markdown(rows), encoding="utf-8")
    emit(
        {
            "path": str(output_path),
            "requested": limit,
            "exported": len(rows),
            "ok": sum(1 for row in rows if row.get("ok")),
            "failed": sum(1 for row in rows if not row.get("ok")),
        },
        command="export.recent",
    )


@cli.command(name="export-recent")
@click.option("--limit", type=click.IntRange(1, 500), default=20, show_default=True)
@click.option("--format", "fmt", type=click.Choice(["md", "json"]), default="md", show_default=True)
@click.option("--output", "-o", "output_path", type=click.Path(path_type=Path), required=True)
@click.option("--links-only/--all-types", default=True, show_default=True)
@handle_errors("export-recent")
def export_recent_alias(limit: int, fmt: str, output_path: Path, links_only: bool) -> None:
    """Alias for 'export recent'."""
    ctx = click.get_current_context()
    ctx.invoke(export_recent, limit=limit, fmt=fmt, output_path=output_path, links_only=links_only)


@cli.command()
def repl() -> None:
    """Start a small interactive shell."""
    global _repl_mode
    _repl_mode = True
    click.echo("getnote-original REPL. Type 'help' or 'exit'.")
    while True:
        try:
            line = input("getnote> ").strip()
        except (EOFError, KeyboardInterrupt):
            click.echo()
            break
        if not line:
            continue
        if line in {"exit", "quit", ":q"}:
            break
        if line in {"help", "?"}:
            click.echo("Commands: status, auth recover, recent --limit 5, original <id>, export recent --limit 20 -o out.md")
            continue
        try:
            cli.main(args=shlex.split(line), standalone_mode=False)
        except SystemExit:
            pass
        except Exception as exc:
            click.echo(f"Error: {exc}", err=True)
    _repl_mode = False


def render_original(result: backend.OriginalResult, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(result.raw, ensure_ascii=False, indent=2)
    if fmt == "md":
        title = result.title or result.note_id
        return f"# {title}\n\n{result.content.strip()}\n"
    return result.content.strip() + "\n"


def render_recent_markdown(rows: list[dict[str, Any]]) -> str:
    lines = ["# Get笔记最近链接原文", ""]
    for row in rows:
        title = row.get("original_title") or row.get("list_title") or row.get("note_id") or f"Note {row.get('index')}"
        lines.extend(
            [
                f"## {row.get('index')}. {title}",
                "",
                f"- Note ID: {row.get('note_id', '')}",
                f"- Prime ID: {row.get('prime_id', '')}",
                f"- 列表标题: {row.get('list_title', '')}",
                f"- 更新时间: {row.get('updated_at', '')}",
                f"- 状态: {'ok' if row.get('ok') else 'failed'}",
                "",
            ]
        )
        if row.get("ok"):
            lines.extend([str(row.get("content") or "").strip(), ""])
        else:
            lines.extend([f"错误: {row.get('error', '')}", ""])
    return "\n".join(lines).strip() + "\n"


def compact_note(note: dict[str, Any]) -> dict[str, Any]:
    keep = {}
    for key in ("id", "note_id", "prime_id", "title", "note_type", "created_at", "updated_at", "url"):
        if key in note:
            keep[key] = note[key]
    tags = note.get("tags")
    if isinstance(tags, list):
        keep["tags"] = [
            tag.get("name") if isinstance(tag, dict) else str(tag)
            for tag in tags
            if tag
        ]
    return keep


if __name__ == "__main__":
    main()
