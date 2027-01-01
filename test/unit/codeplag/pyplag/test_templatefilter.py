"""Tests for the Python template parts matching module."""

import ast
from pathlib import Path
from typing import Final

import pytest
from typing_extensions import Self

from codeplag.pyplag.templatefilter import PyTemplateMatcher, build_py_template_matcher
from codeplag.pyplag.utils import get_features_from_ast
from codeplag.templatefilter import TemplateError

TEMPLATE_CODE: Final[str] = """
def main():
    print("Input two numbers:")
    a = int(input())
    b = int(input())
    result = calculate_sum(a, b)
    print(f"Result: {result}")


def calculate_sum(x, y):
    total = 0
    for i in range(x, y + 1):
        if i % 2 == 0:
            total += i
    return total


def helper_function():
    data = []
    for i in range(10):
        data.append(i * 2)
    return data
"""


def _py_matcher(code: str = TEMPLATE_CODE) -> PyTemplateMatcher:
    return PyTemplateMatcher(ast.parse(code))


def _py_functions(tree: ast.Module) -> list[ast.FunctionDef]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]


def _py_first_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for function in _py_functions(tree):
        if function.name == name:
            return function
    raise AssertionError(f"Function '{name}' not found.")


class TestPyTemplateMatcher:
    def test_exact_copy(self: Self) -> None:
        matcher = _py_matcher()
        student = ast.parse(TEMPLATE_CODE)

        for function in _py_functions(student):
            assert matcher.is_template_node(function)

    def test_identifiers_renaming(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def main():
    print("Input two numbers:")
    first = int(input())
    second = int(input())
    answer = calculate_sum(first, second)
    print(f"Result: {answer}")
"""
        student = ast.parse(student_code)

        assert matcher.is_template_node(_py_first_function(student, "main"))

    def test_function_renaming(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def program():
    print("Input two numbers:")
    a = int(input())
    b = int(input())
    result = calculate_sum(a, b)
    print(f"Result: {result}")
"""
        student = ast.parse(student_code)

        assert matcher.is_template_node(_py_first_function(student, "program"))

    def test_docstring_ignored(self: Self) -> None:
        matcher = _py_matcher()
        student_code = '''\
def main():
    """The main function."""
    print("Input two numbers:")
    a = int(input())
    b = int(input())
    result = calculate_sum(a, b)
    print(f"Result: {result}")
'''
        student = ast.parse(student_code)

        assert matcher.is_template_node(_py_first_function(student, "main"))

    def test_different_literals_do_not_match(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def calculate_sum(x, y):
    total = 0
    for i in range(x, y + 2):
        if i % 2 == 0:
            total += i
    return total
"""
        student = ast.parse(student_code)

        assert not matcher.is_template_node(_py_first_function(student, "calculate_sum"))

    def test_different_structure_does_not_match(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def calculate_sum(x, y):
    return x + y
"""
        student = ast.parse(student_code)

        assert not matcher.is_template_node(_py_first_function(student, "calculate_sum"))

    def test_partial_usage_is_not_matched(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def solve(n):
    result = n * 2
    data = []
    for i in range(10):
        data.append(i * 2)
    return result, data
"""
        student = ast.parse(student_code)
        solve = _py_first_function(student, "solve")

        # Only whole functions are matched: a function that merely reuses a
        # piece of a template function is not a template part, and the reused
        # piece itself is not matched either
        assert not matcher.is_template_node(solve)
        loop = next(node for node in ast.walk(solve) if isinstance(node, ast.For))
        assert not matcher.is_template_node(loop)

    def test_trivial_identifier_nodes_are_not_matched(self: Self) -> None:
        matcher = _py_matcher()
        student_code = """
def my_func(value):
    return value + 1
"""
        student = ast.parse(student_code)
        name_node = next(node for node in ast.walk(student) if isinstance(node, ast.Name))

        # Every variable reference must not match any identifier in the template
        assert not matcher.is_template_node(name_node)

    def test_methods_and_nested_functions(self: Self) -> None:
        matcher = _py_matcher(
            """
class Calculator:
    def add(self, a, b):
        return a + b

    def outer():
        def inner():
            return 0
        return inner
"""
        )
        student_code = """\
class Math:
    def sum(self, x, y):
        return x + y

    def run():
        def func():
            return 0
        return func
"""
        student = ast.parse(student_code)

        assert matcher.is_template_node(_py_first_function(student, "sum"))
        assert matcher.is_template_node(_py_first_function(student, "func"))

    def test_async_function(self: Self) -> None:
        matcher = _py_matcher(
            """\
async def fetch(url):
    data = await download(url)
    return data
"""
        )
        student_code = """
async def load(link):
    content = await download(link)
    return content
"""
        student = ast.parse(student_code)
        function = next(
            node for node in ast.walk(student) if isinstance(node, ast.AsyncFunctionDef)
        )

        assert matcher.is_template_node(function)

    def test_non_ast_object(self: Self) -> None:
        matcher = _py_matcher()

        assert not matcher.is_template_node(42)
        assert not matcher.is_template_node("def main(): ...")


class TestBuildPyTemplateMatcher:
    def test_build_from_file(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.py"
        template_path.write_text(TEMPLATE_CODE, encoding="utf-8")

        matcher = build_py_template_matcher(template_path)

        assert isinstance(matcher, PyTemplateMatcher)
        assert matcher.function_count == len(_py_functions(ast.parse(TEMPLATE_CODE)))
        # The file-based builder produces the same matcher as the AST-based one
        assert matcher.sha256 == _py_matcher().sha256

    def test_build_from_file_syntax_error(self: Self, tmp_path: Path) -> None:
        template_path = tmp_path / "template.py"
        template_path.write_text("def broken(:\n", encoding="utf-8")

        with pytest.raises(TemplateError, match="syntax errors"):
            build_py_template_matcher(template_path)


STUDENT_PY_CODE: Final[str] = """
def main():
    print("Input two numbers:")
    a = int(input())
    b = int(input())
    result = calculate_sum(a, b)
    print(f"Result: {result}")


def solve(n):
    return n * 2
"""


class TestFeaturesIntegration:
    def test_py_features_with_template(self: Self) -> None:
        matcher = _py_matcher()
        features = get_features_from_ast(ast.parse(STUDENT_PY_CODE), "student.py", matcher)
        plain_features = get_features_from_ast(ast.parse(STUDENT_PY_CODE), "student.py")

        # The template function is recorded and excluded from the work features
        assert features.template_sha256 == matcher.sha256
        assert features.template_head_nodes == ["main[2]"]
        assert features.head_nodes == ["solve[10]"]
        assert features.count_of_nodes < plain_features.count_of_nodes
        # The hash of the structure changes, so the results cache is invalidated
        assert features.sha256 != plain_features.sha256

        # Without the template nothing is filtered
        assert plain_features.template_sha256 == ""
        assert plain_features.template_head_nodes == []
        assert plain_features.head_nodes == ["main[2]", "solve[10]"]


class TestTemplateHashStability:
    """The template hash must depend only on the matching results.

    Cosmetic edits of the template file that don't change the normalized
    function signatures must keep the hash (and the features cache) valid,
    while any change of the matching behavior must change the hash.
    """

    def test_py_cosmetic_changes_keep_hash(self: Self) -> None:
        base = _py_matcher()
        # Comments and whitespace don't occur in the AST at all
        commented = _py_matcher("# leading comment\n" + TEMPLATE_CODE + "\n\n# trailing\n")
        # Function and variable names are normalized to the placeholder
        renamed = _py_matcher(TEMPLATE_CODE.replace("def main()", "def program()"))
        # The order of functions doesn't matter for the set of signatures
        reordered = _py_matcher(
            """
def helper_function():
    data = []
    for i in range(10):
        data.append(i * 2)
    return data


def main():
    print("Input two numbers:")
    a = int(input())
    b = int(input())
    result = calculate_sum(a, b)
    print(f"Result: {result}")


def calculate_sum(x, y):
    total = 0
    for i in range(x, y + 1):
        if i % 2 == 0:
            total += i
    return total
"""
        )
        # Docstrings are excluded from signatures
        with_docstring = _py_matcher(
            TEMPLATE_CODE.replace("def main():\n", 'def main():\n    """The main function."""\n')
        )

        assert base.sha256 == commented.sha256
        assert base.sha256 == renamed.sha256
        assert base.sha256 == reordered.sha256
        assert base.sha256 == with_docstring.sha256

    def test_py_semantic_changes_change_hash(self: Self) -> None:
        base = _py_matcher()
        changed_literal = _py_matcher(TEMPLATE_CODE.replace("range(10)", "range(11)"))
        changed_operator = _py_matcher(TEMPLATE_CODE.replace("total += i", "total -= i"))
        extra_function = _py_matcher(TEMPLATE_CODE + "\n\ndef extra():\n    return 0\n")
        changed_structure = _py_matcher(
            TEMPLATE_CODE.replace("def helper_function():", "def helper_function(n):")
        )

        assert base.sha256 != changed_literal.sha256
        assert base.sha256 != changed_operator.sha256
        assert base.sha256 != extra_function.sha256
        assert base.sha256 != changed_structure.sha256
