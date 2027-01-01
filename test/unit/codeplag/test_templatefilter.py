"""Tests for the language-independent part of the template matching module."""

from pathlib import Path
from typing import Final

import pytest
from typing_extensions import Self

from codeplag.cplag.templatefilter import CTemplateMatcher
from codeplag.pyplag.templatefilter import PyTemplateMatcher
from codeplag.templatefilter import (
    TemplateError,
    _serialize_signatures,
    _serialize_value,
    build_template_matcher,
)

TEMPLATE_CODE: Final[str] = """
def main():
    print("Input two numbers:")


def helper_function():
    data = []
    return data


def calculate_sum(x, y):
    return x + y
"""

C_TEMPLATE_CODE: Final[str] = """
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


class TestBuildTemplateMatcher:
    def test_py_template(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.py"
        data = TEMPLATE_CODE.encode("utf-8")
        template_path.write_bytes(data)

        matcher = build_template_matcher(template_path)

        assert isinstance(matcher, PyTemplateMatcher)
        assert matcher.function_count == 3

    def test_c_template(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.cpp"
        template_path.write_text(C_TEMPLATE_CODE, encoding="utf-8")

        matcher = build_template_matcher(template_path)

        assert isinstance(matcher, CTemplateMatcher)
        assert matcher.function_count == 1

    def test_py_template_syntax_error(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.py"
        template_path.write_text("def broken(:\n", encoding="utf-8")

        with pytest.raises(TemplateError, match="syntax errors"):
            build_template_matcher(template_path)

    def test_template_without_functions(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.py"
        template_path.write_text("x = 1\nprint(x)\n", encoding="utf-8")

        with pytest.raises(TemplateError, match="No function definitions"):
            build_template_matcher(template_path)

    def test_unsupported_extension(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.txt"
        template_path.write_text(TEMPLATE_CODE, encoding="utf-8")

        with pytest.raises(TemplateError, match="Unsupported extension"):
            build_template_matcher(template_path)


class TestSignatureSerialization:
    """Tests of the type-tagged serialization of function signatures."""

    def test_values_of_different_types_are_unambiguous(self: Self) -> None:
        # Values that could collide under a naive serialization without tags
        values = [
            None,
            True,
            False,
            0,
            1,
            -1,
            1.0,
            1.5,
            complex(1, 2),
            b"",
            b"1",
            "",
            "1",
            "s1:s",
            "i1;",
            Ellipsis,
            ("1",),
            ("s", 1),
            (Ellipsis,),
            ("t2:",),
            (b"s1:",),
            (("a", 1), "b"),
        ]

        serialized = [_serialize_value(value) for value in values]

        assert len(set(serialized)) == len(values)

    def test_serialize_signatures_is_order_independent(self: Self) -> None:
        signatures_a: set[tuple] = set()
        signatures_a.add(("FunctionDef", (("name", "<id>"),)))
        signatures_a.add(("Module", ()))
        signatures_b: set[tuple] = set()
        signatures_b.add(("Module", ()))
        signatures_b.add(("FunctionDef", (("name", "<id>"),)))

        assert _serialize_signatures(signatures_a) == _serialize_signatures(signatures_b)

    def test_unsupported_type_raises(self: Self) -> None:
        with pytest.raises(TypeError, match="Unsupported signature element type"):
            _serialize_value([1, 2])
