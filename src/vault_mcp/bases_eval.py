# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""The Bases evaluator — the restricted formula engine and filters."""

from __future__ import annotations

import ast
import logging
import re
from pathlib import Path
from typing import Any

import regex

from vault_mcp.bases_model import (
    _LINKS_FILTER_RE,
    _NOTE_KEY_RE,
    FilterNode,
    Formula,
)

log = logging.getLogger(__name__)


class FormulaError(Exception):
    """Base class for formula evaluation errors."""


class FormulaTimeoutError(FormulaError):
    """Regex evaluation timed out."""


class FormulaDepthError(FormulaError):
    """Maximum nesting depth exceeded."""


class FormulaEvaluator:
    """Restricted AST-based evaluator for Tier 2 expressions."""

    def __init__(
        self,
        context: dict[str, Any],
        max_depth: int = 10,
        regex_timeout: float = 0.1,
    ):
        """Build an evaluator over the given context with depth and regex-timeout limits."""
        self.context = context
        self.max_depth = max_depth
        self.regex_timeout = regex_timeout
        self._current_depth = 0

    def evaluate(self, expression: str) -> Any:
        """Evaluate a Tier-2 formula expression against the bound context."""
        pattern = r'("[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\')|(/[^/\\\n]*(?:\\.[^/\\\n]*)*\/)|\b(if)\s*\(|(\b\w+)\s*=>'

        def replacer(m: re.Match[str]) -> str:
            if m.group(2):
                return f'"{m.group(2)}"'
            if m.group(3):
                return "_if_("
            if m.group(4):
                return f"lambda {m.group(4)}:"
            return m.group()

        try:
            cleaned = re.sub(pattern, replacer, expression)
            tree = ast.parse(cleaned, mode="eval")
            return self._visit(tree.body)
        except Exception as e:
            if isinstance(e, FormulaError):
                raise
            raise FormulaError(f"Evaluation failed: {e}") from e

    def _visit(self, node: ast.AST) -> Any:
        try:
            if isinstance(node, ast.Constant):
                return node.value

            if isinstance(node, ast.Name):
                return self.context.get(node.id)

            if isinstance(node, ast.Lambda):
                return node

            if isinstance(node, ast.Attribute):
                if isinstance(node.value, ast.Name) and node.value.id == "file":
                    return self.context.get(f"file.{node.attr}")
                value = self._visit(node.value)
                if value is None:
                    return None
                if isinstance(value, dict):
                    return value.get(node.attr)
                return getattr(value, node.attr, None)

            if isinstance(node, ast.Subscript):
                value = self._visit(node.value)
                if value is None:
                    return None
                if isinstance(node.slice, ast.Constant):
                    key = node.slice.value
                    if isinstance(value, dict):
                        return value.get(key)
                return None

            if isinstance(node, ast.Call):
                func_name = self._get_func_name(node.func)

                if func_name == "_if_":
                    self._current_depth += 1
                    if self._current_depth > self.max_depth:
                        raise FormulaDepthError(f"Max nesting depth of {self.max_depth} exceeded")
                    try:
                        if len(node.args) != 3:
                            raise FormulaError("if() requires 3 arguments")
                        condition = self._visit(node.args[0])
                        if condition:
                            return self._visit(node.args[1])
                        return self._visit(node.args[2])
                    finally:
                        self._current_depth -= 1

                args = [self._visit(arg) for arg in node.args]

                if func_name == "html":
                    return args[0] if args else ""

                if isinstance(node.func, ast.Attribute):
                    target = self._visit(node.func.value)
                    method = node.func.attr

                    if target is None:
                        return None

                    if method == "map" and isinstance(target, list):
                        lambda_node = self._visit(node.args[0])
                        if not isinstance(lambda_node, ast.Lambda):
                            raise FormulaError("map() requires an arrow function")
                        return [self._eval_lambda(lambda_node, item) for item in target]

                    if method == "join" and isinstance(target, list):
                        sep = args[0] if args else ", "
                        return str(sep).join(str(i) for i in target)

                    if method == "replace":
                        if len(args) < 2:
                            raise FormulaError("replace() requires 2 arguments")
                        return self._safe_replace(target, args[0], args[1])

                    if method == "toString":
                        return str(target)

                raise FormulaError(f"Unsupported function or method: {func_name}")

            if isinstance(node, ast.BinOp):
                left = self._visit(node.left)
                right = self._visit(node.right)
                if isinstance(node.op, ast.Add):
                    if isinstance(left, (str, list)) or isinstance(right, (str, list)):
                        if isinstance(left, list) and isinstance(right, list):
                            return left + right
                        return str(left if left is not None else "") + str(
                            right if right is not None else ""
                        )
                    return (left or 0) + (right or 0)

            if isinstance(node, ast.Compare):
                try:
                    (op,) = node.ops
                    (comparator,) = node.comparators
                except ValueError:
                    raise FormulaError("Chained comparisons are not supported") from None
                left = self._visit(node.left)
                right = self._visit(comparator)
                if isinstance(op, ast.Eq):
                    return left == right
                if isinstance(op, ast.NotEq):
                    return left != right

            raise FormulaError(f"Unsupported expression construct: {type(node).__name__}")
        except FormulaError:
            raise
        except Exception as e:
            raise FormulaError(f"Visitor error: {e}") from e

    def _get_func_name(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None

    def _safe_replace(self, target: object, pattern: object, replacement: object) -> str:
        target_str = str(target if target is not None else "")
        pattern_str = str(pattern)
        is_regex = pattern_str.startswith("/") and pattern_str.endswith("/")

        if is_regex:
            regex_str = pattern_str[1:-1]
            try:
                return regex.sub(
                    regex_str,
                    str(replacement),
                    target_str,
                    timeout=self.regex_timeout,
                )
            except TimeoutError:
                raise FormulaTimeoutError(
                    f"Regex evaluation timed out after {self.regex_timeout}s"
                ) from None
            except Exception as e:
                raise FormulaError(f"Regex error: {e}") from e
        else:
            return target_str.replace(pattern_str, str(replacement))

    def _eval_lambda(self, node: ast.Lambda, item: Any) -> Any:
        if not node.args.args:
            raise FormulaError("Lambda requires at least one argument")
        var_name = node.args.args[0].arg
        sub_context = self.context.copy()
        sub_context[var_name] = item
        evaluator = FormulaEvaluator(sub_context, self.max_depth, self.regex_timeout)
        evaluator._current_depth = self._current_depth
        return evaluator._visit(node.body)


def evaluate_filter(
    node: FilterNode,
    path: Path,
    frontmatter: dict[str, Any],
    rel_path: str,
    outbound_links: set[str],
) -> bool:
    """Return True if the filter node matches the given note."""
    if node.op == "and":
        return all(
            evaluate_filter(c, path, frontmatter, rel_path, outbound_links)
            for c in (node.children or [])
        )
    if node.op == "or":
        return any(
            evaluate_filter(c, path, frontmatter, rel_path, outbound_links)
            for c in (node.children or [])
        )
    if node.op == "not":
        return not any(
            evaluate_filter(c, path, frontmatter, rel_path, outbound_links)
            for c in (node.children or [])
        )

    if node.op == "hasLink":
        return node.value in outbound_links if node.value else False

    field = node.field or ""
    value = node.value or ""

    if field == "file.folder":
        folder = str(Path(rel_path).parent).replace("\\", "/")
        if folder == ".":
            folder = ""
        actual = folder
    elif field == "file.name":
        actual = path.stem
    elif field == "file.ext":
        actual = path.suffix.lstrip(".")
    elif field == "file.path":
        actual = rel_path
    elif field.startswith("note."):
        key = field[5:]
        fm_val = frontmatter.get(key)
        actual = str(fm_val) if fm_val is not None else ""
    else:
        actual = str(frontmatter.get(field, ""))

    if node.op == "eq":
        return actual == value
    if node.op == "neq":
        return actual != value
    return False


FormulaResult = tuple[Any, str | None]


def evaluate_formula(
    formula: Formula,
    path: Path,
    frontmatter: dict[str, Any],
    rel_path: str,
    outbound_links: set[str],
    inbound_links: set[str],
) -> FormulaResult:
    """Evaluate a formula for one note, returning a (value, error) tuple."""
    expr = formula.expression

    if formula.tier == 2:
        folder = str(Path(rel_path).parent).replace("\\", "/")
        if folder == ".":
            folder = ""
        context = frontmatter.copy()
        context.update(
            {
                "file.name": path.stem,
                "file.folder": folder,
                "file.path": rel_path,
                "file.ext": path.suffix.lstrip("."),
                "file.links": list(outbound_links),
                "file.backlinks": list(inbound_links),
            }
        )
        evaluator = FormulaEvaluator(context)
        try:
            return (evaluator.evaluate(expr), None)
        except FormulaTimeoutError as e:
            return (None, str(e))
        except FormulaDepthError as e:
            return (None, str(e))
        except FormulaError as e:
            return (None, f"Evaluation error: {e}")

    m = _NOTE_KEY_RE.match(expr)
    if m:
        key = m.group(1)
        val = frontmatter.get(key)
        return (val, None)

    if expr == "file.mtime":
        try:
            mtime = path.stat().st_mtime
            from datetime import UTC, datetime

            return (datetime.fromtimestamp(mtime, tz=UTC).isoformat(), None)
        except OSError:
            return (None, None)

    if expr == "file.name":
        return (path.stem, None)
    if expr == "file.folder":
        folder = str(Path(rel_path).parent).replace("\\", "/")
        return ("" if folder == "." else folder, None)
    if expr == "file.path":
        return (rel_path, None)
    if expr == "file.ext":
        return (path.suffix.lstrip("."), None)

    m = _LINKS_FILTER_RE.match(expr)
    if m:
        direction = m.group(1)
        link_set = {"links": outbound_links, "backlinks": inbound_links}[direction]
        return (len(link_set), None)

    if re.match(r"^[a-zA-Z_]\w*$", expr):
        val = frontmatter.get(expr)
        return (val, None)

    return (None, f"Unsupported expression: {expr}")
