# Contributing to apb2

Bug reports, new vendor formats and fixes are welcome. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Report a problem

Open an [issue](https://github.com/anndata-omics-bridge/apb2/issues) with:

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

Most format support is a rule document, not code. [Add a vendor format](docs/adding_a_format.md) explains how to write a rule, where it lives and how to test it; [what a rule document covers](docs/rule-coverage.md) lists what a rule can and cannot express.

## Pull requests

- Keep one change per pull request and keep commits small and focused
- Add or update tests for the behaviour you change
- Run `make check` and fix everything it reports
- Add a line to [CHANGES.md](CHANGES.md) under today's date; mark changes that alter existing output **Breaking**
- Annotate every function fully and write Google-style docstrings for public functions and classes
- Other code imports apb2 only through `apb2.api`; open an issue before adding to or changing what it exports

## AI-assisted contributions

apb2 is developed with AI coding agents. [AGENTS.md](AGENTS.md) holds the instructions they follow: commands, code conventions and import rules.

Contributions written with AI tools are welcome. You are responsible for them: read and understand every line you submit, run `make check`, and name the tools you used in the pull request.
