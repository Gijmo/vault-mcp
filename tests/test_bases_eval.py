# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for the Bases formula evaluator."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_eval import (
    FormulaDepthError,
    FormulaError,
    FormulaEvaluator,
)


def _ev(context: dict[str, object] | None = None, depth: int = 5):
    """An evaluator over `context`, with a small depth so limits are reachable."""
    return FormulaEvaluator(context or {}, depth, 0.5)


class TestArithmetic:
    """BinOp Add evaluates `+` on two numbers."""

    def test_adds_two_numbers(self):
        assert _ev({"a": 2, "b": 3}).evaluate("a + b") == 5

    def test_addition_is_not_modulo(self):
        # 7 + 3 == 10, 7 % 3 == 1 — kills the % mutant.
        assert _ev({"a": 7, "b": 3}).evaluate("a + b") == 10

    def test_addition_is_not_bitwise(self):
        # 6 + 3 == 9, 6 | 3 == 7, 6 & 3 == 2 — kills both bitwise mutants.
        assert _ev({"a": 6, "b": 3}).evaluate("a + b") == 9

    def test_addition_is_not_subtraction(self):
        assert _ev({"a": 10, "b": 4}).evaluate("a + b") == 14

    def test_none_operand_defaults_to_zero_not_minus_one(self):
        """`(left or 0)` — the `or -1` mutant changes this answer by one."""
        assert _ev({"a": None, "b": 5}).evaluate("a + b") == 5

    def test_string_concatenation_takes_the_string_branch(self):
        assert _ev({"a": "x", "b": "y"}).evaluate("a + b") == "xy"

    def test_list_concatenation_takes_the_list_branch(self):
        assert _ev({"a": [1], "b": [2]}).evaluate("a + b") == [1, 2]

    def test_string_plus_none_renders_empty_not_the_word_none(self):
        assert _ev({"a": "x", "b": None}).evaluate("a + b") == "x"


class TestComparisons:
    """Compare supports only `==` and `!=`; ordering comparisons raise."""

    def test_equality(self):
        assert _ev({"a": 5, "b": 3}).evaluate("a == b") is False
        assert _ev({"a": 3, "b": 3}).evaluate("a == b") is True

    def test_inequality(self):
        assert _ev({"a": 5, "b": 3}).evaluate("a != b") is True
        assert _ev({"a": 3, "b": 3}).evaluate("a != b") is False

    def test_eq_and_neq_are_not_each_other(self):
        """Equal operands under Eq and NotEq give opposite results."""
        ev = _ev({"a": 4, "b": 4})
        assert ev.evaluate("a == b") is not ev.evaluate("a != b")

    @pytest.mark.parametrize("expr", ["a > b", "a < b", "a >= b", "a <= b"])
    def test_ordering_comparisons_are_refused(self, expr):
        """Not supported, by design — and nothing asserted it before."""
        with pytest.raises(FormulaError, match="Unsupported"):
            _ev({"a": 5, "b": 3}).evaluate(expr)

    def test_chained_comparison_is_refused(self):
        """A comparison chain is rejected rather than evaluated on its first op."""
        with pytest.raises(FormulaError):
            _ev({"a": 1, "b": 2, "c": 3}).evaluate("a == b == c")


class TestMethodDispatch:
    """`if method == "replace"` / `"join"` / `"toString"` — name dispatch."""

    def test_replace_substitutes(self):
        assert _ev({"s": "a-b"}).evaluate('s.replace("-", "+")') == "a+b"

    def test_replace_requires_two_arguments(self):
        with pytest.raises(FormulaError, match="2 arguments"):
            _ev({"s": "ab"}).evaluate('s.replace("a")')

    def test_join_joins_a_list(self):
        assert _ev({"xs": ["a", "b"]}).evaluate('xs.join("-")') == "a-b"

    def test_join_defaults_to_comma_space(self):
        assert _ev({"xs": ["a", "b"]}).evaluate("xs.join()") == "a, b"

    def test_tostring_stringifies(self):
        assert _ev({"n": 7}).evaluate("n.toString()") == "7"

    def test_unknown_method_raises(self):
        """An unsupported construct raises rather than returning a value."""
        with pytest.raises(FormulaError, match="Unsupported"):
            _ev({"s": "a"}).evaluate("s.frobnicate()")


class TestFileAttributes:
    """`node.value.id == "file"` — the file.* attribute branch."""

    def test_file_attribute_reads_the_prefixed_context_key(self):
        assert _ev({"file.name": "Note"}).evaluate("file.name") == "Note"

    def test_a_non_file_name_is_not_treated_as_a_file_attribute(self):
        """`== "file"` takes the file branch and resolves `other`, not `file.attr`."""
        assert _ev({"other": None, "file.attr": "wrong"}).evaluate("other") is None


class TestDepthLimit:
    """`if self._current_depth > self.max_depth` — the boundary itself."""

    def test_nesting_at_the_limit_is_allowed(self):
        """Exactly max_depth must PASS. `>` mutated to `>=` rejects this."""
        ev = _ev({"a": 1}, depth=2)
        assert ev.evaluate('_if_(a == 1, _if_(a == 1, "y", "n"), "n")') == "y"

    def test_nesting_past_the_limit_raises(self):
        ev = _ev({"a": 1}, depth=1)
        with pytest.raises((FormulaDepthError, FormulaError)):
            ev.evaluate('_if_(a == 1, _if_(a == 1, "y", "n"), "n")')


class TestConstructRefusal:
    """Anything not in the allowlist must raise, not evaluate."""

    @pytest.mark.parametrize(
        "expr",
        [
            "[1, 2][0]",
            "{'a': 1}",
            "a if a else b",
        ],
    )
    def test_unsupported_constructs_raise(self, expr):
        with pytest.raises(FormulaError):
            _ev({"a": 1, "b": 2}).evaluate(expr)

    def test_a_name_missing_from_context_is_none(self):
        assert _ev({}).evaluate("nope") is None

    def test_lambda_is_supported_and_returns_its_node(self):
        """A lambda evaluates to its AST node for `.filter(...)` to apply."""
        import ast as _ast

        assert isinstance(_ev({}).evaluate("lambda x: x"), _ast.Lambda)
