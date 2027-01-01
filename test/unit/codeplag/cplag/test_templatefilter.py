"""Tests for the C/C++ template parts matching module."""

from collections.abc import Generator
from pathlib import Path
from typing import Final

import pytest
from clang.cindex import Cursor, CursorKind
from typing_extensions import Self

from codeplag.cplag.templatefilter import (
    CTemplateMatcher,
    _is_identifier_wrapper,
    build_c_template_matcher,
)
from codeplag.cplag.tree import get_features
from codeplag.cplag.utils import get_cursor_from_file
from codeplag.templatefilter import TemplateError

C_TEMPLATE_CODE: Final[str] = """\
int gcd(int a, int b) {
    while (a != b) {
        if (a > b) {
            a = a - b;
        } else {
            b = b - a;
        }
    }
    return a;
}
"""


def _c_matcher(code: str, tmp_path: Path, name: str = "template.cpp") -> CTemplateMatcher:
    template_path = tmp_path / name
    template_path.write_text(code, encoding="utf-8")
    cursor = get_cursor_from_file(template_path)
    assert cursor is not None
    return CTemplateMatcher(cursor, template_path.name)


def _iter_cursors(cursor: Cursor) -> Generator[Cursor, None, None]:
    yield cursor
    for child in cursor.get_children():
        yield from _iter_cursors(child)


def _find_cursor(root: Cursor, kind: CursorKind) -> Cursor:
    for cursor in _iter_cursors(root):
        if cursor.kind == kind:
            return cursor
    raise AssertionError(f"Cursor kind '{kind}' not found.")


def _find_c_function(root: Cursor, name: str) -> Cursor:
    for cursor in _iter_cursors(root):
        if (
            cursor.kind
            in (CursorKind.FUNCTION_DECL, CursorKind.CXX_METHOD, CursorKind.CONSTRUCTOR)
            and cursor.spelling == name
        ):
            return cursor
    raise AssertionError(f"Function '{name}' not found.")


