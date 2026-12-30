# Multidimensional hostlists, bulk job controls and CI branches

*2026-12-30T16:37:28Z by Showboat 0.6.1*
<!-- showboat-id: 97c9463d-0caf-419c-baaf-8cda3f7084ac -->

Node filters, event filters, partition statistics and the resource hostlist API share one parser for numeric bracket groups. For example, quote `rack[1-2]n[01-02]` in the shell to select four hosts. Commas inside brackets, suffixes and zero padding are preserved. Invalid bracket expressions or descending ranges are rejected before node writes.

`hold` (including `--user`), `release`, `requeue`, `suspend` and `top` send selected IDs as a comma-separated job list. Filters and exclusions are resolved first. Normal requests launch one native process. Only an OS argument-size error causes the list to be split; other failures stop processing with a nonzero exit. Earlier batches can already have applied when a later batch fails.

The examples run from the repository root with mocked Slurm execution. They do not change a live cluster.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
from slurm_cli.utils.base_resource import BaseSlurmResource
from slurm_cli.utils.events import expand_node_ranges
from slurm_cli.utils.node_filter import resolve_node_filters

pattern = "rack[1-2]n[01-02]"
expected = {"rack1n01", "rack1n02", "rack2n01", "rack2n02"}
nodes, _ = resolve_node_filters([pattern])
assert nodes == expected == expand_node_ranges(pattern)
assert set(BaseSlurmResource.expand_nodenames(pattern)) == expected
print("Expanded:", ",".join(sorted(nodes)))
print("Input order:", BaseSlurmResource.expand_nodenames("node[9-10],node2"))
PYCODE
```

```output
Expanded: rack1n01,rack1n02,rack2n01,rack2n02
Input order: ['node9', 'node10', 'node2']
```

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import errno
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

runner = CliRunner()
with patch.object(features, "supports", return_value=True):
    jobs = {str(job) for job in range(1, 1001)}
    for command in ("hold", "release", "requeue", "suspend", "top"):
        with patch("slurm_cli.cli.resolve_job_filters", return_value=(jobs, [])), patch("subprocess.run") as native:
            native.return_value.stdout = ""
            result = runner.invoke(main, [command, "partition=gpu"])
            assert result.exit_code == 0, result.output
            native.assert_called_once()
            assert set(native.call_args.args[0][-1].split(",")) == jobs
            print(command + ": 1000 selected jobs, 1 native process")

    with patch("subprocess.run") as native:
        preview = runner.invoke(main, ["hold", "1", "2", "3", "--dry-run"])
        assert preview.exit_code == 0
        native.assert_not_called()
        print(preview.output.strip())

    executed = []
    def native(argv, **kwargs):
        if len(argv[-1]) > 5:
            raise OSError(errno.E2BIG, "Argument list too long")
        executed.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")
    with patch("subprocess.run", side_effect=native):
        result = runner.invoke(main, ["hold", "--user", "1", "2", "3", "4", "5", "6"])
        assert result.exit_code == 0, result.output
    assert [argv[-1] for argv in executed] == ["1,2,3", "4,5,6"]
    assert all(argv[:2] == ["scontrol", "uhold"] for argv in executed)
    print("After OS size rejection:", [argv[-1] for argv in executed])
PYCODE
```

```output
hold: 1000 selected jobs, 1 native process
release: 1000 selected jobs, 1 native process
requeue: 1000 selected jobs, 1 native process
suspend: 1000 selected jobs, 1 native process
top: 1000 selected jobs, 1 native process
DRY RUN: scontrol hold 1,2,3
After OS size rejection: ['1,2,3', '4,5,6']
```

CI now runs for pushes and pull requests targeting `master`, while retaining the existing `main` and `develop` push filters and `main` pull-request filter. This local check verifies the workflow configuration; it does not run hosted GitHub Actions.

```bash
/usr/bin/python3 - <<'PYCODE'
import re
from pathlib import Path

text = Path(".github/workflows/ci.yml").read_text().partition("\njobs:")[0]
for event in ("push", "pull_request"):
    block = re.search(rf"(?ms)^  {event}:\n(.*?)(?=^  \S|\Z)", text)[1]
    assert re.search(r"\bmaster\b", block)
    print(event + ": master enabled")
PYCODE
```

```output
push: master enabled
pull_request: master enabled
```
