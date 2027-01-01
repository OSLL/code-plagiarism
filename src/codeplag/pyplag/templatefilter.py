"""This module provides whole-function matching of template parts in Python works' ASTs."""

import ast
from pathlib import Path
from typing import Final

from typing_extensions import Self

from codeplag.templatefilter import ID_PLACEHOLDER, AbstractTemplateMatcher, TemplateError

PY_TEMPLATE_EXTENSIONS: Final[frozenset[str]] = frozenset({".py"})

# Python AST fields that do not affect the structure of the tree
_IGNORED_PY_FIELDS: Final[frozenset[str]] = frozenset({"ctx", "kind"})

# Python AST fields carrying identifier names normalized to the placeholder
_ID_PY_FIELDS: Final[dict[str, frozenset[str]]] = {
    "Name": frozenset({"id"}),
    "FunctionDef": frozenset({"name"}),
    "AsyncFunctionDef": frozenset({"name"}),
    "ClassDef": frozenset({"name"}),
    "Attribute": frozenset({"attr"}),
    "arg": frozenset({"arg"}),
    "keyword": frozenset({"arg"}),
    "alias": frozenset({"name", "asname"}),
    "Global": frozenset({"names"}),
    "Nonlocal": frozenset({"names"}),
}

# Nodes whose first body statement can be a docstring
_DOCSTRING_CONTAINERS: Final[frozenset[str]] = frozenset(
    {"Module", "ClassDef", "FunctionDef", "AsyncFunctionDef"}
)

_PY_FUNCTION_NODE_TYPES: Final[tuple[type[ast.AST], ...]] = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
)


class PyTemplateMatcher(AbstractTemplateMatcher):
    """Matcher of template parts in Python works' ASTs."""

    def __init__(self: Self, template: ast.Module) -> None:
        """Builds the set of whole-function signatures of the template file.

        Docstrings are excluded from the signatures like comments: they must
        not affect matching and the template hash.

        Args:
            template (ast.Module): Parsed template file.
        """
        super().__init__("py")
        self._function_signatures: set[tuple] = set()
        functions = _iter_py_functions(template)
        self.function_count = len(functions)
        for function in functions:
            self._function_signatures.add(_py_signature(function))
        self._compute_sha256(self._function_signatures)

    def is_template_node(self: Self, node: object) -> bool:
        """Returns True if the node is a whole function matching a template function."""
        if not isinstance(node, _PY_FUNCTION_NODE_TYPES):
            return False
        return _py_signature(node) in self._function_signatures


def build_py_template_matcher(filepath: Path) -> PyTemplateMatcher:
    """Builds a matcher of template parts from a Python template file.

    Args:
        filepath (Path): Path to the file with template functions.

    Returns:
        PyTemplateMatcher: Matcher for the template file.

    Raises:
        TemplateError: If the file contains syntax errors.
    """
    try:
        template = ast.parse(filepath.read_bytes())
    except SyntaxError as err:
        raise TemplateError(
            _("The template file '{filepath}' contains syntax errors: {err}.").format(
                filepath=filepath, err=err
            )
        ) from err
    return PyTemplateMatcher(template)


def _is_docstring(node: ast.AST) -> bool:
    """Returns True if the node is a docstring."""
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _py_signature_value(value: object) -> object:
    """Recursively builds a hashable signature of an AST node field value.

    Identifier names are replaced with the placeholder; literals are kept
    as is so that different literals prevent matching.
    """
    if isinstance(value, ast.AST):
        return _py_signature(value)
    if isinstance(value, list | tuple):
        return tuple(_py_signature_value(item) for item in value)
    return value


def _py_signature(node: ast.AST) -> tuple:
    """Builds a normalized structural signature of the AST node.

    The signature consists of the node type, its normalized fields and
    signatures of children. Docstrings are excluded like comments.

    Args:
        node (ast.AST): AST node.
    """
    type_name = type(node).__name__
    id_fields = _ID_PY_FIELDS.get(type_name, frozenset())
    parts: list[tuple[str, object]] = []
    for field_name, value in ast.iter_fields(node):
        if field_name in _IGNORED_PY_FIELDS:
            continue
        if field_name in id_fields:
            parts.append((field_name, ID_PLACEHOLDER))
        elif type_name in _DOCSTRING_CONTAINERS and field_name == "body":
            body: list[ast.stmt] = value
            if body and _is_docstring(body[0]):
                body = body[1:]
            parts.append((field_name, tuple(_py_signature(stmt) for stmt in body)))
        else:
            parts.append((field_name, _py_signature_value(value)))
    return (type_name, tuple(parts))


def _iter_py_functions(template: ast.Module) -> list[ast.AST]:
    """Returns all function definitions of the template including nested ones."""
    return [node for node in ast.walk(template) if isinstance(node, _PY_FUNCTION_NODE_TYPES)]