class TestCTemplateMatcher:
    @pytest.fixture()
    def template_matcher(self: Self, tmp_path: Path) -> CTemplateMatcher:
        template_path = tmp_path / "template.cpp"
        template_path.write_text(C_TEMPLATE_CODE, encoding="utf-8")
        cursor = get_cursor_from_file(template_path)
        assert cursor is not None
        return CTemplateMatcher(cursor, template_path.name)

    def _student_cursor(self: Self, tmp_path: Path, code: str) -> Cursor:
        student_path = tmp_path / "student.cpp"
        student_path.write_text(code, encoding="utf-8")
        cursor = get_cursor_from_file(student_path)
        assert cursor is not None
        return cursor

    def test_exact_copy(self: Self, template_matcher: CTemplateMatcher, tmp_path: Path) -> None:
        student = self._student_cursor(tmp_path, C_TEMPLATE_CODE)

        assert template_matcher.is_template_node(_find_c_function(student, "gcd"))

    def test_identifiers_renaming(
        self: Self, template_matcher: CTemplateMatcher, tmp_path: Path
    ) -> None:
        student = self._student_cursor(
            tmp_path,
            """
int gcd_two(int x, int y) {
    while (x != y) {
        if (x > y) {
            x = x - y;
        } else {
            y = y - x;
        }
    }
    return x;
}
""",
        )

        assert template_matcher.is_template_node(_find_c_function(student, "gcd_two"))

    def test_function_renaming(
        self: Self, template_matcher: CTemplateMatcher, tmp_path: Path
    ) -> None:
        student = self._student_cursor(
            tmp_path,
            C_TEMPLATE_CODE.replace("int gcd(", "int nod("),
        )

        assert template_matcher.is_template_node(_find_c_function(student, "nod"))

    def test_partial_usage_is_not_matched(
        self: Self, template_matcher: CTemplateMatcher, tmp_path: Path
    ) -> None:
        student = self._student_cursor(
            tmp_path,
            """\
int foo(int a, int b) {
    int t = a + b;
    while (a != b) {
        if (a > b) {
            a = a - b;
        } else {
            b = b - a;
        }
    }
    return t;
}
""",
        )

        # Only whole functions are matched: a function that merely reuses a
        # piece of a template function is not a template part, and the reused
        # piece itself is not matched either
        assert not template_matcher.is_template_node(_find_c_function(student, "foo"))
        assert not template_matcher.is_template_node(_find_cursor(student, CursorKind.WHILE_STMT))

    def test_leaf_cursors_are_not_matched(
        self: Self, template_matcher: CTemplateMatcher, tmp_path: Path
    ) -> None:
        student = self._student_cursor(tmp_path, C_TEMPLATE_CODE)
        decl_ref = _find_cursor(student, CursorKind.DECL_REF_EXPR)

        # Every variable reference must not match any identifier in the template
        assert not template_matcher.is_template_node(decl_ref)

    def test_non_cursor_object(self: Self, template_matcher: CTemplateMatcher) -> None:
        assert not template_matcher.is_template_node(42)

    def test_is_identifier_wrapper(self: Self, tmp_path: Path) -> None:
        # libclang wraps implicit conversions in UNEXPOSED_EXPR cursors:
        # wrappers over identifier references are normalized to the placeholder,
        # while wrappers over literals or parenthesized expressions are not
        student_path = tmp_path / "student.cpp"
        student_path.write_text(
            "int foo(int a) {\n"
            "    double d = a;\n"
            "    double e = 1;\n"
            "    return (int)(d + e);\n"
            "}\n",
            encoding="utf-8",
        )
        cursor = get_cursor_from_file(student_path)
        assert cursor is not None

        wrappers = [
            node for node in _iter_cursors(cursor) if node.kind == CursorKind.UNEXPOSED_EXPR
        ]
        assert wrappers
        assert any(_is_identifier_wrapper(node) for node in wrappers)
        assert any(not _is_identifier_wrapper(node) for node in wrappers)

    def test_cpp_method(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.cpp"
        template_path.write_text(
            """
class Calculator {
public:
    int add(int a, int b) {
        return a + b;
    }
};
""",
            encoding="utf-8",
        )
        cursor = get_cursor_from_file(template_path)
        assert cursor is not None
        matcher = CTemplateMatcher(cursor, template_path.name)
        assert matcher.function_count == 1

        student_path = tmp_path / "student.cpp"
        student_path.write_text(
            """
class Math {
public:
    int sum(int x, int y) {
        return x + y;
    }
};
""",
            encoding="utf-8",
        )
        student_cursor = get_cursor_from_file(student_path)
        assert student_cursor is not None

        assert matcher.is_template_node(_find_c_function(student_cursor, "sum"))


class TestBuildCTemplateMatcher:
    def test_build_from_file(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.cpp"
        template_path.write_text(C_TEMPLATE_CODE, encoding="utf-8")

        matcher = build_c_template_matcher(template_path)

        assert isinstance(matcher, CTemplateMatcher)
        assert matcher.function_count == 1
        # The file-based builder produces the same matcher as the cursor-based one
        assert matcher.sha256 == _c_matcher(C_TEMPLATE_CODE, tmp_path).sha256

    def test_build_from_file_unparsable(self: Self, tmp_path: Path) -> None:
        missing_path = tmp_path / "missing.cpp"

        with pytest.raises(TemplateError, match="can't be parsed"):
            build_c_template_matcher(missing_path)


class TestFeaturesIntegration:
    def test_c_features_with_template(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.cpp"
        template_path.write_text(C_TEMPLATE_CODE, encoding="utf-8")
        template_cursor = get_cursor_from_file(template_path)
        assert template_cursor is not None
        matcher = CTemplateMatcher(template_cursor, template_path.name)

        student_code = (
            C_TEMPLATE_CODE
            + """
int solve(int n) {
    return n * 2;
}
"""
        )
        student_path = tmp_path / "student.cpp"
        student_path.write_text(student_code, encoding="utf-8")
        student_cursor = get_cursor_from_file(student_path)
        assert student_cursor is not None

        features = get_features(student_cursor, student_path, matcher)
        plain_features = get_features(student_cursor, student_path)

        assert features.template_sha256 == matcher.sha256
        assert features.template_head_nodes == ["gcd"]
        assert features.head_nodes == ["solve"]
        assert features.count_of_nodes < plain_features.count_of_nodes
        assert features.sha256 != plain_features.sha256


class TestTemplateHashStability:
    """The template hash must depend only on the matching results.

    Cosmetic edits of the template file that don't change the normalized
    function signatures must keep the hash (and the features cache) valid,
    while any change of the matching behavior must change the hash.
    """

    def test_c_cosmetic_changes_keep_hash(self: Self, tmp_path: Path) -> None:
        base = _c_matcher(C_TEMPLATE_CODE, tmp_path)
        # Comments and whitespace don't occur in the cursor tree
        commented = _c_matcher("// leading comment\n" + C_TEMPLATE_CODE + "\n\n// end\n", tmp_path)
        # Function and parameter names are normalized to the placeholder
        renamed = _c_matcher(C_TEMPLATE_CODE.replace("int gcd(", "int nod("), tmp_path)
        # Extra whitespace inside the body doesn't change the structure
        spaced = _c_matcher(
            C_TEMPLATE_CODE.replace("while (a != b) {", "while (a != b)   {"), tmp_path
        )

        assert base.sha256 == commented.sha256
        assert base.sha256 == renamed.sha256
        assert base.sha256 == spaced.sha256

    def test_c_semantic_changes_change_hash(self: Self, tmp_path: Path) -> None:
        base = _c_matcher(C_TEMPLATE_CODE, tmp_path)
        # NOTE: libclang returns an empty spelling for BINARY_OPERATOR cursors,
        # so operator changes (e.g. '-' to '+') are currently invisible to the
        # matcher; only structure and literals changes affect the hash.
        changed_structure = _c_matcher(
            C_TEMPLATE_CODE.replace("return a;", "return a + 0;"), tmp_path
        )
        extra_function = _c_matcher(
            C_TEMPLATE_CODE + "\nint extra(void) {\n    return 0;\n}\n", tmp_path
        )

        assert base.sha256 != changed_structure.sha256
        assert base.sha256 != extra_function.sha256
