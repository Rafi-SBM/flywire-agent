# Test Report

| Phase | Date | Scope | Passed | Failed | Skipped / Deselected | Live Biological Tests | Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| Early offline suite | 2026-12-21 | Initial offline suite | 33 | 0 | 1 skipped | Blocked offline | Superseded by later expansion |
| Adversarial expansion | 2026-12-21 | Clean-venv baseline + adversarial expansion | 47 / 48 | 0 | 1 | `test_live_cave_discover_snapshots` skipped/deselected | `47` before adding `test_bio_benchmark_harness.py`, `48` after |
| **Full repo QA** | **2026-12-21** | **Full repo QA (`pytest -v`), `ruff`, `mypy`, clean-venv `verify_clean_repro.sh`** | **50** | **0** | **1** | **`test_live_cave_discover_snapshots` skipped / deselected (no CAVE token)** | Added `+2` regression tests in `tests/regression/test_regressions.py` (`51` collected = `50` offline + `1` live) |

## Commands run (`2026-12-21`)
- `uv run ruff check .`: **All checks passed** (`0` errors).
- `uv run mypy src benchmarks`: **Success: no issues found in 49 source files**.
- `uv run pytest -v`: **50 passed, 1 skipped in 12.73s** (`collected 51 items`; skipped `test_live_cave_discover_snapshots`).
- `bash scripts/verify_clean_repro.sh`: Clean temporary `.venv` synced from `uv.lock` (`188 packages`); `pytest -m "not live" -ra`: **50 passed, 1 deselected in 53.80s**; `experiments/run_ablations.py` exited `0`.
- `uv run python experiments/run_reproducibility_checks.py`: **7 / 7** reproducibility and adversarial checks (`manifest_replay_exact_match`, `corrupted_artifact_detected`, `missing_dataset_rejected`, `malformed_annotations_rejected`, `checksum_and_size_mismatch_rejected`, `unsupported_dataset_rejected`, `api_retry_limit_bounded`) passed (`all_checks_passed = true`).
- **Live CAVE:** `tests/integration/test_live_cave_optin.py::test_live_cave_discover_snapshots` stays **blocked/skipped** without user credentials (VALIDATION.md)).
