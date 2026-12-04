# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Behavioural coverage for bases_exec property and function dispatch arms."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vault_mcp.bases_exec import execute_base
from vault_mcp.bases_model import (
    Base,
    GroupByConfig,
    SortDirective,
    Summary,
    ViewConfig,
)
from vault_mcp.index import VaultIndex


@pytest.fixture
def idx(tmp_path):
    """A vault whose name / folder / path / frontmatter orders all differ."""
    (tmp_path / "Sub").mkdir()
    (tmp_path / "Other").mkdir()
    (tmp_path / "Zeta.md").write_text(
        "---\nzzz: b\naaa: 2\nnum: 10\n---\n# Zeta\n", encoding="utf-8"
    )
    (tmp_path / "Sub" / "Beta.md").write_text(
        "---\nzzz: c\naaa: 1\nnum: 2\n---\n# Beta\n", encoding="utf-8"
    )
    (tmp_path / "Other" / "Gamma.md").write_text(
        "---\nzzz: a\naaa: 3\nnum: 6\n---\n# Gamma\n", encoding="utf-8"
    )
    index = VaultIndex(tmp_path, ttl_seconds=9999)
    index.reindex()
    return index


def _base(views: list[ViewConfig]) -> Base:
    return Base(filters=None, formulas={}, views=views, raw_yaml="", line_number=1)


def _labels(index, prop: str, direction: str = "ASC") -> list[str]:
    view = ViewConfig(
        name="G",
        type="table",
        group_by=GroupByConfig(property=prop, direction=direction),
    )
    res = execute_base(_base([view]), index, view_name="G")
    return [g.label for g in res.groups]


def _order(index, prop: str, direction: str = "ASC") -> list[str]:
    view = ViewConfig(
        name="S",
        type="table",
        sort=[SortDirective(property=prop, direction=direction)],
    )
    res = execute_base(_base([view]), index, view_name="S")
    return [Path(n["path"]).stem for n in res.notes]


GROUPING = {
    "file.name": ["Beta", "Gamma", "Zeta"],
    "file.folder": [".", "Other", "Sub"],
    "file.path": ["Other/Gamma.md", "Sub/Beta.md", "Zeta.md"],
    "file.ext": ["md"],
    "file.zzz": ["a", "b", "c"],
}

SORTING = {
    "file.name": ["Beta", "Gamma", "Zeta"],
    "file.folder": ["Zeta", "Gamma", "Beta"],
    "file.path": ["Gamma", "Beta", "Zeta"],
    "file.zzz": ["Gamma", "Zeta", "Beta"],
    "file.aaa": ["Beta", "Zeta", "Gamma"],
}


class TestGroupingDispatch:
    """_partition_results' file.* chain — every arm, by its own value."""

    @pytest.mark.parametrize(("prop", "expected"), sorted(GROUPING.items()))
    def test_each_arm_produces_its_own_labels(self, idx, prop, expected):
        assert _labels(idx, prop) == expected

    def test_no_two_arms_produce_the_same_labels(self, idx):
        """No two property arms produce the same labels."""
        seen = {prop: tuple(_labels(idx, prop)) for prop in GROUPING}
        assert len(set(seen.values())) == len(seen)

    def test_a_file_property_below_file_ext_still_reads_frontmatter(self, idx):
        """A file property below file.ext still reads frontmatter."""
        assert _labels(idx, "file.aaa") == ["1", "2", "3"]
        assert _labels(idx, "file.aaa") != _labels(idx, "file.ext")
        assert _labels(idx, "file.aaa") != _labels(idx, "file.path")

    def test_an_unknown_file_property_reads_frontmatter_minus_the_prefix(self, idx):
        """An unknown file property reads frontmatter with the file. prefix removed."""
        assert _labels(idx, "file.zzz") == ["a", "b", "c"]
        assert _labels(idx, "file.zzz") != ["(None)"]


class TestSortingDispatch:
    """sort_key dispatches file.* properties through its own chain."""

    @pytest.mark.parametrize(("prop", "expected"), sorted(SORTING.items()))
    def test_each_arm_produces_its_own_order(self, idx, prop, expected):
        assert _order(idx, prop) == expected

    def test_no_two_arms_produce_the_same_order(self, idx):
        seen = {prop: tuple(_order(idx, prop)) for prop in SORTING}
        assert len(set(seen.values())) == len(seen)

    def test_sorting_has_no_file_ext_arm_but_grouping_does(self, idx):
        """Sorting has no file.ext arm while grouping does."""
        assert _labels(idx, "file.ext") == ["md"]
        assert _order(idx, "file.ext") == _order(idx, "file.nonexistent")

    def test_a_frontmatter_key_below_file_path_is_not_the_path_arm(self, idx):
        """A frontmatter key sorting below file.path is not the path arm."""
        assert _order(idx, "file.aaa") == ["Beta", "Zeta", "Gamma"]
        assert _order(idx, "file.aaa") != _order(idx, "file.path")

    def test_the_frontmatter_sort_actually_reorders(self, idx):
        """A frontmatter sort reorders the rows."""
        unsorted = _order(idx, "file.nonexistent")
        assert _order(idx, "file.zzz") != unsorted

    def test_descending_reverses_ascending(self, idx):
        assert _order(idx, "file.name", "DESC") == list(reversed(_order(idx, "file.name", "ASC")))


