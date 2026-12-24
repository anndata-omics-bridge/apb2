# Contributing to apb2

Bug reports, new vendor formats and fixes are welcome. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Ask for help or report a problem

Use [APB2 issues](https://github.com/anndata-omics-bridge/apb2/issues) for usage questions and bug reports. For help with a conversion, describe the input format, the result you need and what you tried. For conduct concerns, use the private address in the [code of conduct](CODE_OF_CONDUCT.md).

For a bug, include the following details.

- the output of `apb2 --version`
- the software and version that wrote the vendor file
- the command or Python call you ran, and the complete error message
- if you can, a link to the vendor file, or a small subset of it, and its search-parameter file

Do not attach files that contain confidential or patient data.

## Set up a development environment

apb2 uses [uv](https://docs.astral.sh/uv/) and Python 3.13 or later.

```bash
git clone https://github.com/anndata-omics-bridge/apb2.git
cd apb2
uv sync --group dev --all-extras
make check
```

`make check` is the gate for every change. It runs Ruff formatting and linting, the import-linter contracts, Pyright in strict mode, deptry, the test suite with branch coverage, the package build and a strict documentation build. `make docs-serve` previews the documentation locally.

## Add or change a vendor format

Most format support is a rule document, not code. To contribute one you need only an installed apb2 and your table: [Contribute a rule](docs/adding_a_format.md#contribute-a-rule) lists the four steps, and the [contribute-parse-rule skill](skills/contribute-parse-rule/SKILL.md) guides an AI agent through them. The maintainers package it. [What a rule document covers](docs/rule-coverage.md) lists what a rule can and cannot express.

## Pull requests

- Keep one change per pull request and keep commits small and focused
- Add or update tests for the behaviour you change
- Run `make check-full` before pushing. Like CI on each pull request, it also installs the wheel without extras outside the checkout, loads the packaged DIA rules and checks the CLI version
- Add a line to [CHANGES.md](CHANGES.md) under today's date; mark changes that alter existing output **Breaking**
- Annotate every function fully and write Google-style docstrings for public functions and classes
- Other code imports apb2 only through `apb2.api`; open an issue before adding to or changing what it exports

## AI-assisted contributions

apb2 is developed with AI coding agents. [AGENTS.md](AGENTS.md) holds the instructions they follow: commands, code conventions and import rules.

Contributions written with AI tools are welcome. You are responsible for them: read and understand every line you submit, run `make check`, and name the tools you used in the pull request.
