# Install and customize the bundled output profiles

*2026-12-17T01:04:25Z by Showboat 0.6.1*
<!-- showboat-id: e3b57a8b-75f4-4716-9d2b-f46192f4f3cb -->

The package includes a commented example for ~/.config/slurm-cli.profiles. Run from the repository root; PYTHONPATH=src selects the checkout (omit it with an installed package). This demo copies the example into a temporary .config directory, preserving any existing file with exclusive creation, then enables the jobs-sorted example. For a real installation use Path.home() instead of the temporary home below.

```bash
PYTHONPATH=src python3 - <<'PY'
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from slurm_cli.utils.profiles import ProfileManager

example = files("slurm_cli").joinpath("slurm-cli.profiles")
with TemporaryDirectory() as home:
    target = Path(home) / ".config" / "slurm-cli.profiles"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8") as output:
        output.write(example.read_text(encoding="utf-8"))
    manager = ProfileManager()
    assert manager._parse_profile_file(str(target)) == {}
    print("Copied commented example; no profile overrides enabled.")

    text = target.read_text(encoding="utf-8")
    text = text.replace("# [profile:jobs-sorted]", "[profile:jobs-sorted]")
    text = text.replace(
        "# jobs.columns = job_id-,user_name,partition,job_state,endlimit,reason",
        "jobs.columns = job_id-,user_name,partition,job_state,endlimit,reason",
    )
    target.write_text(text, encoding="utf-8")
    profiles = manager._parse_profile_file(str(target))
    print("jobs-sorted columns:", ", ".join(profiles["jobs-sorted"]["jobs"]["columns"]))
    print("Select with: slurm-cli -P jobs-sorted show jobs")
PY
```

```output
Copied commented example; no profile overrides enabled.
jobs-sorted columns: job_id-, user_name, partition, job_state, endlimit, reason
Select with: slurm-cli -P jobs-sorted show jobs
```

Global and command --help describe ~/.config/slurm-cli.profiles and point to the bundled example under --profile.

Partition profiles can select partitions.columns=partitionname,NodeSets or use {NodeSets} in a template. Standard pretty output suppresses NodeSets=ALL; named NodeSets remain visible. An absent field is empty (rendered as - in templates). Conditional {?NodeSets TEXT} blocks omit ALL and absent values. The bundled partition-nodesets example enables explicit columns.

```bash
PYTHONPATH=src pytest -qq tests/test_partitions.py tests/test_cli.py -k nodesets --disable-warnings --no-header
```

```output
.........                                                                [100%]
```

Bash completes built-in and configured profile names after `pstats --profile` or `pstats -P`. Reload the generated completion in the current Bash session with `source <(slurm-cli autocomplete)`, or regenerate the file you source at startup. This example uses a temporary profile to verify the generated completion.

```bash
PYTHONPATH=src pytest -qq tests/test_cli.py -k autocomplete_profile_names --disable-warnings --no-header
```

```output
.                                                                        [100%]
```
