#!/usr/bin/env bash
set -euo pipefail

# Build a fresh environment from uv.lock and run the offline tests in it
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_REPRO="$(mktemp -d)"
trap 'rm -rf "$TMP_REPRO"' EXIT

echo "=== Creating isolated venv at $TMP_REPRO/.venv ==="
UV_PROJECT_ENVIRONMENT="$TMP_REPRO/.venv" uv sync --frozen --python 3.11 --extra dev --extra llm --project "$REPO_ROOT"

echo "=== Running offline test suite in isolated venv ==="
UV_PROJECT_ENVIRONMENT="$TMP_REPRO/.venv" uv run --project "$REPO_ROOT" pytest -m "not live" -ra

echo "=== Running deterministic benchmark & ablation reproduction ==="
UV_PROJECT_ENVIRONMENT="$TMP_REPRO/.venv" uv run --project "$REPO_ROOT" python "$REPO_ROOT/experiments/run_ablations.py" --out-dir "$TMP_REPRO/exp_out" >/dev/null || \
  UV_PROJECT_ENVIRONMENT="$TMP_REPRO/.venv" uv run --project "$REPO_ROOT" python "$REPO_ROOT/experiments/run_ablations.py" >/dev/null

echo "=== Clean isolated reproduction PASSED ==="
