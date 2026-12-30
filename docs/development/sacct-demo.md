# Native accounting reports with saved field support

*2026-12-29T17:37:38Z by Showboat 0.6.1*
<!-- showboat-id: 6290211e-2cbe-43c4-b9b7-09efdeff7981 -->

Use slurm-cli recheck-features to save sacct client options and --helpformat fields. Then slurm-cli sacct --list-fields lists available fields; slurm-cli sacct -j 42 -o JobID,SLUID,SlurmRC -P selects native output. All 15 new accounting fields have metadata and are offered only when supported. Without --format, native defaults remain usable on older clients. Explicit unsupported fields/options fail before execution, including dry runs. This demo mocks the saved check and accounting query; it does not validate a live database or submit jobs.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils.sacct import NEW_FIELDS

old_fields = ["JobID", "JobName", "State", "ExitCode", "Elapsed"]
info = {
    "status": "ok", "commands": [], "json": {}, "checks": {},
    "options": ["--format", "--jobs", "--parsable2", "--noheader"],
    "fields": old_fields + list(NEW_FIELDS), "fields_status": "ok",
}
report = {"tools": {"sacct": info}}
runner = CliRunner()
with patch("slurm_cli.utils.features.get_features", return_value=report):
    with patch("subprocess.run") as native:
        native.return_value.stdout = "JobID|SLUID|SlurmRC\n42|s-example|0\n"
        result = runner.invoke(main, [
            "sacct", "-j", "42", "-o", "JobID,SLUID,SlurmRC", "-P"])
        assert result.exit_code == 0, result.output
        assert native.call_args.args[0] == [
            "sacct", "--format=JobID,SLUID,SlurmRC", "--jobs=42", "--parsable2"]
        print("New client report:")
        print(result.output, end="")
        native.reset_mock()
        result = runner.invoke(main, [
            "sacct", "-j", "42", "-o", "JobID,SLUID,SlurmRC", "--dry-run"])
        assert result.exit_code == 0, result.output
        native.assert_not_called()
        print(result.output, end="")
        result = runner.invoke(main, ["sacct", "--list-fields"])
        assert result.exit_code == 0, result.output
        assert all(field in result.output for field in NEW_FIELDS)
        native.assert_not_called()
        print("All 15 new fields listed from the saved inventory: True")

        info["fields"] = old_fields
        result = runner.invoke(main, ["sacct", "-o", "JobID,SlurmRC", "--dry-run"])
        assert result.exit_code != 0
        native.assert_not_called()
        print("Legacy client rejects unsupported fields before execution: True")
        native.return_value.stdout = "JobID|State\n42|COMPLETED\n"
        result = runner.invoke(main, ["sacct", "-o", "JobID,State", "-P"])
        assert result.exit_code == 0, result.output
        print("Legacy client report:")
        print(result.output, end="")

        info["fields_status"] = "timeout"
        native.reset_mock()
        result = runner.invoke(main, ["sacct", "-o", "JobID"])
        assert result.exit_code != 0
        native.assert_not_called()
        result = runner.invoke(main, ["sacct"])
        assert result.exit_code == 0, result.output
        assert native.call_args.args[0] == ["sacct"]
        print("Failed field discovery still allows the native default report: True")
PY
```

```output
New client report:
JobID|SLUID|SlurmRC
42|s-example|0
DRY RUN: sacct --format=JobID,SLUID,SlurmRC --jobs=42
All 15 new fields listed from the saved inventory: True
Legacy client rejects unsupported fields before execution: True
Legacy client report:
JobID|State
42|COMPLETED
Failed field discovery still allows the native default report: True
```