class TestDirectionIsExactlyDesc:
    """Only the literal "DESC" reverses sort direction."""

    def test_an_arbitrary_direction_does_not_reverse_the_sort(self, idx):
        assert _order(idx, "file.name", "ZZZ") == _order(idx, "file.name", "ASC")

    def test_an_arbitrary_direction_does_not_reverse_the_groups(self, idx):
        assert _labels(idx, "file.name", "ZZZ") == _labels(idx, "file.name", "ASC")

    def test_desc_still_reverses_the_groups(self, idx):
        assert _labels(idx, "file.name", "DESC") == list(reversed(_labels(idx, "file.name", "ASC")))


class TestSummaryFunctionDispatch:
    """Each of the six aggregates yields its own value over num = {10, 2, 6}."""

    def _summary(self, index, function: str, prop: str = "num"):
        view = ViewConfig(
            name="V",
            type="table",
            summaries=[Summary(name="agg", function=function, property=prop)],
        )
        return execute_base(_base([view]), index, view_name="V").summaries["agg"]

    @pytest.mark.parametrize(
        ("function", "expected"),
        [
            ("count", 3),
            ("sum", 18),
            ("average", 6),
            ("min", 2),
            ("max", 10),
            ("range", 8),
        ],
    )
    def test_each_aggregate_returns_its_own_value(self, idx, function, expected):
        assert self._summary(idx, function) == expected

    def test_no_two_aggregates_agree(self, idx):
        got = {f: self._summary(idx, f) for f in ("count", "sum", "average", "min", "max", "range")}
        assert len(set(got.values())) == len(got)

    def test_sum_over_nothing_is_zero_and_the_rest_are_none(self, idx):
        """A sum over no values is zero and the other aggregates are None."""
        assert self._summary(idx, "sum", prop="absent") == 0
        assert self._summary(idx, "max", prop="absent") is None
        assert self._summary(idx, "average", prop="absent") is None


class TestUnsupportedViewTypes:
    """Unsupported view types take their early-return paths."""

    def test_a_map_view_returns_nothing_with_a_warning(self, idx):
        view = ViewConfig(name="M", type="map")
        res = execute_base(_base([view]), idx, view_name="M")
        assert res.total == 0
        assert res.notes == []
        assert "map" in res.warnings[0]["reason"]

    def test_an_unsupported_view_type_returns_nothing_with_a_warning(self, idx):
        view = ViewConfig(name="B", type="board")
        res = execute_base(_base([view]), idx, view_name="B")
        assert res.total == 0
        assert "not supported" in res.warnings[0]["reason"]

    def test_every_refusal_reports_a_zero_total(self, idx):
        """All three arms agree, so no single literal can drift unnoticed."""
        for name, vtype in (("M", "map"), ("B", "board")):
            res = execute_base(_base([ViewConfig(name=name, type=vtype)]), idx, view_name=name)
            assert res.total == len(res.notes) == 0
        miss = execute_base(_base([ViewConfig(name="A", type="table")]), idx, view_name="nope")
        assert miss.total == len(miss.notes) == 0


class TestUnrecognisedSummaryFunction:
    """An unknown summary function produces no result."""

    def _summaries(self, index, function: str, prop: str = "num"):
        view = ViewConfig(
            name="V",
            type="table",
            summaries=[Summary(name="agg", function=function, property=prop)],
        )
        return execute_base(_base([view]), index, view_name="V").summaries

    @pytest.mark.parametrize("function", ["zzz", "aaa", "median", "stdev"])
    def test_an_unknown_function_yields_no_summary_key(self, idx, function):
        assert self._summaries(idx, function) == {}

    def test_a_name_above_sum_does_not_fall_into_the_sum_arm(self, idx):
        """ "zzz" >= "sum", so a `>=` mutant hands back 18 instead of nothing."""
        assert "agg" not in self._summaries(idx, "zzz")

    def test_a_name_below_average_does_not_fall_into_the_average_arm(self, idx):
        """ "aaa" <= "average" and <= "max", covering the `<=` mutants."""
        assert "agg" not in self._summaries(idx, "aaa")

    def test_an_unknown_function_over_an_absent_property_is_none_not_zero(self, idx):
        """An unknown function over an absent property is None, not zero."""
        assert self._summaries(idx, "zzz", prop="absent") == {"agg": None}
        assert self._summaries(idx, "sum", prop="absent") == {"agg": 0}


class TestViewSelection:
    """The selection loop's `break`, and the miss path's total."""

    def test_the_first_matching_view_wins(self, idx):
        """The first matching view wins."""
        views = [
            ViewConfig(name="Dup", type="table"),
            ViewConfig(name="Dup", type="cards"),
        ]
        res = execute_base(_base(views), idx, view_name="Dup")
        assert res.view_properties["type"] == "table"

    def test_an_unknown_view_returns_zero_total(self, idx):
        res = execute_base(_base([ViewConfig(name="A", type="table")]), idx, view_name="nope")
        assert res.total == 0
        assert res.notes == []

    def test_the_zero_total_matches_the_empty_note_list(self, idx):
        res = execute_base(_base([ViewConfig(name="A", type="table")]), idx, view_name="nope")
        assert res.total == len(res.notes)
