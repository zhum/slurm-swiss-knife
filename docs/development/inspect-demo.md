# Inspect native Slurm commands

*2026-12-30T21:40:30Z by Showboat 0.6.1*
<!-- showboat-id: 86b958e1-acb9-4322-83fe-8cd66b94b4e1 -->

Run `slurm-cli --inspect get jobs` to see the command before it runs. Use `--force-update` to refresh cached jobs. This example uses a mocked Slurm response and displays the command from stderr before printing the job ID from stdout.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import inspect
import json
import subprocess
import tempfile
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource

options = {"mix_stderr": False} if "mix_stderr" in inspect.signature(CliRunner).parameters else {}
with tempfile.TemporaryDirectory() as cache:
    with patch.object(features, "supports", return_value=True), patch.object(Resource, "CACHE_FILES", {"jobs": cache + "/jobs.json"}), patch.object(Resource, "CACHE_LIST_FILES", {"jobs": cache + "/jobs.list"}), patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, '{"jobs":[{"job_id":42}]}', "")):
        result = CliRunner(**options).invoke(main, ["-i", "--force-update", "--json", "get", "jobs"])
assert result.exit_code == 0, result.output
print(result.stderr, end="")
print("Job ID", json.loads(result.stdout)[0]["job_id"])
PYCODE
```

```output
Slurm: scontrol show job --json
Job ID 42
```

Use `slurm-cli -i --dry-run get events` to preview the native query. This example simulates a client with no JSON event support and asserts that the preview starts no subprocess.

```bash
poetry run python - <<"PYCODE"
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

with patch.object(features, "supports", side_effect=lambda argv: "--json" not in argv), patch("subprocess.run") as native:
    result = CliRunner().invoke(main, ["-i", "--dry-run", "get", "events"])
assert result.exit_code == 0, result.output
native.assert_not_called()
print(result.output, end="")
PYCODE

```

```output
Slurm: sacctmgr list event format=Cluster,ClusterNodes,Duration,Start,End,Event,EventRaw,NodeName,State,StateRaw,TRES,User,Reason -p
```

Use `slurm-cli -i --dry-run get nodes` for the node query. `slurm-cli -i --dry-run pstats` lists all three native queries. The example checks that both previews skip Slurm and the data cache.

```bash
poetry run python - <<"PYCODE"
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource

with patch.object(features, "supports", return_value=True), patch("subprocess.run") as native, patch.object(Resource, "cached_resource") as cache:
    for args in (["get", "nodes"], ["pstats"]):
        result = CliRunner().invoke(main, ["-i", "--dry-run", *args])
        assert result.exit_code == 0, result.output
        print(result.output, end="")
native.assert_not_called()
cache.assert_not_called()
PYCODE

```

```output
Slurm: scontrol show nodes --json
Slurm: scontrol show nodes --json
Slurm: scontrol show job --json
Slurm: scontrol show partitions --details
```

Combine `-i` and `--dry-run` to preview a create command. This QoS example checks that no subprocess runs.

```bash
poetry run python - <<"PYCODE"
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

with patch.object(features, "supports", return_value=True), patch("subprocess.run") as native:
    result = CliRunner().invoke(
        main, ["-i", "--dry-run", "create", "qos", "testonly", "grpwall=1000"]
    )
assert result.exit_code == 0, result.output
native.assert_not_called()
print(result.output, end="")
PYCODE

```

```output
Slurm: sacctmgr create qos testonly grpwall=1000
```

The delete preview uses the arguments from the native delete path. Autocomplete reports its local status on stderr while leaving the script on stdout.

```bash
poetry run python - <<"PYCODE"
from unittest.mock import patch

from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

runner = CliRunner()
with patch.object(features, "supports", return_value=True), patch("subprocess.run") as native:
    deletion = runner.invoke(main, ["-i", "--dry-run", "delete", "qos", "testonly"])
    normal = runner.invoke(main, ["autocomplete"])
    inspected = runner.invoke(main, ["-i", "autocomplete"])
assert deletion.exit_code == normal.exit_code == inspected.exit_code == 0
assert inspected.stdout == normal.stdout
native.assert_not_called()
print(deletion.stderr, end="")
print(inspected.stderr, end="")
PYCODE

```

```output
Slurm: sacctmgr -i delete qos names=testonly
Slurm: no native command to run
```

Use `slurm-cli --dry-run recheck-features` to see the discovery plan without probing Slurm. This excerpt shows the first two lines and the optional job-state check.

```bash
poetry run python - <<"PYCODE"
import subprocess

result = subprocess.run(
    ["slurm-cli", "--dry-run", "recheck-features"],
    check=True, capture_output=True, text=True,
)
lines = result.stdout.splitlines()
assert not result.stderr
print(*lines[:2], lines[-1], sep="\n")
PYCODE

```

```output
DRY RUN: scontrol --help
DRY RUN (conditional): scontrol --version
DRY RUN (conditional): squeue --only-job-state -h -o %i
```
