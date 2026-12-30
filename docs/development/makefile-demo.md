# Makefile shortcuts for tests and development checks

*2026-12-30T19:11:27Z by Showboat 0.6.1*
<!-- showboat-id: e6837e58-115e-470f-843b-e3b6ffd93b81 -->

Run from the repository root after `make install-dev`. `make help` lists all targets. Formatting, lint and type checks have individual targets as well as the existing combined targets. `make format` runs isort before Black; `make check` runs formatting checks, Flake8, mypy and tests.

```bash
make --no-print-directory -n test test-cov PYTEST_ARGS='-q tests/test_audit_remaining.py'
```

```output
poetry run pytest -q tests/test_audit_remaining.py
poetry run pytest --cov=slurm_cli --cov-report=xml --cov-report=term-missing -q tests/test_audit_remaining.py
```

```bash
make --no-print-directory -n format format-check flake8 mypy tox-list tox TOX_ARGS='-e py312 -- tests/test_users.py'
```

```output
poetry run isort src tests
poetry run black src tests
poetry run black --check src tests
poetry run isort --check-only src tests
poetry run flake8 src tests
poetry run mypy src
poetry run tox list
poetry run tox -e py312 -- tests/test_users.py
```

The following command actually runs selected regression tests through `make test` and lists the Tox environments. A full Tox run needs the requested Python interpreters installed. `make docs-check` installs the docs dependencies and builds with `mkdocs build --strict`. A check returns nonzero when its tool reports errors; mypy currently reports a Click dependency syntax error with the Python 3.9 analysis target in this Python 3.14 environment.

```bash
/usr/bin/python3 - <<'PYCODE'
import re
import subprocess

result = subprocess.run(
    ["make", "--no-print-directory", "test",
     "PYTEST_ARGS=-q tests/test_audit_remaining.py"],
    capture_output=True, text=True, check=True,
)
match = re.search(r"\b(\d+) passed\b", result.stdout)
assert match, result.stdout
print("Selected regression tests:", match.group(0))
result = subprocess.run(
    ["make", "--no-print-directory", "tox-list"],
    capture_output=True, text=True, check=True,
)
for name in ("py39", "py310", "py311", "py312", "lint", "docs", "build"):
    assert re.search(r"(?m)^" + name + r"\s+->", result.stdout)
print("Tox environments: py39, py310, py311, py312, lint, docs, build")
PYCODE
```

```output
Selected regression tests: 19 passed
Tox environments: py39, py310, py311, py312, lint, docs, build
```
