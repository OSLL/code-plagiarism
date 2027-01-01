"""This module provides matching of template parts of programs.

Matching is based on the content of functions, not on their signatures:
identifier names are normalized during comparison, so renaming variables,
parameters or functions does not prevent matching. Literals are compared
as is. Only whole functions are matched: a function of a checked work is
recognized as a template part when its structure equals the structure of a
function from the template; pieces of functions are not matched.

This module contains the language-independent part of the feature: the base
matcher, the function signatures serialization and the template hash.
"""

import hashlib
from abc import ABC, abstractmethod
from collections.abc import Iterable
from pathlib import Path
from typing import Final

from typing_extensions import Self

# Placeholder replacing identifier names in normalized function signatures
ID_PLACEHOLDER: Final[str] = "<id>"

# Version of the template hash format. It must be bumped whenever the
# signature structure, its normalization or the matching granularity
# changes, so that the features cache computed with an older version of
# the utility is invalidated.
SIGNATURE_FORMAT_VERSION: Final[str] = "1"


class TemplateError(Exception):
    """An error that occurred while reading or parsing the template file."""


class AbstractTemplateMatcher(ABC):
    """Base class for matchers that find template parts in works' ASTs."""

    def __init__(self: Self, language: str) -> None:
        """Initializes the matcher.

        Args:
            language (str): Language tag of the template, it makes hashes of
              templates of different languages unambiguous.
        """
        self.language: str = language
        self.sha256: str = ""
        self.function_count: int = 0

    def _compute_sha256(self: Self, signatures: set[tuple]) -> None:
        """Computes and stores the hash of the template's effective content.

        The hash is built from the normalized function signatures, so that cosmetic
        edits of the template file that don't change the matching results keep
        the features cache valid.

        Args:
            signatures (set[tuple]): Function signatures of the template.
        """
        digest_input = b"|".join(
            (
                SIGNATURE_FORMAT_VERSION.encode("ascii"),
                self.language.encode("utf-8"),
                _serialize_signatures(signatures),
            )
        )
        self.sha256 = hashlib.sha256(digest_input).hexdigest()

    @abstractmethod
    def is_template_node(self: Self, node: object) -> bool:
        """Returns True if the node is a whole function matching a template function.

        Args:
            node (object): AST node of a checked work.
        """


def build_template_matcher(filepath: Path) -> AbstractTemplateMatcher:
    """Builds a template matcher from the file with template functions.

    The file extension determines the language of the template and,
    accordingly, the matcher implementation. The returned matcher stores
    the hash of its normalized function signatures, not of the raw file
    content, so that cosmetic edits of the file don't invalidate the
    features cache.

    Args:
        filepath (Path): Path to the file with template functions.

    Returns:
        AbstractTemplateMatcher: Matcher for the template file.

    Raises:
        TemplateError: If the file extension is unsupported, the file can't
          be parsed or the file has no function definitions.
    """
    suffix = filepath.suffix.lower()

    # Lazy imports avoid circular dependencies between the modules:
    # the language-specific modules import the base module
    from codeplag.cplag.templatefilter import C_TEMPLATE_EXTENSIONS, build_c_template_matcher
    from codeplag.pyplag.templatefilter import PY_TEMPLATE_EXTENSIONS, build_py_template_matcher

    if suffix in PY_TEMPLATE_EXTENSIONS:
        matcher: AbstractTemplateMatcher = build_py_template_matcher(filepath)
    elif suffix in C_TEMPLATE_EXTENSIONS:
        matcher = build_c_template_matcher(filepath)
    else:
        raise TemplateError(
            _("Unsupported extension '{suffix}' of the template file '{filepath}'.").format(
                suffix=suffix, filepath=filepath
            )
        )

    if matcher.function_count == 0:
        raise TemplateError(
            _("No function definitions found in the template file '{filepath}'.").format(
                filepath=filepath
            )
        )
    return matcher


def _serialize_value(value: object) -> bytes:
    """Serializes a signature element into a type-tagged byte representation.

    Every element is prefixed with a tag of its type and, for variable-size
    types, with the exact size of the payload, so that different values of
    any types can't produce the same bytes.

    Args:
        value (object): Element of a function signature: None, bool, int,
          float, complex, bytes, str, Ellipsis or a nested tuple.

    Returns:
        bytes: Tagged byte representation of the value.

    Raises:
        TypeError: If the value has a type that can't occur in signatures.
    """
    if value is None:
        return b"n;"
    if value is True:
        return b"b1;"
    if value is False:
        return b"b0;"
    if value is Ellipsis:
        return b"e;"
    if isinstance(value, int):
        return b"i" + str(value).encode("ascii") + b";"
    if isinstance(value, float | complex):
        tag = b"f" if isinstance(value, float) else b"x"
        return tag + repr(value).encode("utf-8") + b";"
    if isinstance(value, bytes):
        return b"y" + str(len(value)).encode("ascii") + b":" + value
    if isinstance(value, str):
        payload = value.encode("utf-8")
        return b"s" + str(len(payload)).encode("ascii") + b":" + payload
    if isinstance(value, tuple):
        body = b"".join(_serialize_value(item) for item in value)
        return b"t" + str(len(value)).encode("ascii") + b":" + body
    raise TypeError(f"Unsupported signature element type: {type(value).__name__}")


def _serialize_signatures(signatures: Iterable[tuple]) -> bytes:
    """Serializes a set of function signatures deterministically.

    The serialized signatures are sorted by their bytes, so that the result
    doesn't depend on the iteration order of the set.

    Args:
        signatures (Iterable[tuple]): Function signatures of the template.

    Returns:
        bytes: Concatenation of the sorted serialized signatures.
    """
    return b"".join(sorted(_serialize_value(signature) for signature in signatures))
