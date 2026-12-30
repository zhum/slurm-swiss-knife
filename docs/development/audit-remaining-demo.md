# Audit fixes 7–14: selections, caches, mocks and tooling

*2026-12-30T18:53:47Z by Showboat 0.6.1*
<!-- showboat-id: cd68ba23-f107-4844-9100-b63c3513a117 -->

Run these examples from the repository root. Native lookups are mocked or use the shipped mock clients. An exclusion-only selection means all records minus matches, including when there are no matches. Preview write commands with --dry-run before applying them to a real cluster.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
from unittest.mock import patch
from slurm_cli.utils import job_filter, node_filter

with patch.object(job_filter, "resolve_job_filter", return_value=[]), patch.object(job_filter, "_get_all_jobs", return_value=["1", "2"]):
    jobs, _ = job_filter.resolve_job_filters(["not:user=absent"])
    assert jobs == {"1", "2"}
    print("No matching excluded jobs:", ",".join(sorted(jobs)))
with patch.object(node_filter, "resolve_node_filter", return_value=""), patch.object(node_filter, "_get_all_nodes", return_value={"n1", "n2"}):
    nodes, _ = node_filter.resolve_node_filters(["not:partition=absent"])
    assert nodes == {"n1", "n2"}
    print("No matching excluded nodes:", ",".join(sorted(nodes)))
PYCODE
```

```output
No matching excluded jobs: 1,2
No matching excluded nodes: n1,n2
```

Account, user and QoS completion lists now contain record names. Their JSON caches keep the native envelope. List caches refresh at the same configured timeout as their resource data.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    files = {kind: str(root / (kind + ".json")) for kind in ("accounts", "users", "qos")}
    lists = {kind: str(root / (kind + ".list")) for kind in files}
    with patch.object(Resource, "CACHE_FILES", files), patch.object(Resource, "CACHE_LIST_FILES", lists), patch.object(Resource, "CACHE_TIMEOUTS", {"users": 30}), patch.object(features, "_identity", return_value={"cluster": "demo"}), patch.object(features, "require_resource"), patch.object(Resource, "run_cmd_json") as native:
        for kind in files:
            payload = {kind: [{"name": "alpha"}, {"name": "beta"}], "errors": []}
            native.return_value = payload
            assert Resource.cached_resource(kind) == payload
            assert Resource.cached_resource_list(kind) == ["alpha", "beta"]
            print(kind + " names: alpha,beta; JSON envelope preserved")
        for list_file in (False, True):
            os.utime(Resource.cache_path("users", list_file=list_file), (1000, 1000))
        native.return_value = {"users": [{"name": "gamma"}], "errors": []}
        with patch("slurm_cli.utils.resources.time.time", return_value=1030):
            assert Resource.cached_resource_list("users") == ["gamma"]
        assert native.call_count == 4
        print("At the 30-second timeout: refreshed to gamma")
PYCODE
```

```output
accounts names: alpha,beta; JSON envelope preserved
users names: alpha,beta; JSON envelope preserved
qos names: alpha,beta; JSON envelope preserved
At the 30-second timeout: refreshed to gamma
```

The mock clients report version 23.11.4 and support --help/--version probes. With mocks first in PATH, slurm-cli recheck-features records the supported subset normally; newer optional features remain disabled. This example uses a temporary cache in a separate Python process.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as cache:
    environment = {**os.environ, "PATH": str(Path("mocks").resolve()) + ":" + os.environ["PATH"], "XDG_CACHE_HOME": cache}
    def cli(*args):
        result = subprocess.run([sys.executable, "-m", "slurm_cli.cli", *args], env=environment, capture_output=True, text=True, check=True)
        return result.stdout
    report = json.loads(cli("recheck-features"))
    clients = ("scontrol", "sacctmgr", "squeue", "sinfo", "scancel")
    assert all(report["tools"][name]["status"] == "ok" for name in clients)
    print("Capability checks passed:", ", ".join(clients))
    for kind in ("nodes", "users"):
        assert json.loads(cli("show", kind, "--json"))
        print("Mock read:", kind)
    assert "scontrol hold 1" in cli("hold", "1", "--dry-run")
    print("Preview: scontrol hold 1")
    for action, resource in (("show", "nodes"), ("update", "partitions"), ("create", "users")):
        output = cli("help", action, resource)
        assert "Syntax:" in output and "Unknown command" not in output
        print("Resource help:", action, resource)
PYCODE
```

```output
Capability checks passed: scontrol, sacctmgr, squeue, sinfo, scancel
Mock read: nodes
Mock read: users
Preview: scontrol hold 1
Resource help: show nodes
Resource help: update partitions
Resource help: create users
```

Tox uses Poetry’s supported --with dev option so pytest is installed. All three CI environment-cache keys include pyproject.toml as well as any lockfile. Flake8 reads .flake8, shared by CI, Tox, Make and pre-commit. Unused imports, unused bindings and overwritten duplicate test definitions were removed; formatting and import order were corrected. These local checks do not run the hosted CI or the Python-version matrix.

```bash
/usr/bin/python3 - <<'PYCODE'
import configparser
import re
from pathlib import Path

config = configparser.ConfigParser(interpolation=None)
config.read("tox.ini")
assert "poetry install --with dev" in config["testenv"]["commands"]
assert "poetry run pytest" in config["testenv"]["commands"]
keys = re.findall(r"(?m)^\s*key: (.+)$", Path(".github/workflows/ci.yml").read_text())
assert len(keys) == 3 and all("pyproject.toml" in key for key in keys)
print("Tox installs dev tools; all three CI cache keys track dependency declarations")
PYCODE
```

```output
Tox installs dev tools; all three CI cache keys track dependency declarations
```
