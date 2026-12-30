POETRY ?= poetry
SLURM_VERSIONS ?= 24.05.5 26.11.1

.PHONY: help install install-dev install-docs test test-cov lint flake8 mypy \
        format black isort format-check black-check isort-check clean build \
        docs docs-check docs-serve docs-deploy man install-man demo pre-commit \
        tox tox-list check shell update lock show outdated integration

help: ## Show this help message
	@echo "Available commands:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install the package
	$(POETRY) install

install-dev: ## Install the package in development mode with dev dependencies
	$(POETRY) install --with dev

install-docs: ## Install documentation dependencies
	$(POETRY) install --with docs

test: ## Run tests (PYTEST_ARGS="-q tests/test_users.py")
	$(POETRY) run pytest $(PYTEST_ARGS)

test-cov: ## Run tests with coverage
	$(POETRY) run pytest --cov=slurm_cli --cov-report=xml --cov-report=term-missing $(PYTEST_ARGS)

integration: ## Test real Docker Slurm releases (SLURM_VERSIONS="24.05.5 26.11.1", INTEGRATION_ARGS="--dry-run")
	$(POETRY) run python utils/run_slurm_integration.py --versions $(SLURM_VERSIONS) $(INTEGRATION_ARGS)

lint: flake8 mypy ## Run linting and type checks

flake8: ## Check Python lint rules
	$(POETRY) run flake8 src tests

mypy: ## Check Python types
	$(POETRY) run mypy src

format: ## Format code
	$(POETRY) run isort src tests
	$(POETRY) run black src tests

black: ## Format Python code
	$(POETRY) run black src tests

isort: ## Sort Python imports
	$(POETRY) run isort src tests

format-check: black-check isort-check ## Check formatting and import order

black-check: ## Check Python code formatting
	$(POETRY) run black --check src tests

isort-check: ## Check Python import order
	$(POETRY) run isort --check-only src tests

clean: ## Clean build artifacts
	rm -rf build/
	rm -rf dist/
	rm -rf site/
	rm -rf *.egg-info/
	rm -rf .pytest_cache/
	rm -rf .coverage
	rm -rf htmlcov/
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete

build: ## Build the package
	$(POETRY) build

docs: install-docs ## Build documentation
	$(POETRY) run mkdocs build

docs-check: install-docs ## Build documentation with strict checks
	$(POETRY) run mkdocs build --strict

docs-serve: install-docs ## Serve documentation locally
	$(POETRY) run mkdocs serve -a 0.0.0.0:$(if $(DOCS_PORT),$(DOCS_PORT),8080)

docs-deploy: install-docs ## Deploy documentation to GitHub Pages
	$(POETRY) run mkdocs gh-deploy

man: ## View the man page
	man man/man1/slurm-cli.1

install-man: ## Install man page to /usr/local/share/man/man1/
	install -d /usr/local/share/man/man1
	install -m 644 man/man1/slurm-cli.1 /usr/local/share/man/man1/
	mandb -q 2>/dev/null || true

demo: ## Run the CLI tool
	$(POETRY) run slurm-cli --help

pre-commit: ## Run pre-commit hooks on all files
	$(POETRY) run pre-commit run --all-files

tox: ## Run tox tests (TOX_ARGS="-e py312")
	$(POETRY) run tox $(TOX_ARGS)

tox-list: ## List available tox environments
	$(POETRY) run tox list

check: format-check lint test ## Run all checks

shell: ## Start Poetry shell
	$(POETRY) shell

update: ## Update dependencies
	$(POETRY) update

lock: ## Update lock file
	$(POETRY) lock

show: ## Show package information
	$(POETRY) show

outdated: ## Show outdated dependencies
	$(POETRY) show --outdated
