# Audit fixes: validation, event caches and metadata

*2026-12-30T18:31:15Z by Showboat 0.6.1*
<!-- showboat-id: f304b69f-ed14-4c3b-adb4-b99c6d8ca647 -->

Run from the repository root. All native Slurm calls are mocked; these examples do not change a cluster. Unknown exclusions and invalid settings stop before native calls. Custom hold reasons are rejected because scontrol hold does not support them. Export and token failures return nonzero.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main

runner = CliRunner()
for args in (
    ["delete", "jobs", "1", "not:usr=admin", "--yes"],
    ["drain", "n1", "not:reservaton=maint", "reason=maintenance"],
    ["hold", "1", "reason=review"],
    ["update", "partitions", "gpu", "state=INVALID"],
):
    with patch("subprocess.run") as native:
        result = runner.invoke(main, args)
        assert result.exit_code != 0, result.output
        native.assert_not_called()
        print("Rejected before native calls:", " ".join(args))
for args in (["write-config", "/tmp/demo-slurm.conf"], ["batch-script", "42"], ["token"]):
    denied = subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied")
    with patch("slurm_cli.utils.features.supports", return_value=True), patch("subprocess.run", side_effect=denied):
        result = runner.invoke(main, args)
        assert result.exit_code == 1 and "Permission denied" in result.output
        print(args[0] + ": exit 1, Permission denied")
PYCODE
```

```output
Rejected before native calls: delete jobs 1 not:usr=admin --yes
Rejected before native calls: drain n1 not:reservaton=maint reason=maintenance
Rejected before native calls: hold 1 reason=review
Rejected before native calls: update partitions gpu state=INVALID
write-config: exit 1, Permission denied
batch-script: exit 1, Permission denied
token: exit 1, Permission denied
```

Event caches use the native query as well as the cluster context. Fresh empty results are cached too. Expired entries refresh using the configured events cache timeout; open-event queries and explicit refresh bypass cached results.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import io
import json
import os
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from slurm_cli.utils import events, features
from slurm_cli.utils.resources import Resource

def show(field):
    output = io.StringIO()
    with redirect_stdout(output):
        events.Event.show(field=field, style="json")
    return json.loads(output.getvalue())

with tempfile.TemporaryDirectory() as directory:
    with patch.object(events, "EVENTS_JSON_CACHE_FILE", str(Path(directory) / "events.json")), patch.object(features, "_identity", return_value={"cluster": "demo"}), patch.object(Resource, "CACHE_TIMEOUTS", {"events": 600}), patch.object(events.Event, "_fetch_events", side_effect=lambda filters: [{"node": filters["nodes"]}]) as native:
        for node in ("n1", "n2", "n1"):
            assert show("Nodes=" + node)[0]["node"] == node
        assert native.call_count == 2
        print("n1, n2, n1: two native reads, correct cached query")
        for path in Path(directory).rglob("*.json"):
            os.utime(path, (0, 0))
        assert show("Nodes=n1")[0]["node"] == "n1"
        assert native.call_count == 3
        print("Expired query: refreshed")
PYCODE
```

```output
n1, n2, n1: two native reads, correct cached query
Expired query: refreshed
```

Metadata remains literal JSON inside colored templates for jobs, nodes, partitions and reservations. Only the rendered copy is escaped, leaving source records unchanged. Refresh installed Bash completion with `source <(slurm-cli autocomplete)` to remove the obsolete hold-reason suggestions.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import io
import json
from contextlib import redirect_stdout
from copy import deepcopy
from unittest.mock import patch
from slurm_cli.utils.jobs import Job
from slurm_cli.utils.nodes import Node
from slurm_cli.utils.partitions import Partition
from slurm_cli.utils.reservations import Reservation

metadata = {"label": "[red]", "nested": [False, None]}
for cls, resource in ((Job, "jobs"), (Node, "nodes"), (Partition, "partitions"), (Reservation, "reservations")):
    record = {"job_id": 42, "kv": deepcopy(metadata)}
    original = deepcopy(record)
    output = io.StringIO()
    with patch.object(Job, "_fetch_jobs", return_value=[record]), patch("slurm_cli.utils.utils.console._width", 200), redirect_stdout(output):
        kwargs = {} if cls is Job else {"data": {"record": record}}
        cls.show(**kwargs, profile_str=resource + ".template=[green]{kv}[/green]")
    assert json.loads(output.getvalue()) == metadata
    assert record == original
    print(resource + ": " + output.getvalue().strip())
PYCODE
```

```output
jobs: {"label":"[red]","nested":[false,null]}
nodes: {"label":"[red]","nested":[false,null]}
partitions: {"label":"[red]","nested":[false,null]}
reservations: {"label":"[red]","nested":[false,null]}
```
