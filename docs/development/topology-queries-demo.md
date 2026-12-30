# Query drained TRES and topology configuration

*2026-12-29T00:15:28Z by Showboat 0.6.1*
<!-- showboat-id: b7d03efa-44ef-458b-b2b8-75fc82e94ba0 -->

Use `slurm-cli drainedtres [TresName=VALUE] [NodeName=VALUE] [--exact]` or `slurm-cli topoconf`. Both support `-v` and `--dry-run`, preserve native text, and require saved capability support. The exact flag is checked separately. Existing drain abbreviations are preserved.

This development-checkout example uses /usr/bin/python3 with project dependencies, a mocked capability report, and synthetic Slurm output. No cluster is contacted.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from subprocess import CompletedProcess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = {"tools": {"scontrol": {
    "status": "ok", "commands": ["show drainedtres", "show topoconf"],
    "options": ["--exact"], "checks": {}, "json": {},
}}}
outputs = {
    "drainedtres": "NodeName=n1 TresName=gres/gpu Index=0 Reason=synthetic\n",
    "topoconf": "topologies:\n  - name: synthetic\n    nodes: [n1, n2]\n",
}
def native(argv, **kwargs):
    command = argv[argv.index("show") + 1]
    return CompletedProcess(argv, 0, outputs[command], "")

runner = CliRunner()
with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", side_effect=native) as client:
        for args in (
            ["drainedtres", "TresName=gres/gpu", "NodeName=n1", "--exact"],
            ["topoconf"],
            ["topoconf", "--dry-run"],
        ):
            result = runner.invoke(main, args, prog_name="slurm-cli")
            assert result.exit_code == 0, result.output
            print("$ slurm-cli " + " ".join(args))
            print(result.output, end="")
        assert client.call_args_list[0].args[0] == [
            "scontrol", "--exact", "show", "drainedtres",
            "TresName=gres/gpu", "NodeName=n1",
        ]
        assert client.call_count == 2
        report["tools"]["scontrol"]["options"].clear()
        result = runner.invoke(main, ["drainedtres", "--exact", "--dry-run"])
        assert result.exit_code != 0 and "recheck-features" in result.output
        assert client.call_count == 2
        print("Unsupported --exact blocked before execution: True")
PY
```

```output
$ slurm-cli drainedtres TresName=gres/gpu NodeName=n1 --exact
NodeName=n1 TresName=gres/gpu Index=0 Reason=synthetic
$ slurm-cli topoconf
topologies:
  - name: synthetic
    nodes: [n1, n2]
$ slurm-cli topoconf --dry-run
DRY RUN: scontrol show topoconf
Unsupported --exact blocked before execution: True
```

The same queries also accept a `show` prefix, including their selectors, --exact, --dry-run, and query-specific --help. The following check proves that both forms forward identical native arguments and preserve identical output.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
from subprocess import CompletedProcess
from unittest.mock import patch
from click.testing import CliRunner
from slurm_cli.cli import main
from slurm_cli.utils import features

report = {"tools": {"scontrol": {
    "status": "ok", "commands": ["show drainedtres", "show topoconf"],
    "options": ["--exact"], "checks": {}, "json": {},
}}}
runner = CliRunner()
with patch.object(features, "get_features", return_value=report):
    with patch("subprocess.run", return_value=CompletedProcess([], 0, "  native: [unchanged]\n", "")) as client:
        for query in (["drainedtres", "TresName=gres/gpu", "--exact"], ["topoconf"]):
            direct = runner.invoke(main, query)
            direct_args = client.call_args.args[0]
            nested = runner.invoke(main, ["show", *query])
            assert direct.exit_code == nested.exit_code == 0
            assert direct.output == nested.output == "  native: [unchanged]\n"
            assert direct_args == client.call_args.args[0]
            print("show " + query[0] + " matches standalone: True")
        count = client.call_count
        result = runner.invoke(main, ["show", "topoconf", "--dry-run"])
        assert result.exit_code == 0 and client.call_count == count
        print("show topoconf dry-run skips execution: True")
PY
```

```output
show drainedtres matches standalone: True
show topoconf matches standalone: True
show topoconf dry-run skips execution: True
```
