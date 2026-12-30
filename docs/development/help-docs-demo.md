# Registered command help and the MkDocs documentation target

*2026-12-30T16:51:13Z by Showboat 0.6.1*
<!-- showboat-id: 61cdf436-787a-4207-ae31-69417d7a3003 -->

Use `slurm-cli help sbatch`, `slurm-cli help swait`, `slurm-cli help topoconf` or `slurm-cli help load` for the actual registered command help. Aliases and unique prefixes work too. Exact command help does not contact Slurm or run the command. Typos use standard-library matching against Click's registered visible names; there is no separate verb list or `fast-autocomplete` runtime dependency.

The local example blocks capability probes and native execution and simulates an absent autocomplete package.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import sys
from unittest.mock import patch
from click.testing import CliRunner

sys.modules["fast_autocomplete"] = None
from slurm_cli.cli import main
from slurm_cli.utils import features

runner = CliRunner()
with patch.object(features, "get_features", side_effect=AssertionError("unexpected Slurm probe")), patch("subprocess.run") as native:
    for name, option in (("sbatch", "--kv"), ("swait", "--follow"), ("topoconf", "--dry-run"), ("load", "--declarative"), ("submit", "--kv")):
        result = runner.invoke(main, ["help", name], prog_name="slurm-cli")
        assert result.exit_code == 0 and option in result.output, result.output
        print(result.output.splitlines()[0])
    typo = runner.invoke(main, ["help", "topocnf"], prog_name="slurm-cli")
    assert "topoconf" in typo.output
    print("Typo topocnf suggests topoconf")
    native.assert_not_called()
    print("No native calls; fast-autocomplete was unavailable")
PYCODE
```

```output
Usage: slurm-cli sbatch [OPTIONS] SCRIPT [SCRIPT_ARGS]...
Usage: slurm-cli swait [OPTIONS] [JOB_STEP]
Usage: slurm-cli topoconf [OPTIONS]
Usage: slurm-cli load [OPTIONS] FILE
Usage: slurm-cli submit [OPTIONS] SCRIPT [SCRIPT_ARGS]...
Typo topocnf suggests topoconf
No native calls; fast-autocomplete was unavailable
```

Build the documentation with `tox -e docs`, which installs the declared documentation dependencies and runs `poetry run mkdocs build --strict`. To use an existing Poetry environment, run `poetry install --with docs` followed by `poetry run mkdocs build --strict`.

The check below reads Tox's configured command without creating an environment. The strict MkDocs build is validated separately; the Tox environment bootstrap is not part of this portable demo.

```bash
/usr/bin/python3 - <<'PYCODE'
from configparser import ConfigParser

config = ConfigParser()
config.read("tox.ini")
commands = config["testenv:docs"]["commands"].splitlines()
assert "poetry install --with docs" in commands
assert "poetry run mkdocs build --strict" in commands
assert not any("sphinx" in command for command in commands)
print("Tox docs: poetry run mkdocs build --strict")
PYCODE
```

```output
Tox docs: poetry run mkdocs build --strict
```
