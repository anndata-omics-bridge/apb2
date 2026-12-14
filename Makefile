VENV_BIN := .venv/bin
DOCS_PORT ?= 8101
SERVE_ON_PORT ?= $(wildcard $(HOME)/projects/bin/serve-on-port)

# Corpus-backed tests run when a downloaded vendor corpus is present; they skip otherwise.
# The store is owned and downloaded by apb_studio's Fixture Manager.
APB2_TEST_DATA ?= $(abspath ../apb_studio/test_data_download)
export APB2_TEST_DATA

.DEFAULT_GOAL := help
.PHONY: help sync format format-check lint typecheck deps test build docs docs-serve \
	docs-serve-public rules-bundle check check-full clean

help:  ## Show developer commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

sync:  ## Synchronize the development environment
	uv sync --group dev --all-extras

format:  ## Format and autofix source and tests; lay out the packaged rules.json files
	$(VENV_BIN)/ruff format src tests scripts
	$(VENV_BIN)/ruff check --fix src tests scripts
	$(VENV_BIN)/python -m scripts.format_rules

format-check:  ## Check formatting without changing files
	$(VENV_BIN)/ruff format --check src tests scripts

lint:  ## Run code and import-architecture lint checks
	$(VENV_BIN)/ruff check src tests scripts
	$(VENV_BIN)/lint-imports

typecheck:  ## Run standard Pyright in strict mode
	$(VENV_BIN)/pyright

deps:  ## Validate dependency declarations
	$(VENV_BIN)/deptry .

test:  ## Run tests with branch coverage, then check source examples
	$(VENV_BIN)/pytest --cov --cov-branch
	$(VENV_BIN)/pytest -q --doctest-modules src/apb2

build:  ## Build and validate source and wheel distributions
	uv build
	$(VENV_BIN)/twine check dist/*

docs:  ## Build user documentation with strict warnings
	uv run --group docs zensical build --clean --strict

docs-serve:  ## Serve user documentation locally
	SERVE_PORT=$(DOCS_PORT) $(SERVE_ON_PORT) uv run --group docs zensical serve -a localhost:$(DOCS_PORT)

docs-serve-public:  ## Serve the prebuilt public directory without rebuilding
	@test -f public/index.html || (echo "public/index.html is missing; run 'make docs' first" >&2; exit 1)
	SERVE_PORT=$(DOCS_PORT) $(SERVE_ON_PORT) $(VENV_BIN)/python -m http.server $(DOCS_PORT) --directory public

rules-bundle:  ## Build the parsing-rules bundle APB Studio's rules viewer reads into build/
	$(VENV_BIN)/python -m scripts.build_rules_bundle

check:  ## Run every merge-blocking quality gate
	$(MAKE) format-check lint typecheck deps test build docs

check-full: check  ## Before pushing, validate both distributions and try the wheel without extras
	@set -eu; \
	version=$$(uv version --short); \
	wheel="dist/apb2-$$version-py3-none-any.whl"; \
	$(VENV_BIN)/twine check --strict "$$wheel" "dist/apb2-$$version.tar.gz"; \
	cd "$${TMPDIR:-/tmp}"; \
	uv run --isolated --no-project --python "$(CURDIR)/$(VENV_BIN)/python" --with "$(CURDIR)/$$wheel" \
		sh -ec 'python -I -c "from apb2.api import get_rules; assert get_rules(\"DIA\")"; \
			actual=$$(apb2 --version); echo "apb2 $$actual (expected $$1)"; \
			test "$$actual" = "$$1"' sh "$$version"

clean:  ## Remove generated build and quality artifacts
	$(VENV_BIN)/python -c "import shutil; [shutil.rmtree(path, ignore_errors=True) for path in ('build', 'dist', 'public', '.pytest_cache', '.ruff_cache')]"
