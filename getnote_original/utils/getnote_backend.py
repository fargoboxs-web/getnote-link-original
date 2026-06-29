from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


APP_DATA_DIR = Path.home() / "Library/Application Support/iget-biji-desktop"
LOCAL_STORAGE_DIR = APP_DATA_DIR / "Local Storage/leveldb"
ORIGINAL_API_BASE = "https://get-notes.luojilab.com"
REFRESH_API_URL = "https://notes-api.biji.com/account/v2/web/user/auth/refresh"
REFRESH_BEFORE_EXPIRE_SECONDS = 60
KEYCHAIN_SERVICE = "getnote-original"
KEYCHAIN_ACCOUNT = "desktop-refresh-token"
GETNOTE_BUNDLE_ID = "com.iget.biji.app"
DESKTOP_WAKE_WAIT_SECONDS = 8
DESKTOP_WAKE_POLL_SECONDS = 1.0

JWT_RE = re.compile(r"eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+")
REFRESH_RE = re.compile(r"AAAAAA[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


class GetNoteBackendError(RuntimeError):
    """Raised when the Getnote backend cannot complete a requested operation."""


@dataclass(frozen=True)
class OriginalResult:
    note_id: str
    title: str
    content: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class AccessTokenResult:
    token: str
    source: str
    attempts: list[str]


def find_official_cli() -> str | None:
    return shutil.which("getnote")


def official_auth_status() -> dict[str, Any]:
    binary = find_official_cli()
    if not binary:
        return {
            "available": False,
            "authenticated": False,
            "message": "official getnote CLI not found in PATH",
        }

    result = subprocess.run(
        [binary, "auth", "status"],
        capture_output=True,
        text=True,
        check=False,
    )
    combined = (result.stdout + result.stderr).strip()
    return {
        "available": True,
        "authenticated": result.returncode == 0 and "not authenticated" not in combined.lower(),
        "message": redact_secrets(combined),
    }


def list_recent_notes(limit: int = 20, *, links_only: bool = False) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    cursor: str | None = None
    seen_cursors: set[str] = set()
    page_size = min(max(limit, 20), 100)

    for _ in range(20):
        page = list_recent_notes_page(page_size, since_id=cursor)
        notes = page["notes"]
        for note in notes:
            if links_only and note.get("note_type") != "link":
                continue
            collected.append(note)
            if len(collected) >= limit:
                return collected[:limit]

        next_cursor = page.get("next_cursor")
        if not page.get("has_more") or next_cursor in (None, "", cursor):
            break
        cursor = str(next_cursor)
        if cursor in seen_cursors:
            break
        seen_cursors.add(cursor)

    return collected[:limit]


def list_recent_notes_page(limit: int = 20, *, since_id: str | None = None) -> dict[str, Any]:
    binary = find_official_cli()
    if not binary:
        raise GetNoteBackendError("official getnote CLI not found in PATH")

    command = [binary, "notes", "--limit", str(limit), "-o", "json"]
    if since_id:
        command.extend(["--since-id", since_id])

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = redact_secrets((result.stderr or result.stdout).strip())
        raise GetNoteBackendError(f"getnote notes failed: {detail}")

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise GetNoteBackendError(f"getnote notes returned non-JSON output: {result.stdout[:300]}") from exc

    data = payload.get("data", {})
    notes = data.get("notes", [])
    if not isinstance(notes, list):
        raise GetNoteBackendError("getnote notes response did not contain data.notes")

    return {
        "notes": notes,
        "has_more": bool(data.get("has_more")),
        "next_cursor": data.get("next_cursor"),
    }


def link_notes(notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [note for note in notes if note.get("note_type") == "link"]


def extract_note_id(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if re.match(r"^[A-Za-z0-9_-]{8,}$", raw):
        return raw

    decoded = safe_unquote(raw)
    for pattern in (
        r"/mine/notes/([A-Za-z0-9_-]+)",
        r"/notes/([A-Za-z0-9_-]+)",
        r"notes%2F([A-Za-z0-9_-]+)",
    ):
        match = re.search(pattern, decoded, flags=re.IGNORECASE) or re.search(pattern, raw, flags=re.IGNORECASE)
        if match:
            return match.group(1)
    return ""


def note_original_identifier(note: dict[str, Any]) -> str:
    for key in ("prime_id", "id", "note_id"):
        value = note.get(key)
        if value not in (None, ""):
            return str(value)
    raise GetNoteBackendError(f"note is missing an id field: {note!r}")


def fetch_original(note_id_or_url: str, *, access_token: str | None = None) -> OriginalResult:
    note_id = extract_note_id(note_id_or_url)
    if not note_id:
        raise GetNoteBackendError("missing note id")

    token = access_token or get_access_token()
    status, payload = request_original_with_token(note_id, token)

    if payload.get("message") == "ParseTokenFailed" or payload.get("h", {}).get("e") == "ParseTokenFailed":
        token = refresh_access_token()
        status, payload = request_original_with_token(note_id, token)

    if payload.get("h", {}).get("c") != 0 or not isinstance(payload.get("c"), dict):
        message = payload.get("message") or payload.get("h", {}).get("e") or f"HTTP {status}"
        raise GetNoteBackendError(f"Getnote original API failed: {message}")

    raw = payload["c"]
    return OriginalResult(
        note_id=note_id,
        title=str(raw.get("title") or ""),
        content=str(raw.get("content") or ""),
        raw=raw,
    )


def export_recent_originals(
    *,
    limit: int,
    links_only: bool = True,
) -> list[dict[str, Any]]:
    selected_notes = list_recent_notes(limit, links_only=links_only)
    preflight_token = ""
    preflight_error = ""

    try:
        preflight_token = recover_access_token().token
    except Exception as exc:
        preflight_error = str(exc)

    rows: list[dict[str, Any]] = []
    for index, note in enumerate(selected_notes[:limit], start=1):
        identifier = note_original_identifier(note)
        row: dict[str, Any] = {
            "index": index,
            "note_id": str(note.get("note_id") or note.get("id") or ""),
            "prime_id": str(note.get("prime_id") or ""),
            "list_title": note.get("title") or "",
            "note_type": note.get("note_type") or "",
            "created_at": note.get("created_at") or "",
            "updated_at": note.get("updated_at") or "",
            "ok": False,
        }
        try:
            if preflight_error:
                raise GetNoteBackendError(preflight_error)
            original = fetch_original(identifier, access_token=preflight_token or None)
            row.update(
                {
                    "ok": True,
                    "original_id": original.note_id,
                    "original_title": original.title,
                    "content": original.content,
                    "content_length": len(original.content),
                }
            )
        except Exception as exc:  # Keep batch export useful when a single note fails.
            row["error"] = str(exc)
        rows.append(row)

    return rows


def desktop_auth_status() -> dict[str, Any]:
    access_token = read_local_access_token()
    refresh_tokens = read_refresh_tokens()
    keychain_synced = sync_local_refresh_token_to_keychain(refresh_tokens)
    keychain_refresh_available = bool(read_keychain_refresh_token())
    return {
        "app_data_dir": str(APP_DATA_DIR),
        "app_data_dir_exists": APP_DATA_DIR.exists(),
        "local_storage_dir_exists": LOCAL_STORAGE_DIR.exists(),
        "access_token_available": bool(access_token),
        "refresh_token_available": bool(refresh_tokens),
        "keychain_refresh_available": keychain_refresh_available,
        "keychain_synced_from_local_storage": keychain_synced,
        "original_access_ready": bool(access_token or refresh_tokens or keychain_refresh_available),
    }


def get_access_token() -> str:
    return recover_access_token().token


def read_local_access_token() -> str:
    tokens: list[dict[str, Any]] = []
    seen: set[str] = set()
    now = int(time.time())

    for file_path in leveldb_files():
        text = file_path.read_bytes().decode("latin1", errors="ignore")
        for match in JWT_RE.finditer(text):
            token = match.group(0)
            if token in seen:
                continue
            seen.add(token)
            try:
                payload = decode_jwt_payload(token)
            except Exception:
                continue
            if payload.get("iss") == "ddll_offical" and payload.get("env") == "production":
                exp = int(payload.get("exp") or 0)
                iat = int(payload.get("iat") or 0)
                if exp > now + REFRESH_BEFORE_EXPIRE_SECONDS:
                    tokens.append({"token": token, "exp": exp, "iat": iat})

    tokens.sort(key=lambda item: (item["exp"], item["iat"]), reverse=True)
    return str(tokens[0]["token"]) if tokens else ""


def read_refresh_tokens() -> list[str]:
    tokens: set[str] = set()
    for file_path in leveldb_files():
        text = file_path.read_bytes().decode("latin1", errors="ignore")
        for match in REFRESH_RE.finditer(text):
            tokens.add(match.group(0))
    return sorted(tokens, key=len, reverse=True)


def refresh_access_token() -> str:
    return recover_access_token(skip_local_access=True).token


def recover_access_token(*, skip_local_access: bool = False, allow_desktop_wake: bool = True) -> AccessTokenResult:
    attempts: list[str] = []
    if skip_local_access:
        attempts.append("local_access_token:skipped")
    else:
        token = read_local_access_token()
        if token:
            attempts.append("local_access_token:ok")
            return AccessTokenResult(token=token, source="local_access_token", attempts=attempts)
        attempts.append("local_access_token:missing")

    refreshed = refresh_access_token_from_sources(attempts)
    if refreshed:
        return refreshed

    if allow_desktop_wake:
        if wake_getnote_desktop_background():
            attempts.append("desktop_wake:started")
        else:
            attempts.append("desktop_wake:failed")
        recovered = wait_for_desktop_token_after_wake(attempts, skip_local_access=skip_local_access)
        if recovered:
            return recovered

    raise GetNoteBackendError(recovery_failure_message(attempts))


def refresh_access_token_from_sources(attempts: list[str]) -> AccessTokenResult | None:
    local_tokens = read_refresh_tokens()
    if local_tokens:
        attempts.append("local_storage_refresh:found")
        sync_local_refresh_token_to_keychain(local_tokens)
    else:
        attempts.append("local_storage_refresh:missing")

    keychain_token = read_keychain_refresh_token()
    if keychain_token:
        attempts.append("keychain_refresh:found")
    else:
        attempts.append("keychain_refresh:missing")

    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for source, refresh_token in [
        *[("local_storage_refresh", token) for token in local_tokens],
        ("keychain_refresh", keychain_token),
    ]:
        if not refresh_token or refresh_token in seen:
            continue
        seen.add(refresh_token)
        candidates.append((source, refresh_token))

    for source, refresh_token in candidates:
        try:
            _, payload = request_json(
                REFRESH_API_URL,
                method="POST",
                body={"refresh_token": refresh_token},
            )
            token = payload.get("c", {}).get("token", {}).get("token")
            if payload.get("h", {}).get("c") == 0 and token:
                attempts.append(f"{source}:ok")
                return AccessTokenResult(token=str(token), source=source, attempts=attempts)
            last_error = payload.get("h", {}).get("e") or f"refresh failed with code {payload.get('h', {}).get('c')}"
            attempts.append(f"{source}:failed:{redact_secrets(str(last_error))}")
        except Exception as exc:
            attempts.append(f"{source}:failed:{redact_secrets(str(exc))}")
    return None


def wait_for_desktop_token_after_wake(
    attempts: list[str],
    *,
    skip_local_access: bool,
    timeout_seconds: int = DESKTOP_WAKE_WAIT_SECONDS,
) -> AccessTokenResult | None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        time.sleep(DESKTOP_WAKE_POLL_SECONDS)
        token = read_local_access_token()
        if token:
            attempts.append("post_wake_local_access_token:ok")
            return AccessTokenResult(token=token, source="post_wake_local_access_token", attempts=attempts)

        local_tokens = read_refresh_tokens()
        if local_tokens:
            attempts.append("post_wake_local_storage_refresh:found")
            sync_local_refresh_token_to_keychain(local_tokens)
            refreshed = refresh_access_token_from_sources(attempts)
            if refreshed:
                return refreshed

    attempts.append("post_wake_local_storage:missing")
    return None


def bootstrap_keychain_refresh_token() -> dict[str, Any]:
    refresh_tokens = read_refresh_tokens()
    if refresh_tokens:
        write_keychain_refresh_token(refresh_tokens[0], raise_on_error=True)
        return {
            "keychain_refresh_saved": True,
            "source": "local_storage",
            "local_refresh_token_count": len(refresh_tokens),
            "keychain_refresh_available": bool(read_keychain_refresh_token()),
        }

    if read_keychain_refresh_token():
        return {
            "keychain_refresh_saved": False,
            "source": "keychain_existing",
            "local_refresh_token_count": 0,
            "keychain_refresh_available": True,
        }

    raise GetNoteBackendError(
        "no Local Storage refresh token found to bootstrap Keychain; open Get笔记 desktop and try again"
    )


def recover_original_access() -> dict[str, Any]:
    result = recover_access_token()
    return {
        "original_access_ready": True,
        "source": result.source,
        "attempts": result.attempts,
        "desktop_original_access": desktop_auth_status(),
    }


def recovery_failure_message(attempts: list[str]) -> str:
    return (
        "could not get Getnote original access after trying local access token, "
        "Local Storage refresh token, Keychain refresh token, desktop background wake, "
        "and post-wake Local Storage retry. "
        f"Attempts: {', '.join(attempts)}. "
        "Please open and log in to Get笔记 desktop."
    )


def sync_local_refresh_token_to_keychain(refresh_tokens: list[str] | None = None) -> bool:
    tokens = refresh_tokens if refresh_tokens is not None else read_refresh_tokens()
    if not tokens:
        return False
    try:
        return write_keychain_refresh_token(tokens[0])
    except Exception:
        return False


def read_keychain_refresh_token() -> str:
    binary = shutil.which("security")
    if not binary:
        return ""
    result = subprocess.run(
        [
            binary,
            "find-generic-password",
            "-s",
            KEYCHAIN_SERVICE,
            "-a",
            KEYCHAIN_ACCOUNT,
            "-w",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ""
    token = result.stdout.strip()
    return token if REFRESH_RE.fullmatch(token) else ""


def write_keychain_refresh_token(refresh_token: str, *, raise_on_error: bool = False) -> bool:
    if not refresh_token or not REFRESH_RE.fullmatch(refresh_token):
        if raise_on_error:
            raise GetNoteBackendError("invalid Getnote refresh token shape; not writing to Keychain")
        return False

    binary = shutil.which("security")
    if not binary:
        if raise_on_error:
            raise GetNoteBackendError("macOS security command not found; cannot write Keychain fallback")
        return False

    if read_keychain_refresh_token() == refresh_token:
        return True

    result = subprocess.run(
        [
            binary,
            "add-generic-password",
            "-a",
            KEYCHAIN_ACCOUNT,
            "-s",
            KEYCHAIN_SERVICE,
            "-U",
            "-w",
            refresh_token,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return True

    detail = redact_secrets((result.stderr or result.stdout).strip())
    if "already exists" in detail.lower():
        delete_keychain_refresh_token()
        retry = subprocess.run(
            [
                binary,
                "add-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
                refresh_token,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if retry.returncode == 0:
            return True
        detail = redact_secrets((retry.stderr or retry.stdout).strip())

    if raise_on_error:
        raise GetNoteBackendError(f"could not write Getnote refresh token to Keychain: {detail}")
    return False


def delete_keychain_refresh_token() -> bool:
    binary = shutil.which("security")
    if not binary:
        return False
    result = subprocess.run(
        [
            binary,
            "delete-generic-password",
            "-s",
            KEYCHAIN_SERVICE,
            "-a",
            KEYCHAIN_ACCOUNT,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def wake_getnote_desktop_background() -> bool:
    result = subprocess.run(
        ["open", "-g", "-b", GETNOTE_BUNDLE_ID],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def request_original_with_token(note_id: str, token: str) -> tuple[int, dict[str, Any]]:
    url = f"{ORIGINAL_API_BASE}/voicenotes/web/notes/{urllib.parse.quote(note_id)}/original"
    return request_json(
        url,
        headers={
            "Authorization": f"Bearer {token}",
        },
    )


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    payload = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method=method,
        headers={
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            **(headers or {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode("utf-8")
            status = response.status
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    except OSError as exc:
        raise GetNoteBackendError(f"request failed: {exc}") from exc

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GetNoteBackendError(f"non-JSON response from {url}: {text[:160]}") from exc

    return status, parsed if isinstance(parsed, dict) else {"data": parsed}


def decode_jwt_payload(jwt: str) -> dict[str, Any]:
    parts = jwt.split(".")
    if len(parts) < 2:
        raise ValueError("invalid JWT")
    payload = parts[1].replace("-", "+").replace("_", "/")
    padded = payload + "=" * (-len(payload) % 4)
    return json.loads(base64.b64decode(padded).decode("utf-8"))


def leveldb_files() -> list[Path]:
    if not LOCAL_STORAGE_DIR.exists():
        return []
    return sorted(
        [
            path
            for path in LOCAL_STORAGE_DIR.iterdir()
            if path.is_file() and path.suffix in {".log", ".ldb"}
        ]
    )


def safe_unquote(value: str) -> str:
    try:
        return urllib.parse.unquote(value)
    except Exception:
        return value


def redact_secrets(text: str) -> str:
    text = JWT_RE.sub("[redacted-jwt]", text)
    text = REFRESH_RE.sub("[redacted-refresh-token]", text)
    text = re.sub(r"([A-Za-z0-9_-]{12})[A-Za-z0-9_-]{20,}([A-Za-z0-9_-]{4})", r"\1...[redacted]...\2", text)
    return text
