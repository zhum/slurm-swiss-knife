# Partition exclusivity across Slurm versions

*2026-12-29T01:48:14Z by Showboat 0.6.1*
<!-- showboat-id: 39c4e244-5f70-4da1-9f0d-cecf230cf212 -->

Exclusive accepts no, none, node, user, or topo with a saved Slurm 26.11+ client check. Older clients block this setter and hide it from option completion. Default output suppresses NO; profiles can display it explicitly. Old records without Exclusive remain valid. Existing exclusiveuser=yes|no stays available for legacy clusters. Partition create/update execute native scontrol commands; the example below uses an explicit dry run. No cluster is contacted.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils.partitions import Partition

for mode in [None, "NO", "NODE", "USER", "TOPO"]:
    record = {} if mode is None else {"Exclusive": mode}
    Partition.show(data={"gpu": record},
                   profile_str="partitions.template=mode={Exclusive}")
# Simulate a saved capability check for this offline demonstration.
with patch("slurm_cli.utils.features.supports", return_value=True), patch(
    "slurm_cli.utils.features.get_features",
    return_value={"tools": {"scontrol": {"version": "26.11.1"}}},
):
    result = CliRunner().invoke(main, [
        "update", "partitions", "gpu", "exclusive=user", "--dry-run"])
assert result.exit_code == 0, result.output
print(result.output.strip())
PY
```

```output
mode=-
mode=NO
mode=NODE
mode=USER
mode=TOPO
DRY RUN: scontrol update partitionname=gpu exclusive=user
```
