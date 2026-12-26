#!/usr/bin/env bash
# The gate: lint, format, lock consistency, then the test suite, with a source-bound receipt under .artifacts/
# (what was tested, and that the tree did not change while it ran).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
uv sync --locked
mkdir -p .artifacts
umask 077
invocation="$(mktemp -d "$ROOT/.artifacts/check-XXXXXXXX")"
.venv/bin/python scripts/source-identity.py > "$invocation/source.json"
finish() {
    result=$?
    .venv/bin/python scripts/source-identity.py > "$invocation/final-source.json" || result=1
    if ! cmp -s "$invocation/source.json" "$invocation/final-source.json"; then
        echo "Source changed during verification; rerun against the final tree" >&2
        result=1
    fi
    printf '%s\n' "$result" > "$invocation/exit-code.txt"
    exit "$result"
}
trap finish EXIT
printf 'Evidence: %s\n' "$invocation"
.venv/bin/ruff check src tests scripts evals & p_ruff=$!
.venv/bin/ruff format --check src tests scripts evals & p_fmt=$!
# The images install the hash locks; they must be exactly uv.lock's runtime set (and plus the login extra).
(
    uv export --frozen --no-dev --no-emit-project --no-header --quiet -o "$invocation/requirements-runtime.lock"
    if ! diff -u requirements-runtime.lock "$invocation/requirements-runtime.lock"; then
        echo "requirements-runtime.lock is stale: run make lock" >&2
        exit 1
    fi
) & p_rt=$!
(
    uv export --frozen --no-dev --extra login --no-emit-project --no-header --quiet -o "$invocation/requirements-login.lock"
    if ! diff -u requirements-login.lock "$invocation/requirements-login.lock"; then
        echo "requirements-login.lock is stale: run make lock" >&2
        exit 1
    fi
) & p_login=$!
(
    .venv/bin/python scripts/export-patchright-lock.py -o "$invocation/requirements-patchright.lock"
    if ! diff -u requirements-patchright.lock "$invocation/requirements-patchright.lock"; then
        echo "requirements-patchright.lock is stale: run make lock" >&2
        exit 1
    fi
) & p_pr=$!
status=0
for pid in "$p_ruff" "$p_fmt" "$p_rt" "$p_login" "$p_pr"; do
    wait "$pid" || status=$?
done
if (( status != 0 )); then exit "$status"; fi
if [ "${PYTEST_DISABLE_PLUGIN_AUTOLOAD:-}" = 1 ]; then
    .venv/bin/python -m pytest --junitxml="$invocation/junit.xml" "$@" 2>&1 | tee "$invocation/tests.log"
else
    .venv/bin/python -m pytest -n auto --dist worksteal --junitxml="$invocation/junit.xml" "$@" 2>&1 | tee "$invocation/tests.log"
fi
