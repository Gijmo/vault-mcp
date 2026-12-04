# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for bases_io — serialization, writing, and validation."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_io import (
    _base_dict_to_yaml,
    _serialize_base,
    validate_base,
    write_base_to_file,
)
from vault_mcp.bases_model import Base, Summary, ViewConfig


def _base(views=None, summaries=None) -> Base:
    return Base(
        filters=None,
        formulas={},
        views=views or [],
        summaries=summaries or [],
        raw_yaml="",
        line_number=1,
    )


class TestYamlDumpOptions:
    """Each dump keyword changes the emitted YAML text."""

    def test_nested_structures_use_block_style_not_inline_braces(self):
        """default_flow_style=False emits block style, not flow style."""
        out = _base_dict_to_yaml({"outer": {"a": 1, "b": 2}})
        assert "{" not in out
        assert "\n" in out.strip()

    def test_key_order_is_preserved_not_alphabetised(self):
        """sort_keys=False keeps a base's keys in written order."""
        out = _base_dict_to_yaml({"zebra": 1, "apple": 2, "mango": 3})
        assert out.index("zebra") < out.index("apple") < out.index("mango")

    def test_non_ascii_is_written_literally_not_escaped(self):
        """allow_unicode=True emits non-ASCII characters verbatim."""
        out = _base_dict_to_yaml({"title": "em—dash and ünicode"})
        assert "em—dash" in out
        assert "\\u" not in out


class TestViewPropPromotion:
    """The doubled predicate: promoted keys and the negated leftovers."""

    def _view_dict(self, view: ViewConfig) -> dict[str, Any]:
        return _serialize_base(_base([view]))["views"][0]

    def test_a_cards_view_promotes_its_own_props(self):
        d = self._view_dict(ViewConfig(name="V", type="cards", extra={"cardSize": 200}))
        assert d["cardSize"] == 200
        assert "cardSize" not in d.get("extra", {})

    def test_a_map_view_promotes_its_own_props(self):
        d = self._view_dict(ViewConfig(name="V", type="map", extra={"latProperty": "lat"}))
        assert d["latProperty"] == "lat"

    @pytest.mark.parametrize("vtype", ["table", "board"])
    def test_a_type_outside_cards_and_map_promotes_nothing(self, vtype):
        """View-kind literals sort in the order the schema pins."""
        d = self._view_dict(
            ViewConfig(
                name="V",
                type=vtype,
                extra={"cardSize": 200, "latProperty": "lat"},
            )
        )
        assert "cardSize" not in d
        assert "latProperty" not in d
        assert d["extra"] == {"cardSize": 200, "latProperty": "lat"}

    def test_a_cards_view_does_not_promote_map_props(self):
        """The `and` binds each type to its own allowlist."""
        d = self._view_dict(ViewConfig(name="V", type="cards", extra={"latProperty": "lat"}))
        assert "latProperty" not in d
        assert d["extra"]["latProperty"] == "lat"

    def test_the_two_halves_partition_extra_exactly(self):
        extra = {"cardSize": 1, "latProperty": 2, "mystery": 3}
        d = self._view_dict(ViewConfig(name="V", type="cards", extra=extra))
        promoted = {k for k in extra if k in d}
        leftover = set(d.get("extra", {}))
        assert promoted | leftover == set(extra)
        assert promoted & leftover == set()


class TestSummarySerialization:
    """The formula rendering with and without a property."""

    def test_a_summary_with_a_property_renders_the_call_form(self):
        out = _serialize_base(_base(summaries=[Summary(name="agg", function="sum", property="n")]))
        assert out["summaries"]["agg"] == "sum(n)"

    def test_a_summary_without_a_property_renders_the_bare_function(self):
        """A bare count renders as the function alone, not with a property."""
        out = _serialize_base(
            _base(summaries=[Summary(name="agg", function="count", property=None)])
        )
        assert out["summaries"]["agg"] == "count"

    def test_a_view_summary_follows_the_same_rule(self):
        view = ViewConfig(
            name="V",
            type="table",
            summaries=[
                Summary(name="a", function="sum", property="n"),
                Summary(name="b", function="count", property=None),
            ],
        )
        got = _serialize_base(_base([view]))["views"][0]["summaries"]
        assert got == {"a": "sum(n)", "b": "count"}


class TestAppendSeparator:
    """Text ending in a blank line, or empty text, takes the separator check."""

    def test_appending_to_an_empty_file_adds_no_separator(self, tmp_path):
        target = tmp_path / "empty.md"
        target.write_text("", encoding="utf-8")
        write_base_to_file(target, {"filters": None})
        assert target.read_text(encoding="utf-8").startswith("```base")

    def test_appending_after_a_blank_line_adds_no_second_one(self, tmp_path):
        target = tmp_path / "p.md"
        target.write_text("text\n\n", encoding="utf-8")
        write_base_to_file(target, {"filters": None})
        assert "text\n\n```base" in target.read_text(encoding="utf-8")

    def test_appending_after_one_newline_adds_exactly_one_blank_line(self, tmp_path):
        """An empty file takes the newline branch, not the separator branch."""
        target = tmp_path / "p.md"
        target.write_text("text\n", encoding="utf-8")
        write_base_to_file(target, {"filters": None})
        assert "text\n\n```base" in target.read_text(encoding="utf-8")

    def test_appending_after_no_newline_adds_a_blank_line(self, tmp_path):
        target = tmp_path / "p.md"
        target.write_text("text", encoding="utf-8")
        write_base_to_file(target, {"filters": None})
        assert "text\n\n```base" in target.read_text(encoding="utf-8")

    def test_an_append_reports_base_index_zero(self, tmp_path):
        """A single block written to an empty file has index 0."""
        target = tmp_path / "p.md"
        target.write_text("text\n", encoding="utf-8")
        assert write_base_to_file(target, {"filters": None})["base_index"] == 0

    def test_the_reported_index_addresses_the_block_just_written(self, tmp_path):
        """The index returned by a write is usable for a later read."""
        target = tmp_path / "p.md"
        target.write_text("text\n", encoding="utf-8")
        idx = write_base_to_file(target, {"filters": None})["base_index"]
        again = write_base_to_file(target, {"filters": "x"}, base_index=idx)
        assert again["written"] is True
        assert target.read_text(encoding="utf-8").count("```base") == 1


