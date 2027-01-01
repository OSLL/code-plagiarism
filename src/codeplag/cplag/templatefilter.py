"""This module provides whole-function matching of template parts in C/C++ works' ASTs."""

from pathlib import Path
from typing import Final

from clang.cindex import Cursor, CursorKind
from typing_extensions import Self

from codeplag.cplag.utils import get_cursor_from_file
from codeplag.templatefilter import ID_PLACEHOLDER, AbstractTemplateMatcher, TemplateError

# File extensions of C/C++ template files
C_TEMPLATE_EXTENSIONS: Final[frozenset[str]] = frozenset({".c", ".h", ".cpp", ".cc", ".hpp"})

# C/C++ cursor kinds whose spelling is an identifier name
_ID_CURSOR_KINDS: Final[frozenset[CursorKind]] = frozenset(
    {
        CursorKind.DECL_REF_EXPR,  # type: ignore
        CursorKind.MEMBER_REF_EXPR,  # type: ignore
        CursorKind.CALL_EXPR,  # type: ignore
        CursorKind.FUNCTION_DECL,  # type: ignore
        CursorKind.CXX_METHOD,  # type: ignore
        CursorKind.CONSTRUCTOR,  # type: ignore
        CursorKind.DESTRUCTOR,  # type: ignore
        CursorKind.VAR_DECL,  # type: ignore
        CursorKind.PARM_DECL,  # type: ignore
        CursorKind.FIELD_DECL,  # type: ignore
        CursorKind.CLASS_DECL,  # type: ignore
        CursorKind.STRUCT_DECL,  # type: ignore
        CursorKind.UNION_DECL,  # type: ignore
        CursorKind.ENUM_DECL,  # type: ignore
        CursorKind.ENUM_CONSTANT_DECL,  # type: ignore
        CursorKind.TYPEDEF_DECL,  # type: ignore
        CursorKind.LABEL_STMT,  # type: ignore
        CursorKind.LABEL_REF,  # type: ignore
    }
)

# C/C++ cursor kinds treated as function definitions in the template file
_C_FUNCTION_CURSOR_KINDS: Final[frozenset[CursorKind]] = frozenset(
    {
        CursorKind.FUNCTION_DECL,  # type: ignore
        CursorKind.CXX_METHOD,  # type: ignore
        CursorKind.CONSTRUCTOR,  # type: ignore
        CursorKind.DESTRUCTOR,  # type: ignore
    }
)

# C/C++ cursor kinds that are pure references to identifiers
_IDENTIFIER_REF_KINDS: Final[frozenset[CursorKind]] = frozenset(
    {
        CursorKind.DECL_REF_EXPR,  # type: ignore
        CursorKind.MEMBER_REF_EXPR,  # type: ignore
    }
)


class CTemplateMatcher(AbstractTemplateMatcher):
    """Matcher of template parts in C/C++ works' ASTs."""

    def __init__(self: Self, template: Cursor, source_name: str) -> None:
        """Builds the set of whole-function signatures of the template file.

        Args:
            template (Cursor): Translation unit cursor of the parsed template file.
            source_name (str): File name of the template file used to discard
              declarations from included files.
        """
        super().__init__("c")
        self._function_signatures: set[tuple] = set()
        self.function_count = 0
        for function in self._iter_functions(template, source_name):
            self.function_count += 1
            self._function_signatures.add(_c_signature(function))
        self._compute_sha256(self._function_signatures)

    def _iter_functions(self: Self, cursor: Cursor, source_name: str) -> list[Cursor]:
        """Returns all function definitions of the template file."""
        functions = []
        stack = list(cursor.get_children())
        while stack:
            current = stack.pop()
            location_file = current.location.file
            if (
                current.kind in _C_FUNCTION_CURSOR_KINDS
                and location_file is not None
                and location_file.name == source_name
            ):
                functions.append(current)
            stack.extend(current.get_children())
        return functions

    def is_template_node(self: Self, node: object) -> bool:
        """Returns True if the cursor is a whole function matching a template function."""
        if not isinstance(node, Cursor) or node.kind not in _C_FUNCTION_CURSOR_KINDS:
            return False
        return _c_signature(node) in self._function_signatures


def build_c_template_matcher(filepath: Path) -> CTemplateMatcher:
    """Builds a matcher of template parts from a C/C++ template file.

    Args:
        filepath (Path): Path to the file with template functions.

    Returns:
        CTemplateMatcher: Matcher for the template file.

    Raises:
        TemplateError: If the file can't be parsed.
    """
    cursor = get_cursor_from_file(filepath)
    if cursor is None:
        raise TemplateError(
            _("The template file '{filepath}' can't be parsed.").format(filepath=filepath)
        )
    return CTemplateMatcher(cursor, filepath.name)


def _is_identifier_wrapper(cursor: Cursor) -> bool:
    """Returns True if the cursor wraps pure identifier references only.

    libclang wraps identifier references in UNEXPOSED_EXPR cursors that
    duplicate the referenced name in their spelling. Literals are never
    wrapped, so literals keep being compared as is.

    Args:
        cursor (Cursor): libclang cursor.
    """
    if cursor.kind in _IDENTIFIER_REF_KINDS:
        return True
    if cursor.kind != CursorKind.UNEXPOSED_EXPR:  # type: ignore
        return False
    children = list(cursor.get_children())
    return bool(children) and all(_is_identifier_wrapper(child) for child in children)


def _c_signature(cursor: Cursor) -> tuple:
    """Builds a normalized structural signature of the cursor.

    Identifier names are replaced with the placeholder; literal spellings
    are kept as is.

    Note that libclang reports an empty spelling for operator cursors
    (BINARY_OPERATOR, UNARY_OPERATOR, COMPOUND_ASSIGNMENT_OPERATOR), so
    nodes differing only in operators produce equal signatures and are
    not distinguished. The case of a work matching a template function
    that differs only in operator spellings is unlikely: the function
    must also match the template in structure, and a structurally
    identical function with only different operators is improbable.

    Args:
        cursor (Cursor): libclang cursor.
    """
    spelling = cursor.spelling
    if cursor.kind in _ID_CURSOR_KINDS or (
        cursor.kind == CursorKind.UNEXPOSED_EXPR and _is_identifier_wrapper(cursor)  # type: ignore
    ):
        spelling = ID_PLACEHOLDER
    return (
        repr(cursor.kind),
        spelling,
        tuple(_c_signature(child) for child in cursor.get_children()),
    )
