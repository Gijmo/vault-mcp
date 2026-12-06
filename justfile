set shell := ["bash", "-euo", "pipefail", "-c"]

star := file_name(justfile_directory())

# List available recipes
default:
    @just --list

# Resolve the environment from the lock, exactly as CI does.
[doc('Resolve the environment from uv.lock, exactly as CI does')]
sync:
    uv sync --all-extras --locked

# The type check, matching CI (mypy strict; the fleet runs mypy only)
types:
    uv run mypy src tests

# Known-vulnerability scan. pip-audit is pulled ephemerally, not a project dep.
vuln:
    uv run --with pip-audit pip-audit

# Static analysis, scoped taint rules
sast:
    LANG=C.UTF-8 LC_ALL=C.UTF-8 opengrep scan --config rules/sast --error .

# Write a version into the version literal; the changelog skill's
# version_check.py names the one the door demands.
[doc('Write <version> into the version literal pyproject names')]
bump version:
    #!/usr/bin/env bash
    set -euo pipefail
    bare="{{version}}"
    bare="${bare#v}"
    # Resolve the literal the way the door does — from pyproject, never by
    # guessing src/<repo>/__init__.py: the import package and the repo name
    # diverge often enough to matter (personal-history-db ships phdb).
    path="$(sed -n '/^\[tool\.hatch\.version\]/,/^\[/p' pyproject.toml | sed -n 's/^path *= *"\(.*\)"/\1/p' | head -1)"
    if [[ -z "${path}" ]]; then
        echo "no [tool.hatch.version] path in pyproject.toml — nothing to bump" >&2
        exit 1
    fi
    sed -i -E 's/^__version__[[:space:]]*=[[:space:]]*"[^"]+"/__version__ = "'"${bare}"'"/' "${path}"
    grep -qx "__version__ = \"${bare}\"" "${path}" || { echo "literal write failed in ${path}" >&2; exit 1; }
    echo "wrote ${bare} to ${path}"
    echo "land it as: chore(release): ${bare} — the door mints v${bare} when it merges"

[doc('Remove caches and __pycache__ trees')]
clean:
    rm -rf .pytest_cache .mypy_cache .ruff_cache
    find . -name __pycache__ -type d -prune -exec rm -rf {} +
