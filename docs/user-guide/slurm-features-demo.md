# Saved Slurm capabilities and adaptive queries

*2026-12-21T19:51:18Z by Showboat 0.6.1*
<!-- showboat-id: 0de9e6a1-cada-4223-9703-d9ff28de94dc -->

Slurm CLI checks capabilities on first use (including top-level help and completion generation), then reuses the saved result. The check runs help/version commands and fixed read-only queries; it never tries a write to discover support. Commands and flags that are missing or could not be checked are blocked before execution. Known resource operations are also checked before reading cached data or printing dry-run output.

Run `slurm-cli recheck-features` to repeat the checks and print their JSON report. It remains available when Slurm clients are missing. Recheck after a server-only upgrade, a permission change, or a transient failure during discovery. Regenerate Bash completion with `eval "$(slurm-cli autocomplete)"` after refreshing it.

Results live in `$TMPDIR/slurm_cli-UID/slurm_cli_features-*.json` (the system temporary directory is used when TMPDIR is unset). Files are private and written atomically; concurrent first runs share a lock. There is no time-based expiry. A changed client executable, host, Slurm configuration file, or cluster-selection environment selects a new check. Clearing the temporary cache also causes a new check. If saving fails, results remain usable for that process.

Supported `squeue --only-job-state` queries use a smaller controller RPC for the existing ID-only all-jobs/state filters. Other filters retain their existing query. The fast path is enabled only after a successful read-only controller probe. Config output uses text-to-JSON fallback when native JSON is unavailable; fallback values are strings. Events and node filters select their existing text fallback where available. Resources requiring JSON stay disabled if their required format check fails.

The inventory describes client support and checks the read formats used by existing wrappers. It does not grant permissions, expose additional Slurm commands automatically, or prove every writable key/value and accepted value; existing validation and native Slurm checks still apply. Raw record values and diagnostics are not saved.

The executable example below uses temporary fake Slurm clients and the sanitized help fixtures from the test suite. Run it from a development checkout with project/test dependencies installed. It checks separate CLI processes, without contacting a cluster.

```bash
PYTHONPATH=src /usr/bin/python3 - <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from tests.test_features import SCONTROL_HELP, SACCTMGR_HELP

helps = {
    "scontrol": SCONTROL_HELP,
    "sacctmgr": SACCTMGR_HELP,
    "squeue": "Usage: squeue\n -h, --noheader\n -o, --format=<format>\n -t, --states=<states>\n --only-job-state\n",
    "sinfo": "Usage: sinfo\n -h, --noheader\n -o, --format=<format>\n",
    "scancel": "Usage: scancel\n -u, --user=<user>\n",
}
client = """#!/usr/bin/env python3
import json, os, pathlib, sys
helps = HELPS
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["FEATURE_DEMO_LOG"], "a") as stream:
    stream.write(json.dumps([tool, *args]) + "\\n")
if args == ["--help"]:
    help_text = helps[tool]
    if os.environ.get("FEATURE_DEMO_FAST") == "0":
        help_text = help_text.replace(" --only-job-state\\n", "")
    print(help_text)
elif args == ["--version"]:
    print("slurm 26.11.1")
elif args == ["show", "config", "--json"] or args == ["list", "event", "--json"]:
    print("plain text")
elif "--json" in args:
    print(json.dumps({key: [] for key in (
        "jobs", "nodes", "partitions", "reservations", "accounts",
        "associations", "users", "qos", "coordinators", "sinfo"
    )}))
else:
    print("101\\n102")
""".replace("HELPS", repr(helps))

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    bindir = root / "bin"
    bindir.mkdir()
    for tool in helps:
        path = bindir / tool
        path.write_text(client)
        path.chmod(0o700)
    log = root / "calls"
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"],
               PYTHONPATH=str(Path("src").resolve()), TMPDIR=directory,
               FEATURE_DEMO_LOG=str(log), FEATURE_DEMO_FAST="1")
    cli = [sys.executable, "-m", "slurm_cli.cli"]
    def run(args, check=True):
        return subprocess.run(args, env=env, capture_output=True, text=True, check=check)
    first = run([*cli, "--help"])
    count = len(log.read_text().splitlines())
    run([*cli, "--help"])
    print("Saved check reused:", len(log.read_text().splitlines()) == count)
    assert "hold" in first.stdout and "reboot" not in first.stdout
    blocked = run([*cli, "reboot", "node1"], check=False)
    assert blocked.returncode != 0 and "recheck-features" in blocked.stderr
    print("Unsupported command blocked:", len(log.read_text().splitlines()) == count)
    query = [sys.executable, "-c",
             "from slurm_cli.utils.job_filter import _get_all_jobs; print(','.join(_get_all_jobs()))"]
    fast = run(query)
    assert "--only-job-state" in json.loads(log.read_text().splitlines()[-1])
    print("Optimized query IDs:", fast.stdout.strip())
    env["FEATURE_DEMO_FAST"] = "0"
    report = json.loads(run([*cli, "recheck-features"]).stdout)
    assert "--only-job-state" not in report["tools"]["squeue"]["options"]
    fallback = run(query)
    assert "--only-job-state" not in json.loads(log.read_text().splitlines()[-1])
    print("Fallback query IDs:", fallback.stdout.strip())
PY
```

```output
Saved check reused: True
Unsupported command blocked: True
Optimized query IDs: 101,102
Fallback query IDs: 101,102
```
