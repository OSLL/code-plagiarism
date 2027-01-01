# Agents Guide for code-plagiarism

Guidance for AI coding agents working in this repository.

## Project Overview

**codeplag** (Code Plagiarism Analysis) is a Python 3 utility for finding
plagiarism in source code written in Python 3, C, and C++, based on comparing
AST metadata. Works being compared can come from local files/directories or be downloaded from GitHub — the `check` command accepts GitHub repo URLs or a GitHub user whose repos are scanned via the GitHub REST API (requires an access token in `.env` or the `ACCESS_TOKEN` environment variable). Results can be reported as CSV or rendered into HTML reports (general and sources reports from Jinja2 templates).

MongoDB is used only as a **cache**, not as a storage of reference sources: `MongoFeaturesCache` caches extracted AST features per file and `MongoReporter`
caches comparison results between pairs of files.

## Repository Layout

| Path | Description |
|---|---|
| `src/codeplag/` | Main package |
| `src/codeplag/algorithms/` | Comparison algorithms (string-based, token-based, feature-based, comparison orchestration) |
| `src/codeplag/cplag/`, `src/codeplag/pyplag/` | C/C++ and Python AST processing |
| `src/codeplag/handlers/` | CLI handlers (check, report, settings) |
| `src/codeplag/db/mongo.py` | MongoDB integration |
| `src/codeplag/codeplagcli.py`, `src/codeplag/__main__.py` | CLI entry point |
| `src/codeplag/consts.tmp.py` | Template that generates `consts.py` via `make substitute-sources`. **Never edit `consts.py` manually** — it is generated; edit `consts.tmp.py` |
| `src/webparsers/` | Web parsers for GitHub sources |
| `src/templates/` | Jinja2 report templates |
| `test/unit/` | Unit tests (mirrors the structure of `src/`) |
| `test/auto/` | Automatic (functional) tests |
| `test/misc/` | Misc tests (e.g. Makefile checks) |
| `docker/` | Dockerfiles and `docker.mk` (all `docker-*` make targets) |
| `debian/` | Debian packaging files |
| `locales/` | i18n (Babel), `locales/i18n.mk` translation targets |
| `docs/` | Documentation and research notes |

## Build, Test, Lint — Only via Makefile Targets

**Always run unit tests, autotests, and package builds through Makefile
targets, and only through the `docker-*` targets** (they build the proper
Docker test image and start the MongoDB container automatically). Do not run
`pytest`, `pip install`, or `dpkg-buildpackage` directly.

Key targets:

| Command | Purpose |
|---|---|
| `make docker-test` | Run unit tests (pytest) in Docker. The launch takes about 15 seconds with the assembled image. |
| `make docker-autotest` | Run autotests in Docker (requires `.env` with a GitHub token). The launch takes about 5 minutes. |
| `make docker-build-package` | Build the Debian package in Docker |
| `make docker-image` / `make docker-run` | Build/run the utility container (`ALL=1`, `REBUILD=1` options) |
| `make docker-test-mongo-run` / `docker-test-mongo-stop` | Manage the MongoDB test container |
| `make pre-commit` | Run all pre-commit hooks (ruff, type checks, etc.) |
| `make substitute-sources` | Regenerate `src/codeplag/consts.py` from `consts.tmp.py` |
| `make clean`, `make clean-all` | Remove generated/cached files |
| `make help` | Show all available targets |

## Coding Conventions

- **Fully typed code.** All new code must have complete type annotations
  (functions, methods, class attributes, module-level constants where
  applicable). Do **not use `typing.Any`** — prefer precise types,
  `Protocol`, `TypeVar`, overloads, or `object`/unions. Use `Any` only as a
  last resort and only when there is no typed alternative, ideally with a brief comment explaining why;
- For dict types that are used more than once (in signatures, return values,
  and variables), prefer **named type aliases** over inline plain `dict[...]`
  annotations to improve readability, e.g. `TemplateHeads = dict[str, list[str]]`;
  see `SamePartsOfAll`, `CntHeadNodes`, `TemplateHeads` in
  `src/codeplag/handlers/report.py` and `SameFuncs` in `src/codeplag/types.py`;
- Linting is enforced by **ruff** (see `[tool.ruff]` in `pyproject.toml`). Note that `ANN401` (`Any`) is ignored by ruff — still avoid `Any` per the rule above;
- Type checking is configured via **pyright** (`[tool.pyright]`, standard
  mode) and pre-commit hooks;
- Public functions/classes should have docstrings in Google style;
- Run `pre-commit run --all-files` before committing;
- After pre-commit, update the translations with `make translate-update` and
  review the resulting diff for messages that require additional translations
  (new or changed `msgid`s with empty `msgstr` in
  `locales/translations/*/LC_MESSAGES/codeplag.po`);

## Testing

- Use **pytest** for all new tests (already configured in `pyproject.toml`);
- Unit tests live in `test/unit/`, mirroring the `src/` structure. Add unit
  tests for any change that affects source code;
- `pytest-mock` and `pytest-cov` are available; branch coverage is enabled;
- Auto tests live in `test/auto/` (functional tests against a built package,
  require the `codeplag` package installed and `ACCESS_TOKEN` (GitHub token) in
  `.env`). Add autotests when fixing bugs.

## Other Notes

- The project is built with setuptools + Cython (`setup.py`);
- Debian package metadata templates (`debian/*.in`) use `@PLACEHOLDER@`
  substitution; do not edit the generated files directly.