class TestAmbiguousTarget:
    """A single block is implicit, more than one block is not."""

    def test_a_single_block_is_targeted_implicitly(self, tmp_path):
        target = tmp_path / "one.md"
        target.write_text("```base\na: 1\n```\n", encoding="utf-8")
        assert write_base_to_file(target, {"filters": None})["written"] is True

    def test_two_blocks_without_an_index_are_refused(self, tmp_path):
        """Block-count boundary at one block."""
        target = tmp_path / "two.md"
        target.write_text("```base\na: 1\n```\n\n```base\nb: 2\n```\n", encoding="utf-8")
        result = write_base_to_file(target, {"filters": None})
        assert result["written"] is False
        assert result["error"] == "ambiguous_target"
        assert result["count"] == 2


class TestValidationFormulaRefs:
    """Formula prefix slices strip exactly the length of 'formula.'."""

    def test_an_undefined_order_formula_is_named_exactly(self):
        """A formula name is sliced exactly at the formula prefix length."""
        r = validate_base(
            {
                "formulas": {},
                "views": [{"name": "V", "order": ["formula.missing"]}],
            }
        )
        assert r.valid is False
        assert "formula.missing" in r.errors[0]["message"]
        assert "'missing'" in r.errors[0]["message"]

    def test_a_defined_order_formula_is_accepted(self):
        r = validate_base(
            {
                "formulas": {"present": {"expression": "1", "tier": 1}},
                "views": [{"name": "V", "order": ["formula.present"]}],
            }
        )
        assert r.errors == []
        assert r.valid is True

    def test_an_undefined_sort_formula_warns_and_names_it(self):
        r = validate_base(
            {
                "formulas": {},
                "views": [{"name": "V", "sort": [{"property": "formula.nope"}]}],
            }
        )
        assert r.warnings
        assert "'nope'" in r.warnings[0]["message"]

    def test_a_non_formula_sort_property_is_not_checked(self):
        """The formula-prefix check requires a string property with the prefix."""
        r = validate_base(
            {
                "formulas": {},
                "views": [{"name": "V", "sort": [{"property": "status"}]}],
            }
        )
        assert r.warnings == []

    def test_a_later_view_is_still_checked_after_a_skipped_one(self):
        """Validator continues past invalid entries rather than stopping at the first."""
        r = validate_base(
            {
                "formulas": {},
                "views": [
                    "not-a-dict",
                    {"name": "V", "order": ["formula.missing"]},
                ],
            }
        )
        assert r.errors
        assert "missing" in r.errors[0]["message"]

    def test_a_later_sort_entry_survives_a_skipped_one(self):
        r = validate_base(
            {
                "formulas": {},
                "views": [
                    {
                        "name": "V",
                        "sort": ["not-a-dict", {"property": "formula.nope"}],
                    }
                ],
            }
        )
        assert r.warnings
        assert "nope" in r.warnings[0]["message"]


class TestYamlRoundTripFailure:
    """A YAML parse error yields a parse-failure result."""

    def test_an_unrepresentable_value_is_reported_not_raised(self):
        result = validate_base({"bad": object()})
        assert result.valid is False
        assert result.errors[0]["type"] == "invalid_yaml"
        assert "round-trip failed" in result.errors[0]["message"]

    def test_a_round_trip_failure_stops_before_the_view_checks(self):
        """Early return on a parse error suppresses undefined-formula reports."""
        result = validate_base(
            {
                "bad": object(),
                "formulas": {},
                "views": [{"name": "V", "order": ["formula.missing"]}],
            }
        )
        assert len(result.errors) == 1
        assert result.errors[0]["type"] == "invalid_yaml"


class TestSpecialCharLocations:
    """Each warning carries a location string."""

    def test_a_top_level_key_reports_a_bare_location(self):
        r = validate_base({"title": "has: a colon"})
        w = [x for x in r.warnings if x["type"] == "unquoted_special_char"]
        assert w
        assert w[0]["location"] == "title"

    def test_a_nested_key_reports_a_dotted_path(self):
        """Dotted path joins keys with a dot only when the parent path is non-empty."""
        r = validate_base({"outer": {"inner": "has: a colon"}})
        w = [x for x in r.warnings if x["type"] == "unquoted_special_char"]
        assert w
        assert w[0]["location"] == "outer.inner"

    def test_a_list_element_reports_its_index(self):
        r = validate_base({"items": ["fine", "has: a colon"]})
        w = [x for x in r.warnings if x["type"] == "unquoted_special_char"]
        assert w
        assert w[0]["location"] == "items[1]"
