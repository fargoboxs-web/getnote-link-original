from __future__ import annotations

import base64
import json
from types import SimpleNamespace

from getnote_original.getnote_cli import render_original
from getnote_original.utils import getnote_backend as backend


def _jwt(payload: dict) -> str:
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    return f"eyJhbGciOiJub25lIn0.{encoded}.signature"


def test_extract_note_id_from_raw_prime_id() -> None:
    assert backend.extract_note_id("qJLWdRpVy5KXgamP") == "qJLWdRpVy5KXgamP"


def test_extract_note_id_from_getnote_url() -> None:
    url = "file:///Applications/Get笔记.app/index.html#/mine/notes/qJLWdRpVy5KXgamP"
    assert backend.extract_note_id(url) == "qJLWdRpVy5KXgamP"


def test_decode_jwt_payload() -> None:
    token = _jwt({"iss": "ddll_offical", "env": "production", "exp": 123})
    assert backend.decode_jwt_payload(token)["iss"] == "ddll_offical"


def test_redact_secrets() -> None:
    token = _jwt({"exp": 123})
    assert "[redacted-jwt]" in backend.redact_secrets(token)
    assert "[redacted-refresh-token]" in backend.redact_secrets("AAAAAAabc.def")


def test_render_original_markdown() -> None:
    result = backend.OriginalResult(
        note_id="abc",
        title="标题",
        content="原文",
        raw={"title": "标题", "content": "原文"},
    )
    assert render_original(result, "md") == "# 标题\n\n原文\n"


def test_recover_uses_local_access_without_refresh(monkeypatch) -> None:
    monkeypatch.setattr(backend, "read_local_access_token", lambda: "local-access")
    monkeypatch.setattr(
        backend,
        "refresh_access_token_from_sources",
        lambda attempts: (_ for _ in ()).throw(AssertionError("refresh should not run")),
    )

    result = backend.recover_access_token()

    assert result.token == "local-access"
    assert result.source == "local_access_token"
    assert result.attempts == ["local_access_token:ok"]


def test_recover_uses_local_refresh_and_syncs_keychain(monkeypatch) -> None:
    writes: list[str] = []
    monkeypatch.setattr(backend, "read_local_access_token", lambda: "")
    monkeypatch.setattr(backend, "read_refresh_tokens", lambda: ["AAAAAAlocal.refresh"])
    monkeypatch.setattr(backend, "read_keychain_refresh_token", lambda: "")
    monkeypatch.setattr(
        backend,
        "write_keychain_refresh_token",
        lambda token, raise_on_error=False: writes.append(token) or True,
    )

    def fake_request_json(url, *, method="GET", headers=None, body=None):
        assert body == {"refresh_token": "AAAAAAlocal.refresh"}
        return 200, {"h": {"c": 0}, "c": {"token": {"token": "new-access"}}}

    monkeypatch.setattr(backend, "request_json", fake_request_json)

    result = backend.recover_access_token()

    assert result.token == "new-access"
    assert result.source == "local_storage_refresh"
    assert writes == ["AAAAAAlocal.refresh"]


def test_recover_uses_keychain_refresh_when_local_refresh_missing(monkeypatch) -> None:
    monkeypatch.setattr(backend, "read_local_access_token", lambda: "")
    monkeypatch.setattr(backend, "read_refresh_tokens", lambda: [])
    monkeypatch.setattr(backend, "read_keychain_refresh_token", lambda: "AAAAAAkey.chain")

    def fake_request_json(url, *, method="GET", headers=None, body=None):
        assert body == {"refresh_token": "AAAAAAkey.chain"}
        return 200, {"h": {"c": 0}, "c": {"token": {"token": "keychain-access"}}}

    monkeypatch.setattr(backend, "request_json", fake_request_json)

    result = backend.recover_access_token(allow_desktop_wake=False)

    assert result.token == "keychain-access"
    assert result.source == "keychain_refresh"


def test_keychain_missing_return_code_does_not_crash(monkeypatch) -> None:
    monkeypatch.setattr(backend.shutil, "which", lambda name: "/usr/bin/security")
    monkeypatch.setattr(
        backend.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=44, stdout="", stderr="not found"),
    )

    assert backend.read_keychain_refresh_token() == ""


def test_parse_token_failed_forces_refresh(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(backend, "get_access_token", lambda: "old-access")
    monkeypatch.setattr(backend, "refresh_access_token", lambda: "new-access")

    def fake_request_original(note_id: str, token: str):
        calls.append(token)
        if token == "old-access":
            return 200, {"h": {"e": "ParseTokenFailed"}}
        return 200, {"h": {"c": 0}, "c": {"title": "标题", "content": "原文"}}

    monkeypatch.setattr(backend, "request_original_with_token", fake_request_original)

    result = backend.fetch_original("abcdefgh")

    assert calls == ["old-access", "new-access"]
    assert result.content == "原文"


def test_export_recent_records_preflight_recovery_failure(monkeypatch) -> None:
    note = {
        "id": "note123456",
        "note_id": "note123456",
        "title": "列表标题",
        "note_type": "link",
        "updated_at": "2026-06-09",
    }
    monkeypatch.setattr(backend, "list_recent_notes", lambda limit, links_only=True: [note])
    monkeypatch.setattr(
        backend,
        "recover_access_token",
        lambda: (_ for _ in ()).throw(
            backend.GetNoteBackendError(
                "could not get Getnote original access after trying all fallbacks. Attempts: local_access_token:missing"
            )
        ),
    )
    monkeypatch.setattr(
        backend,
        "fetch_original",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("fetch should not run after failed preflight")),
    )

    rows = backend.export_recent_originals(limit=1)

    assert rows[0]["ok"] is False
    assert "Attempts:" in rows[0]["error"]
