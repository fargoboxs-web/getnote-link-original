from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys


def _resolve_cli() -> list[str]:
    path = shutil.which("getnote-original")
    if path:
        return [path]
    if os.environ.get("GETNOTE_ORIGINAL_FORCE_INSTALLED") == "1":
        raise RuntimeError("getnote-original not found in PATH; run pip install -e .")
    return [sys.executable, "-m", "getnote_original.getnote_cli"]


def test_help() -> None:
    result = subprocess.run(_resolve_cli() + ["--help"], capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert "链接原文" in result.stdout


def test_status_json() -> None:
    result = subprocess.run(_resolve_cli() + ["--json", "status"], capture_output=True, text=True, check=False)
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "status"
    assert "official_cli" in payload["data"]
    desktop = payload["data"]["desktop_original_access"]
    assert "keychain_refresh_available" in desktop
    assert "original_access_ready" in desktop


def test_auth_bootstrap_json() -> None:
    result = subprocess.run(_resolve_cli() + ["--json", "auth", "bootstrap"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "auth.bootstrap"
    assert payload["data"]["keychain_refresh_available"] is True


def test_auth_recover_json() -> None:
    result = subprocess.run(_resolve_cli() + ["--json", "auth", "recover"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["command"] == "auth.recover"
    assert payload["data"]["original_access_ready"] is True


def test_live_original_known_note() -> None:
    note_id = os.environ.get("GETNOTE_E2E_NOTE_ID", "qJLWdRpVy5KXgamP")
    result = subprocess.run(
        _resolve_cli() + ["--json", "original", note_id],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["data"]["content"]
