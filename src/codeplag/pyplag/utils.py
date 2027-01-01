import ast
import logging
from pathlib import Path

from typing_extensions import Self

from codeplag.consts import GET_FRAZE, SUPPORTED_EXTENSIONS
from codeplag.display import red_bold
from codeplag.featurescache import AbstractFeaturesCache
from codeplag.getfeatures import (
    AbstractGetter,
    get_files_path_from_directory,
    log_excluded_template_parts,
    set_sha256,
)
from codeplag.logger import codeplag_logger as logger
from codeplag.logger import log_err
from codeplag.pyplag.astwalkers import ASTWalker
from codeplag.templatefilter import AbstractTemplateMatcher
from codeplag.types import ASTFeatures
from webparsers.types import WorkInfo


def get_ast_from_content(code: str, path: Path | str) -> ast.Module | None:
    tree = None
    try:
        tree = ast.parse(code)
    except TabError as err:
        log_err(
            "-" * 40,
            red_bold(f"'{path}' not parsed."),
            red_bold(f"TabError: {err.args[0]}"),
            red_bold(f"In line {str(err.args[1][1])}"),
            "-" * 40,
        )
    except IndentationError as err:
        log_err(
            "-" * 40,
            red_bold(f"'{path}' not parsed."),
            red_bold(f"IdentationError: {err.args[0]}"),
            red_bold(f"In line {str(err.args[1][1])}"),
            "-" * 40,
        )
    except SyntaxError as err:
        log_err(
            "-" * 40,
            red_bold(f"'{path}' not parsed."),
            red_bold(f"SyntaxError: {err.args[0]}"),
            red_bold(f"In line {str(err.args[1][1])}"),
            red_bold(f"In column {str(err.args[1][2])}"),
            "-" * 40,
        )
    except Exception as err:
        log_err(
            "-" * 40,
            red_bold(f"'{path}' not parsed."),
            red_bold(err.__class__.__name__),
        )
        for element in err.args:
            log_err(red_bold(element))
        log_err("-" * 40)

    return tree


def get_ast_from_filename(filepath: Path) -> ast.Module | None:
    """Function return ast which has type ast.Module.

    Args:
    ----
        filepath (Path): full path to file with code which will have analyzed.

    """
    if not filepath.is_file():
        log_err(f"'{filepath}' is not a file or doesn't exist.")
        return None
    if filepath.stat().st_size == 0:
        logger.debug(f"The file '{filepath}' is empty; there is nothing to get.")
        return None

    tree = None
    try:
        with open(filepath, "r", encoding="utf-8") as file:
            tree = get_ast_from_content(file.read(), filepath)
    except UnicodeDecodeError:
        # TODO: Process this such as in the GitHubParser
        log_err(f"Can't decode file '{filepath}'.")
        return None
    except PermissionError:
        log_err(f"Can't access to the file '{filepath}'.")
        return None

    return tree


@set_sha256
def get_features_from_ast(
    tree: ast.Module,
    filepath: Path | str,
    template_matcher: AbstractTemplateMatcher | None = None,
) -> ASTFeatures:
    features = ASTFeatures(filepath)
    if template_matcher is not None:
        features.template_sha256 = template_matcher.sha256
    walker = ASTWalker(features, template_matcher)
    walker.visit(tree)

    return features


def _get_works_from_filepaths(
    filenames: list[Path],
    features_cache: AbstractFeaturesCache | None,
    template_matcher: AbstractTemplateMatcher | None = None,
) -> list[ASTFeatures]:
    if not filenames:
        return []

    template_sha256 = template_matcher.sha256 if template_matcher is not None else ""

    works = []
    for filename in filenames:
        features = None

        if features_cache is not None:
            features = features_cache.get_features_from_filepath(filename, template_sha256)

        if features is None:
            tree = get_ast_from_filename(filename)
            if not tree:
                continue

            features = get_features_from_ast(tree, filename, template_matcher)
            if features.count_of_nodes == 0:
                logger.debug("Skipping the file '%s' due it contains no code.", filename)
                continue
            log_excluded_template_parts(logger, filename, features)
            if features_cache is not None:
                features_cache.save_features(features)
        works.append(features)

    return works


class PyFeaturesGetter(AbstractGetter):
    def __init__(
        self: Self,
        logger: logging.Logger | None = None,
        repo_regexp: str | None = None,
        path_regexp: str | None = None,
        features_cache: AbstractFeaturesCache | None = None,
        template_matcher: AbstractTemplateMatcher | None = None,
    ) -> None:
        super().__init__(
            extension="py",
            logger=logger,
            repo_regexp=repo_regexp,
            path_regexp=path_regexp,
            features_cache=features_cache,
            template_matcher=template_matcher,
        )

    def get_from_content(self: Self, work_info: WorkInfo) -> ASTFeatures | None:
        features = None

        if self.features_cache is not None:
            features = self.features_cache.get_features_from_work_info(
                work_info, self.template_sha256
            )

        if features is None:
            tree = get_ast_from_content(work_info.code, work_info.link)
            if tree is not None:
                features = get_features_from_ast(tree, work_info.link, self.template_matcher)
                if features.count_of_nodes == 0:
                    self.logger.debug(
                        "Skipping the file '%s' due it contains no code.", work_info.link
                    )
                    return None
                features.modify_date = work_info.commit.date
                log_excluded_template_parts(self.logger, work_info.link, features)
                if self.features_cache is not None:
                    self.features_cache.save_features(features)
            else:
                self.logger.error(
                    "Unsuccessfully attempt to get AST from the file %s.", work_info.link
                )

        return features

    def get_from_files(self: Self, files: list[Path]) -> list[ASTFeatures]:
        if not files:
            return []

        self.logger.debug(f"{GET_FRAZE} files")
        return _get_works_from_filepaths(files, self.features_cache, self.template_matcher)

    def get_works_from_dir(self: Self, directory: Path) -> list[ASTFeatures]:
        filepaths = get_files_path_from_directory(
            directory,
            extensions=SUPPORTED_EXTENSIONS[self.extension],
            path_regexp=self.path_regexp,
        )

        return _get_works_from_filepaths(filepaths, self.features_cache, self.template_matcher)
