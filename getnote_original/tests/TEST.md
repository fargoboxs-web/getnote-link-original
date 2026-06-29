# Test Plan

## Test Inventory Plan

- `test_core.py`: 5 unit tests planned.
- `test_full_e2e.py`: 3 subprocess tests planned.

## Unit Test Plan

Module: `utils.getnote_backend`

- `extract_note_id`: raw IDs, Get笔记 URLs, invalid input.
- `decode_jwt_payload`: valid JWT payload decoding.
- `redact_secrets`: JWT-like secrets are removed.

Module: `getnote_cli`

- `render_original`: markdown rendering.

Expected count: 5 tests.

## E2E Test Plan

- Run CLI `--help` through subprocess.
- Run CLI `--json status` and verify JSON envelope shape.
- Run CLI `original` against a known note when local Get笔记 desktop auth is available.

The live original test validates the real Get笔记 backend and should fail if desktop login state is unavailable.

## Test Results

Command:

```bash
/opt/miniconda3/bin/python -m pytest getnote_original/tests -q
```

Output:

```text
........                                                                 [100%]
8 passed in 0.51s
```

## Coverage Notes

- Unit tests cover parsing, JWT payload decoding, redaction, and rendering.
- Subprocess tests cover help, JSON status, and live original extraction.
- Batch export was validated separately with `getnote-original --json export recent --limit 20 --output outputs/recent-20-link-originals.md`; result was 20 exported, 20 ok, 0 failed.
