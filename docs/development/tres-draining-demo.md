# Per-device TRES draining with validated selectors

*2026-12-29T18:13:55Z by Showboat 0.6.1*
<!-- showboat-id: 35424a97-a25d-47b2-80de-a2bb37f6031d -->

Use slurm-cli update tres gres/gpu NodeName=n1 Index=0 Action=Drain Reason=bad_gpu, or Action=Resume without Reason. SetDrain requires a reason and replaces the drained set/count, potentially resuming resources outside the chosen set. GRES supports index/UUID selectors, CPUs use indexes, and memory counts are MiB. Count cannot mix with Index/Uuid; ALL cannot mix with another selector. Nodes may remain DEGRADED and schedulable subject to MaxDrainedTres thresholds. Saved client support must advertise update and show drainedtres; permissions/device checks remain native. This offline demo mocks all native execution; no cluster or hardware is modified.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import json
import subprocess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main

report = {"tools": {"scontrol": {
    "status": "ok", "commands": ["update", "show drainedtres"],
    "options": [], "checks": {}, "json": {},
}}}
runner = CliRunner()
examples = [
    ["gres/gpu", "NodeName=n1", "Index=0", "Action=Drain", "Reason=bad GPU"],
    ["gres/gpu", "NodeName=n1", "Uuid=GPU-example", "Action=Resume"],
    ["mem", "NodeName=n1", "Count=0", "Action=SetDrain", "Reason=maintenance complete"],
]
with patch("slurm_cli.utils.features.get_features", return_value=report):
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        for selectors in examples:
            native.reset_mock()
            result = runner.invoke(main, ["update", "tres", *selectors])
            assert result.exit_code == 0, result.output
            native.assert_called_once()
            args = native.call_args.args[0]
            assert args[0:2] == ["scontrol", "update"]
            print("Native argv:", json.dumps(args))

        native.reset_mock()
        result = runner.invoke(main, [
            "--dry-run", "update", "tres", "gres/gpu",
            "NodeName=n1", "Index=0", "Action=Resume"])
        assert result.exit_code == 0, result.output
        native.assert_not_called()
        print(result.output.strip())

        result = runner.invoke(main, [
            "update", "tres", "gres/gpu", "NodeName=n1",
            "Index=ALL", "Uuid=GPU-example", "Action=Resume"])
        assert result.exit_code != 0
        native.assert_not_called()
        print("Invalid ALL/UUID combination blocked before execution: True")

        native.side_effect = subprocess.CalledProcessError(
            1, "scontrol", stderr="Permission denied")
        result = runner.invoke(main, [
            "update", "tres", "gres/gpu", "NodeName=n1", "Index=0", "Action=Resume"])
        assert result.exit_code != 0
        print(result.output.strip())

        native.reset_mock()
        report["tools"]["scontrol"]["commands"].remove("show drainedtres")
        result = runner.invoke(main, [
            "update", "tres", "gres/gpu", "NodeName=n1",
            "Index=0", "Action=Resume", "--dry-run"])
        assert result.exit_code != 0
        native.assert_not_called()
        assert "recheck-features" in result.output
        print("Legacy client blocked before preview or mutation: True")
PY
```

```output
Native argv: ["scontrol", "update", "TresName=gres/gpu", "NodeName=n1", "Action=Drain", "Index=0", "Reason=bad GPU"]
Native argv: ["scontrol", "update", "TresName=gres/gpu", "NodeName=n1", "Action=Resume", "Uuid=GPU-example"]
Native argv: ["scontrol", "update", "TresName=mem", "NodeName=n1", "Action=SetDrain", "Count=0", "Reason=maintenance complete"]
DRY RUN: scontrol update TresName=gres/gpu NodeName=n1 Action=Resume Index=0
Invalid ALL/UUID combination blocked before execution: True
Error: Permission denied
Legacy client blocked before preview or mutation: True
```
