# Partition writes execute native commands; dry runs remain previews

*2026-12-29T18:02:30Z by Showboat 0.6.1*
<!-- showboat-id: a4e8dbe7-ebab-4d4e-bdd7-e3c1610b51ff -->

slurm-cli create partitions NAME nodes=... state=UP exclusive=user and slurm-cli update partitions NAME exclusive=node now execute native scontrol. Each assignment is one argument; nodes+= and nodes-= work on updates. Unsupported create operators abort instead of partially applying the request. CLI local/global/environment dry-run settings remain non-executing, and Partition.create/update also accept dry_run=True. This demo mocks native execution and saved support checks; no cluster is contacted or modified.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import json
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils.partitions import Partition

runner = CliRunner()
with patch("slurm_cli.utils.features.supports", return_value=True), patch(
    "slurm_cli.utils.features.get_features",
    return_value={"tools": {"scontrol": {"version": "26.11.1"}}},
):
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = runner.invoke(main, [
            "create", "partitions", "demo", "nodes=n[1-2]", "state=UP", "exclusive=user"])
        assert result.exit_code == 0, result.output
        native.assert_called_once()
        print("Create argv:", json.dumps(native.call_args.args[0]))
        assert native.call_args.args[0] == [
            "scontrol", "create", "partitionname=demo", "nodes=n[1-2]",
            "state=UP", "exclusive=user"]

        native.reset_mock()
        result = runner.invoke(main, [
            "update", "partitions", "demo", "exclusive=node", "nodes+=n3", "nodes-=n1"])
        assert result.exit_code == 0, result.output
        native.assert_called_once()
        print("Update argv:", json.dumps(native.call_args.args[0]))
        assert native.call_args.args[0] == [
            "scontrol", "update", "partitionname=demo",
            "exclusive=node", "nodes+=n3", "nodes-=n1"]

        native.reset_mock()
        result = runner.invoke(main, [
            "--dry-run", "update", "partitions", "demo", "exclusive=topo"])
        assert result.exit_code == 0, result.output
        native.assert_not_called()
        print(result.output.strip())

        native.reset_mock()
        Partition.create("demo", dry_run=True, state="UP")
        native.assert_not_called()
        print("Dry runs invoked no native commands: True")
        result = runner.invoke(main, [
            "create", "partitions", "demo", "state=UP", "nodes+=n3"])
        assert result.exit_code == 0, result.output
        assert "not supported" in result.output
        native.assert_not_called()
        print("Unsupported create operator blocked the entire write: True")
PY
```

```output
Create argv: ["scontrol", "create", "partitionname=demo", "nodes=n[1-2]", "state=UP", "exclusive=user"]
Update argv: ["scontrol", "update", "partitionname=demo", "exclusive=node", "nodes+=n3", "nodes-=n1"]
DRY RUN: scontrol update partitionname=demo exclusive=topo
DRY RUN: scontrol create partitionname=demo state=UP
Dry runs invoked no native commands: True
Unsupported create operator blocked the entire write: True
```
