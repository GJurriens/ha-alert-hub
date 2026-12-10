#!/usr/bin/env bash
# Lint, type-check and test in a Python 3.14 container (Home Assistant needs 3.14).
# The library is taken from ../aiocap-alerts when present, else from PyPI.
# Pass "fix" as the first argument to apply ruff fixes and formatting first.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "$HOME/.cache/alert-hub-pip"
LIB="$(cd .. && pwd)/aiocap-alerts"
MOUNT=(); [ -d "$LIB" ] && MOUNT=(-v "$LIB:/aiolib:ro")
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$HOME/.cache/alert-hub-pip:/tmp/.cache/pip" "${MOUNT[@]}" -v "$PWD:/src" -w /src python:3.14-slim bash -c '
  if [ ! -x .venv-docker/bin/pytest ]; then
    python -m venv .venv-docker && .venv-docker/bin/pip -q install -r requirements-test.txt ruff mypy
  fi
  if [ -d /aiolib ]; then cp -r /aiolib /tmp/aiolib && .venv-docker/bin/pip -q install --no-deps --force-reinstall /tmp/aiolib >/dev/null; else .venv-docker/bin/pip -q install aiocap-alerts; fi
  if [ "${1:-}" = fix ]; then shift; .venv-docker/bin/ruff check --fix --unsafe-fixes . || true; .venv-docker/bin/ruff format .; fi
  .venv-docker/bin/ruff check . && .venv-docker/bin/ruff format --check . && .venv-docker/bin/mypy && .venv-docker/bin/pytest -q -p no:cacheprovider "$@"' _ "$@"
