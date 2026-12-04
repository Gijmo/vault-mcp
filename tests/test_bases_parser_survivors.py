# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for bases_parser — the branches the happy path skips."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_parser import (
    _build_filter_tree,
    parse_base_yaml,
    parse_file,
)


class TestNoneChildrenAreSkipped:
    """A child that fails to parse is dropped."""

    def test_a_none_child_is_dropped_and_the_real_one_kept(self):
        node = _build_filter_tree({"and": [None, 'status == "active"']})
        assert node is not None
        assert node.op == "and"
        assert node.children is not None
        assert len(node.children) == 1
        assert node.children[0].field == "note.status"

    def test_every_child_being_none_yields_no_node(self):
        """An all-None child list collapses to None."""
        assert _build_filter_tree({"and": [None, None]}) is None

    def test_children_are_real_nodes_not_nones(self):
        """None children are not appended to the children list."""
        node = _build_filter_tree({"or": [None, 'a == "1"', None, 'b == "2"']})
        assert node is not None
        assert node.children is not None
        assert all(c is not None for c in node.children)
        assert len(node.children) == 2


class TestNonLogicalKeyScalarBranch:
    """A scalar value of a non-logical key skips None children."""

    def test_a_scalar_predicate_under_a_plain_key_returns_the_leaf(self):
        """The real child is kept and the None child is skipped."""
        node = _build_filter_tree({"x": 'a == "1"'})
        assert node is not None
        assert node.field == "note.a"
        assert node.op == "eq"

    def test_a_none_scalar_alongside_a_real_one_keeps_the_real_one(self):
        node = _build_filter_tree({"x": None, "y": 'b == "2"'})
        assert node is not None
        assert node.field == "note.b"

    def test_a_lone_none_scalar_yields_no_node(self):
        assert _build_filter_tree({"x": None}) is None

    def test_a_scalar_value_discards_its_key_but_a_list_value_keeps_it(self):
        """Logical and scalar arms treat children asymmetrically."""
        scalar = _build_filter_tree({"x": 'a == "1"'})
        listed = _build_filter_tree({"x": ['a == "1"']})
        assert scalar is not None
        assert listed is not None
        assert scalar.op == "eq"
        assert listed.op == "x"


class TestViewSkipContinues:
    """The views loop continues past a bad view."""

    def test_a_valid_view_after_an_invalid_one_still_parses(self):
        base = parse_base_yaml({"views": ["not-a-dict", {"name": "V", "type": "table"}]}, "", 1)
        assert [v.name for v in base.views] == ["V"]

    def test_several_invalid_views_do_not_stop_the_scan(self):
        base = parse_base_yaml(
            {
                "views": [
                    "bad",
                    None,
                    {"name": "A", "type": "table"},
                    42,
                    {"name": "B", "type": "cards"},
                ]
            },
            "",
            1,
        )
        assert [v.name for v in base.views] == ["A", "B"]


class TestColumnSizesGuard:
    """col_sizes falls back to an empty dict when not a dict."""

    def test_a_dict_of_column_sizes_survives(self):
        base = parse_base_yaml({"views": [{"name": "V", "columnSizes": {"a": 10}}]}, "", 1)
        assert base.views[0].column_sizes == {"a": 10}

    @pytest.mark.parametrize("bad", ["nope", 42, ["a", "b"], None])
    def test_a_non_dict_becomes_an_empty_dict(self, bad):
        base = parse_base_yaml({"views": [{"name": "V", "columnSizes": bad}]}, "", 1)
        assert base.views[0].column_sizes == {}

    def test_the_snake_case_spelling_is_accepted_too(self):
        base = parse_base_yaml({"views": [{"name": "V", "column_sizes": {"b": 5}}]}, "", 1)
        assert base.views[0].column_sizes == {"b": 5}


class TestUnreadableFile:
    """A read error of either type yields line 0."""

    def test_a_missing_file_is_reported_not_raised(self, tmp_path):
        result = parse_file(tmp_path / "does-not-exist.base")
        assert result.bases == []
        assert len(result.errors) == 1
        assert "Could not read file" in result.errors[0]["message"]

    def test_undecodable_bytes_are_reported_not_raised(self, tmp_path):
        """A non-UTF-8 file reports a decode error."""
        target = tmp_path / "binary.base"
        target.write_bytes(b"\xff\xfe\x00\x80 not utf-8")
        result = parse_file(target)
        assert result.bases == []
        assert "Could not read file" in result.errors[0]["message"]

    def test_a_read_failure_stamps_line_number_zero(self, tmp_path):
        """Line 0 is reported when the file cannot be read."""
        result = parse_file(tmp_path / "missing.base")
        assert result.errors[0]["line_number"] == 0


class TestDotBaseArm:
    """A .base file reports its line numbers and suffix."""

    def test_a_base_file_parses_at_line_one(self, tmp_path):
        target = tmp_path / "v.base"
        target.write_text("filters: null\nviews: []\n", encoding="utf-8")
        result = parse_file(target)
        assert len(result.bases) == 1
        assert result.bases[0].line_number == 1

    def test_a_non_mapping_base_file_errors_at_line_one(self, tmp_path):
        target = tmp_path / "v.base"
        target.write_text("- just\n- a list\n", encoding="utf-8")
        result = parse_file(target)
        assert result.bases == []
        assert result.errors[0]["line_number"] == 1
        assert "must be a mapping" in result.errors[0]["message"]

    def test_malformed_yaml_in_a_base_file_errors_at_line_one(self, tmp_path):
        target = tmp_path / "v.base"
        target.write_text("key: [unclosed\n", encoding="utf-8")
        result = parse_file(target)
        assert result.bases == []
        assert result.errors[0]["line_number"] == 1

    def test_the_suffix_test_is_equality_not_ordering(self, tmp_path):
        """Only a .base suffix is accepted."""
        target = tmp_path / "v.b"
        target.write_text("filters: null\nviews: []\n", encoding="utf-8")
        result = parse_file(target)
        assert result.bases == []
        assert result.errors == []


class TestFencedBlockArmContinues:
    """The block loop continues past a bad block."""

    def test_a_good_block_after_malformed_yaml_still_parses(self, tmp_path):
        target = tmp_path / "notes.md"
        target.write_text(
            "```base\nkey: [unclosed\n```\n\n```base\nfilters: null\n```\n",
            encoding="utf-8",
        )
        result = parse_file(target)
        assert len(result.bases) == 1
        assert len(result.errors) == 1

    def test_a_good_block_after_a_non_mapping_block_still_parses(self, tmp_path):
        target = tmp_path / "notes.md"
        target.write_text(
            "```base\n- a\n- b\n```\n\n```base\nfilters: null\n```\n",
            encoding="utf-8",
        )
        result = parse_file(target)
        assert len(result.bases) == 1
        assert "must be a mapping" in result.errors[0]["message"]

    def test_each_block_error_carries_its_own_line_number(self, tmp_path):
        """The block arm stamps the block's own line number."""
        target = tmp_path / "notes.md"
        target.write_text(
            "intro\n\n```base\n- a\n```\n\nmore\n\n```base\n- b\n```\n",
            encoding="utf-8",
        )
        result = parse_file(target)
        assert len(result.errors) == 2
        lines = [e["line_number"] for e in result.errors]
        assert lines[0] != lines[1]
        assert lines[0] > 1
