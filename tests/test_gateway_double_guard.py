# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Guard: no hand-rolled permissive Hades-gateway double in this repo's tests."""

from __future__ import annotations

import ast
from pathlib import Path

_TESTS_DIR = Path(__file__).parent

_SANCTIONED_PATH = "chaos/client/testing"


def _defines_gateway_call(node: ast.ClassDef) -> bool:
    """True if ``node`` defines a ``call(...)`` method taking a ``verb`` param."""
    return any(
        isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        and item.name == "call"
        and "verb"
        in {
            arg.arg
            for arg in (
                *item.args.posonlyargs,
                *item.args.args,
                *item.args.kwonlyargs,
            )
        }
        for item in node.body
    )


def test_no_permissive_gateway_double_in_tests() -> None:
    """Fail if any test class hand-rolls a ``call(verb, args)`` gateway double."""
    offenders: list[str] = []
    for py in sorted(_TESTS_DIR.rglob("*.py")):
        if _SANCTIONED_PATH in py.as_posix():
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        offenders.extend(
            f"{py.name}:{node.lineno}: {node.name}"
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef) and _defines_gateway_call(node)
        )
    assert not offenders, (
        "Permissive Hades-gateway double(s) found: a call(verb, args) canned "
        "transport must live in chaos.client.testing (ReplayTransport, keyed by "
        "(verb, args), raise-on-untaped), never hand-rolled in this repo's "
        f"tests. Offenders: {offenders}"
    )
