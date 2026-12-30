# Safe selections, cluster caches and native write errors

*2026-12-30T01:26:20Z by Showboat 0.6.1*
<!-- showboat-id: 37523549-066f-4dda-8c8f-3832ecd7e3ca -->

These examples run from the repository root with mocked Slurm clients; they do not change a live cluster. They demonstrate fixes for audit findings 1–5.

An empty positive node filter now keeps the intersection empty. Job cancellation resolves exclusions before cancelling individual IDs, including when a user filter is present. Failed filter lookups and invalid regular expressions stop the operation. Native write errors produce a nonzero exit status and preserve the diagnostic.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features, node_filter

runner = CliRunner()
with patch.object(features, "supports", return_value=True):
    with patch.object(node_filter, "resolve_node_filter", side_effect=["n1,n2", ""]), patch("subprocess.run") as native:
        runner.invoke(main, ["drain", "partition=gpu", "state=idle", "reason=maintenance"])
        native.assert_not_called()
        print("Empty node intersection: no writes")

    def native(argv, **kwargs):
        output = ("2\n" if "admin" in argv else "1\n2\n") if argv[0] == "squeue" else ""
        return subprocess.CompletedProcess(argv, 0, output, "")

    with patch("subprocess.run", side_effect=native) as calls:
        result = runner.invoke(main, ["delete", "jobs", "user=alice", "not:user=admin", "--yes"])
        assert result.exit_code == 0, result.output
        writes = [call.args[0] for call in calls.call_args_list if call.args[0][0] == "scancel"]
        assert writes == [["scancel", "1"]]
        print("Cancellation after exclusion:", writes)

    unavailable = subprocess.CalledProcessError(1, "squeue", stderr="controller unavailable")
    with patch("subprocess.run", side_effect=unavailable) as calls:
        result = runner.invoke(main, ["hold", "1", "not:user=admin"])
        assert result.exit_code == 1 and "controller unavailable" in result.output
        assert len(calls.call_args_list) == 1 and calls.call_args.args[0][0] == "squeue"
        print("Failed exclusion: exit 1, no writes")

    with patch("subprocess.run") as calls:
        result = runner.invoke(main, ["hold", "1", "not:jobname=["])
        assert result.exit_code != 0
        calls.assert_not_called()
        print("Invalid exclusion regex: rejected before native calls")

    denied = subprocess.CalledProcessError(1, "scontrol", stderr="Permission denied")
    with patch("subprocess.run", side_effect=denied):
        result = runner.invoke(main, ["reconfigure"])
        assert result.exit_code == 1
        print("Native write failure:", result.output.strip())
PYCODE
```

```output
Empty node intersection: no writes
Cancellation after exclusion: [['scancel', '1']]
Failed exclusion: exit 1, no writes
Invalid exclusion regex: rejected before native calls
Native write failure: Error: Permission denied
```

Resource data, completion lists and event caches now use private context directories derived from the same local identity as capability checks: host, client binaries, configuration fingerprint and relevant Slurm environment variables. Computing the path does not contact Slurm. Switching contexts selects an independent cache; switching back reuses that context's cache.

Legacy unscoped files are left unused. The first request in each context fetches fresh data. Regenerate and source installed Bash completion with `source <(slurm-cli autocomplete)` to pick up the new context lookup.

```bash
PYTHONWARNINGS=ignore PYTHONPATH=src /usr/bin/python3 - <<'PYCODE'
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource

with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    with patch.object(Resource, "CACHE_DIR", temporary), patch.object(Resource, "CACHE_FILES", {"nodes": str(root / "nodes.json")}), patch.object(Resource, "CACHE_LIST_FILES", {"nodes": str(root / "nodes.list")}), patch.object(features, "_identity", side_effect=lambda: {"cluster": os.environ["SLURM_CLUSTER_NAME"]}), patch.object(features, "supports", return_value=True):
        def fetch(argv):
            return {"nodes": [{"name": os.environ["SLURM_CLUSTER_NAME"]}]}
        paths = []
        with patch.object(Resource, "run_cmd_json", side_effect=fetch) as native:
            for cluster in ("cluster-A", "cluster-B", "cluster-A"):
                with patch.dict(os.environ, SLURM_CLUSTER_NAME=cluster):
                    paths.append(Resource.cache_directory())
                    assert set(Resource.cached_resource("nodes")) == {cluster}
                    assert Resource.cached_resource_list("nodes") == [cluster]
                    print(cluster, "->", Resource.cached_resource_list("nodes"))
            assert native.call_count == 2
        assert paths[0] == paths[2] and paths[0] != paths[1]
        assert all(Path(path).stat().st_mode & 0o777 == 0o700 for path in paths)
        print("Two private context directories; two native reads")
PYCODE
```

```output
cluster-A -> ['cluster-A']
cluster-B -> ['cluster-B']
cluster-A -> ['cluster-A']
Two private context directories; two native reads
```
