# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for the Bases model — dataclass defaults and helpers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_model import (
    Base,
    QueryResult,
    Summary,
    _classify_formula_tier,
    _parse_summary,
    extract_base_blocks,
)


class TestDataclassDefaults:
    """Dataclass defaults on a fresh base model."""

    def test_a_base_defaults_to_line_number_zero(self):
        base = Base(filters=None, formulas={}, views=[])
        assert base.line_number == 0

    def test_the_unset_line_number_cannot_collide_with_a_real_one(self):
        """The invariant of the default, not a fixed literal."""
        parsed = extract_base_blocks("```base\nfilters: null\n```\n")
        real_line_numbers = [line for _, line in parsed]
        assert min(real_line_numbers) >= 1

        unset = Base(filters=None, formulas={}, views=[]).line_number
        assert unset not in real_line_numbers
        assert unset < min(real_line_numbers)

    def test_a_query_result_defaults_to_total_zero(self):
        result = QueryResult(notes=[], warnings=[], view_name=None)
        assert result.total == 0

    def test_an_empty_query_result_total_matches_its_note_count(self):
        """A result with no notes has a total equal to its note count."""
        result = QueryResult(notes=[], warnings=[], view_name=None)
        assert result.total == len(result.notes)

    def test_the_other_defaults_are_empty_containers(self):
        base = Base(filters=None, formulas={}, views=[])
        result = QueryResult(notes=[], warnings=[], view_name=None)
        assert base.summaries == []
        assert base.raw_yaml == ""
        assert result.view_properties == {}
        assert result.summaries == {}
        assert result.groups == []

    def test_default_containers_are_not_shared_between_instances(self):
        """Default list fields are fresh per instance."""
        a = Base(filters=None, formulas={}, views=[])
        b = Base(filters=None, formulas={}, views=[])
        a.summaries.append(Summary(name="x", function="count", property=None))
        assert b.summaries == []


class TestTierFallback:
    """_classify_formula_tier returns 2 for the tier-2 case."""

    @pytest.mark.parametrize(
        "expression",
        ["kebab-case", "dotted.path", "has space", "123abc", "", "   "],
    )
    def test_an_unclassifiable_expression_is_tier_two(self, expression):
        assert _classify_formula_tier(expression) == 2

    def test_the_fallback_is_two_not_one(self):
        """A bare word classifies as tier 1."""
        assert _classify_formula_tier("status") == 1
        assert _classify_formula_tier("sta-tus") == 2

    def test_the_fallback_is_two_not_three(self):
        """The formula tier is never 3."""
        assert _classify_formula_tier("kebab-case") in (1, 2)
        assert _classify_formula_tier("kebab-case") == 2

    def test_a_paren_expression_is_tier_two_without_the_pattern_list(self):
        """Tier-2 classification of formula expressions."""
        for expr in (
            "html(x)",
            "if(a, b, c)",
            'note["t"].map(x => x)',
            'note["t"].join(", ")',
            'x.replace("a", "b")',
            "n.toString()",
        ):
            assert _classify_formula_tier(expr) == 2


class TestBlockLineNumberParity:
    """Line count is newline count plus one, for odd operands."""

    def test_three_preceding_newlines_is_line_four(self):
        text = "a\nb\nc\n```base\nfilters: null\n```\n"
        assert extract_base_blocks(text)[0][1] == 4

    def test_five_preceding_newlines_is_line_six(self):
        text = "a\nb\nc\nd\ne\n```base\nfilters: null\n```\n"
        assert extract_base_blocks(text)[0][1] == 6

    def test_the_line_number_increases_by_one_per_added_line(self):
        """The relationship between the operands, across both parities."""
        seen = []
        for n in range(6):
            text = "x\n" * n + "```base\nfilters: null\n```\n"
            seen.append(extract_base_blocks(text)[0][1])
        assert seen == [1, 2, 3, 4, 5, 6]


class TestParseSummary:
    """_parse_summary returns a summary for a count expression."""

    def test_a_bare_function_name_parses(self):
        s = _parse_summary("s", "count")
        assert (s.name, s.function, s.property) == ("s", "count", None)

    def test_a_function_with_a_property_parses(self):
        s = _parse_summary("s", "sum(price)")
        assert (s.function, s.property) == ("sum", "price")

    def test_surrounding_whitespace_is_stripped(self):
        assert _parse_summary("s", "  count  ").function == "count"

    def test_an_unparseable_expression_falls_back_to_count(self):
        """A non-matching expression yields a count summary."""
        s = _parse_summary("s", "!!!")
        assert (s.function, s.property) == ("count", None)

    def test_the_fallback_keeps_the_caller_s_name(self):
        assert _parse_summary("mine", "!!!").name == "mine"

    def test_a_property_containing_parens_is_kept_whole(self):
        """Greedy paren capture keeps a nested call intact."""
        assert _parse_summary("s", "sum(f(x))").property == "f(x)"
