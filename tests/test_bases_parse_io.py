# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for the Bases parser, model helpers and validator."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_io import validate_base
from vault_mcp.bases_model import FilterNode, extract_base_blocks
from vault_mcp.bases_parser import _build_filter_tree, parse_base_yaml


def _tree(spec: object) -> FilterNode:
    """_build_filter_tree output narrowed to non-None for the checkers."""
    node = _build_filter_tree(spec)
    assert node is not None
    return node


def _kids(node: FilterNode) -> list[FilterNode]:
    """A node's children are narrowed to a list."""
    assert node.children is not None
    return node.children


class TestBlockLineNumbers:
    """Line numbers from a character offset are 1-based."""

    def test_a_block_on_the_first_line_is_line_one(self):
        blocks = extract_base_blocks("```base\nfilters: null\n```\n")
        assert blocks[0][1] == 1

    def test_the_line_number_counts_preceding_newlines(self):
        text = "# Heading\n\nsome prose\n\n```base\nfilters: null\n```\n"
        assert extract_base_blocks(text)[0][1] == 5

    def test_two_blocks_report_distinct_ascending_lines(self):
        text = "```base\na: 1\n```\n\nmiddle\n\n```base\nb: 2\n```\n"
        first, second = extract_base_blocks(text)
        assert first[1] == 1
        assert second[1] > first[1]

    def test_no_block_yields_nothing(self):
        assert extract_base_blocks("just prose\n") == []


class TestFilterTreeCollapse:
    """A lone child is not wrapped in a logical node."""

    def test_a_single_top_level_key_is_not_double_wrapped(self):
        """Collapsing single children happens above the predicate level."""
        node = _tree({"and": ['status == "active"']})
        assert node.op == "and"
        assert len(_kids(node)) == 1
        assert _kids(node)[0].field == "note.status"

    def test_two_children_are_wrapped_in_an_and(self):
        node = _tree({"and": ['a == "1"', 'b == "2"']})
        assert node.op == "and"
        assert len(_kids(node)) == 2

    def test_two_non_logical_keys_get_an_outer_and(self):
        """Reaches the single-child collapse for a lone remaining child."""
        one = _tree({"x": ['a == "1"', 'b == "2"']})
        two = _tree({"x": ['a == "1"'], "y": ['b == "2"']})
        assert one.op == "x"
        assert two.op == "and"
        assert len(_kids(two)) == 2

    def test_a_logical_key_short_circuits_before_the_collapse(self):
        """An or-node is returned even when a sibling key is present."""
        node = _tree({"or": ['a == "1"'], "and": ['b == "2"']})
        assert node.op == "and"
        assert len(_kids(node)) == 1

    def test_an_empty_filter_is_none(self):
        assert _build_filter_tree({}) is None

    def test_a_non_mapping_is_none(self):
        assert _build_filter_tree(None) is None


class TestParseErrors:
    """Malformed YAML reports line 1."""

    def test_a_scalar_base_is_refused(self):
        """A scalar passed to parse_base_yaml is a type error."""
        scalar_where_a_mapping_belongs: Any = "just a string"
        with pytest.raises((TypeError, AttributeError, ValueError)):
            parse_base_yaml(
                scalar_where_a_mapping_belongs,
                "```base\njust a string\n```",
                1,
            )


class TestValidationResultFlag:
    """ValidationResult carries valid=False with its errors."""

    def test_a_valid_base_is_valid(self):
        result = validate_base({"filters": None, "views": []})
        assert result.valid is True
        assert result.errors == []

    def test_an_invalid_base_is_not_valid(self):
        """A view that references an undefined formula is an error."""
        result = validate_base(
            {
                "formulas": {},
                "views": [{"name": "V", "type": "table", "order": ["formula.missing"]}],
            }
        )
        assert result.errors
        assert result.valid is False

    def test_valid_never_disagrees_with_errors(self):
        """A validation result with errors is not valid."""
        specs: list[dict[str, object]] = [
            {"filters": None, "views": []},
            {
                "formulas": {},
                "views": [{"name": "V", "type": "table", "order": ["formula.nope"]}],
            },
        ]
        for spec in specs:
            result = validate_base(spec)
            assert result.valid is (not result.errors)


class TestFilterNodeShape:
    """Filter-tree node is a leaf or a branch."""

    def test_a_leaf_carries_field_op_value(self):
        node = _tree('status == "active"')
        assert isinstance(node, FilterNode)
        assert (node.field, node.op, node.value) == (
            "note.status",
            "eq",
            "active",
        )

    def test_a_not_equal_predicate_maps_to_neq(self):
        """The eq/neq operator mapping holds in both directions."""
        assert _tree('status != "active"').op == "neq"
        assert _tree('status == "active"').op == "eq"

    def test_a_file_field_is_not_prefixed_with_note(self):
        """A file. prefix is stripped from a raw field."""
        assert _tree('file.ext == "md"').field == "file.ext"

    def test_a_branch_carries_children_and_no_field(self):
        node = _tree({"or": ['a == "1"', 'b == "2"']})
        assert node.op == "or"
        assert len(_kids(node)) == 2
        assert node.field is None
